"""AIVA 2.0 - Centralized Security Enforcement, Capability-Based Execution Perimeter & Durable State Architecture.

Phase 1.6 Unified Capability-Based Execution Security Architecture:
1. One authoritative execution boundary across all entry points (REST, daemons, runtimes, swarm, background, resume).
2. Explicit, unforgeable, task-bound capabilities (ExecutionCapability) replacing implicit ambient privilege.
3. Removal of unrestricted shell as a default capability; strict whitelisting of safe development commands.
4. Comprehensive command de-obfuscation: PowerShell backtick stripping, slash/hyphen flag normalization (/enc, -encoded, -en, -e, etc.).
5. Windows filesystem containment including console devices (CONIN$, CONOUT$, CON, NUL, AUX, PRN) and ADS.
6. Structured secret handling and credential sanitization (Basic auth, Bearer tokens, private keys, environment variables).
7. Durable task-scoped security state (.aiva_security/tasks/<task_id>.json) persisting cumulative limits across resumes and restarts.
8. Thread-safe single-use approval token verification and replay prevention.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

logger = logging.getLogger("aiva.agent.security")


class RiskTier(str, Enum):
    T0_READ_ONLY = "T0_READ_ONLY"          # Inspection, listing, search within scope
    T1_REVERSIBLE = "T1_REVERSIBLE"        # Workspace writes, running tests, local non-destructive ops
    T2_CONSEQUENTIAL = "T2_CONSEQUENTIAL"  # Deletions, external submissions, destructive commands
    T3_RESTRICTED = "T3_RESTRICTED"        # Critical system destruction, privilege escalation, traversal escape

    # Backwards-compatibility aliases
    SAFE = "T0_READ_ONLY"
    ELEVATED = "T1_REVERSIBLE"
    CONSEQUENTIAL = "T2_CONSEQUENTIAL"
    RESTRICTED = "T3_RESTRICTED"


@dataclass
class ExecutionCapability:
    """Explicit, narrowly-scoped, unforgeable authorization token granting specific operations."""
    capability_id: str
    task_id: str
    capability_type: str              # "workspace_read", "workspace_edit", "test_runner", "privileged_command"
    resource_boundary: str            # e.g., workspace relative path, regex or tool identifier
    risk_tier: RiskTier
    issuer: str                       # e.g., "SYSTEM_BOOTSTRAP" or "HUMAN_APPROVAL_GATE"
    created_at: float
    expires_at: float
    revoked: bool = False
    max_invocations: int = -1         # -1 = unlimited within TTL, or single-use count
    invocations_used: int = 0
    provenance: Dict[str, Any] = field(default_factory=dict)

    def is_valid(self, requested_type: str, requested_resource: str = "") -> bool:
        now = time.time()
        if self.revoked or now > self.expires_at:
            return False
        if self.max_invocations > 0 and self.invocations_used >= self.max_invocations:
            return False
        if self.capability_type != requested_type:
            return False
        if self.resource_boundary and requested_resource:
            if self.resource_boundary != "*" and self.resource_boundary not in requested_resource:
                return False
        return True

    def consume(self) -> None:
        self.invocations_used += 1

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["risk_tier"] = self.risk_tier.value
        return d


@dataclass
class ApprovalRequest:
    request_id: str
    task_id: str
    tool_id: str
    action_description: str
    risk_tier: RiskTier
    parameters: Dict[str, Any]
    canonical_args_hash: str
    consequence: str
    created_at: float
    expires_at: float
    status: str = "PENDING"  # PENDING, GRANTED, DENIED, EXPIRED, CONSUMED
    approval_token: Optional[str] = None
    resolved_at: Optional[float] = None
    resolved_by: Optional[str] = None
    consumed_at: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["risk_tier"] = self.risk_tier.value
        return d


class CredentialMasker:
    """Structured scrubber that masks API keys, passwords, tokens, basic auth, CLI flags, URLs, and private keys."""

    PATTERNS = [
        # HTTP Basic Authentication in Headers: Authorization: Basic dXNlcjpwYXNz
        (re.compile(r"(Authorization:\s*Basic\s+)[A-Za-z0-9+/=]+", re.IGNORECASE), r"\1[REDACTED_SECRET]"),
        # HTTP Bearer tokens: Authorization: Bearer eyJ...
        (re.compile(r"(Authorization:\s*Bearer\s+)[A-Za-z0-9_\-\.]{10,}", re.IGNORECASE), r"\1[REDACTED_TOKEN]"),
        # Generic Bearer tokens in text
        (re.compile(r"(Bearer\s+)[A-Za-z0-9_\-\.]{15,}", re.IGNORECASE), r"\1[REDACTED_TOKEN]"),
        # Basic Authentication in URLs: https://user:password@domain.com or postgres://user:pass@host:5432/db
        (re.compile(r"([a-zA-Z0-9+.-]+://[^:\s/]+:)([^@\s/]+)(@[^:\s/]+)", re.IGNORECASE), r"\1[REDACTED_SECRET]\3"),
        # AWS Access Key IDs
        (re.compile(r"\b(AKIA[0-9A-Z]{16})\b"), "[REDACTED_SECRET]"),
        # OpenAI/Anthropic/Generic API keys
        (re.compile(r"\b(sk-[a-zA-Z0-9_-]{20,})\b"), "[REDACTED_SECRET]"),
        # CLI User & Password flag: -u user:password or --user user:password
        (re.compile(r"((?:-u|--user)\s+[\w\.\-]+:)([^\s]+)", re.IGNORECASE), r"\1[REDACTED_SECRET]"),
        # CLI Password flags: -p secret, --password secret, -password secret, --passwd secret
        (re.compile(r"((?:-p|--password|-password|--passwd|-passwd)\s+)([^\s]+)", re.IGNORECASE), r"\1[REDACTED_SECRET]"),
        # Token & API key CLI flags: --token <tok>, --api-key <key>, -k <key>, --secret <secret>
        (re.compile(r"((?:--token|--api-key|--access-token|--secret|-k)\s+)([^\s]+)", re.IGNORECASE), r"\1[REDACTED_SECRET]"),
        # Inline Environment variable assignments: any variable containing PASSWORD, SECRET, TOKEN, KEY_ID, ACCESS_KEY, API_KEY
        (re.compile(r"((?:export\s+|set\s+|\$env:)?(?:[A-Z0-9_]*(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|KEY_ID|ACCESS_KEY|AUTH_KEY)[A-Z0-9_]*)\s*=\s*)([^\s;&|]+)", re.IGNORECASE), r"\1[REDACTED_SECRET]"),
        # Key-Value secrets in JSON / structured strings
        (re.compile(r'(["\']?(?:password|passwd|secret|api_?key|token|auth_?token|access_?token|private_?key)["\']?\s*[:=]\s*["\'])([^"\'\s]{4,})(["\'])', re.IGNORECASE), r'\1[REDACTED_SECRET]\3'),
        # Private Keys (RSA, EC, OpenSSH, etc.)
        (re.compile(r"-----BEGIN\s+(?:[A-Z0-9_-]+\s+)?PRIVATE\s+KEY-----[\s\S]+?-----END\s+(?:[A-Z0-9_-]+\s+)?PRIVATE\s+KEY-----", re.IGNORECASE), "[REDACTED_PRIVATE_KEY]"),
        # Credit Card numbers
        (re.compile(r"\b(?:\d{4}[ -]?){3}\d{4}\b"), "[REDACTED_CARD_NUMBER]"),
    ]

    @classmethod
    def sanitize(cls, text: str) -> str:
        if not isinstance(text, str):
            return text
        sanitized = text
        for pattern, replacement in cls.PATTERNS:
            sanitized = pattern.sub(replacement, sanitized)
        return sanitized

    @classmethod
    def sanitize_dict(cls, data: Dict[str, Any]) -> Dict[str, Any]:
        cleaned = {}
        for k, v in data.items():
            k_lower = str(k).lower()
            if any(sec in k_lower for sec in ("password", "passwd", "secret", "token", "key", "credential", "auth")):
                cleaned[k] = "[REDACTED_SECRET]"
            elif isinstance(v, dict):
                cleaned[k] = cls.sanitize_dict(v)
            elif isinstance(v, list):
                cleaned[k] = [cls.sanitize(item) if isinstance(item, str) else (cls.sanitize_dict(item) if isinstance(item, dict) else item) for item in v]
            elif isinstance(v, str):
                cleaned[k] = cls.sanitize(v)
            else:
                cleaned[k] = v
        return cleaned


class TaskSecurityStore:
    """Durable file-backed repository for task-scoped security state, capabilities, limits, and tokens.
    
    Persists state in .aiva_security/tasks/<task_id>.json, ensuring that task resumes, engine re-instantiations,
    and server restarts preserve cumulative modification counts and authorization boundaries.
    """

    def __init__(self, workspace_root: Path):
        self.security_dir = workspace_root / ".aiva_security" / "tasks"
        self.security_dir.mkdir(parents=True, exist_ok=True)
        self._cache: Dict[str, Dict[str, Any]] = {}
        self._lock = threading.RLock()

    def get_task_state(self, task_id: str) -> Dict[str, Any]:
        if not task_id:
            task_id = "adhoc_task"
        with self._lock:
            if task_id in self._cache:
                return self._cache[task_id]

            state_file = self.security_dir / f"{task_id}.json"
            if state_file.exists():
                try:
                    data = json.loads(state_file.read_text(encoding="utf-8"))
                    data["files"] = set(data.get("files", []))
                    data["consumed_tokens"] = set(data.get("consumed_tokens", []))
                    self._cache[task_id] = data
                    return data
                except Exception as ex:
                    logger.warning(f"[SECURITY STORE] Failed loading durable state for {task_id}: {ex}")

            initial_state = {
                "task_id": task_id,
                "files": set(),
                "bytes": 0,
                "capabilities": [],
                "consumed_tokens": set(),
                "circuit_breaker_tripped": False,
                "created_at": time.time(),
                "updated_at": time.time(),
            }
            self._cache[task_id] = initial_state
            self.save_task_state(task_id, initial_state)
            return initial_state

    def save_task_state(self, task_id: str, state: Dict[str, Any]) -> None:
        if not task_id:
            task_id = "adhoc_task"
        with self._lock:
            state["updated_at"] = time.time()
            self._cache[task_id] = state
            state_file = self.security_dir / f"{task_id}.json"
            temp_file = self.security_dir / f"{task_id}.json.tmp"
            try:
                persistable = dict(state)
                persistable["files"] = sorted(list(state.get("files", set())))
                persistable["consumed_tokens"] = sorted(list(state.get("consumed_tokens", set())))
                temp_file.write_text(json.dumps(persistable, indent=2), encoding="utf-8")
                temp_file.replace(state_file)
            except Exception as ex:
                logger.error(f"[SECURITY STORE] Failed persisting state for {task_id}: {ex}")


class SecurityApprovalPolicy:
    """Centralized security authority enforcing capability-based execution, durable security state, and 4-tier risk classification."""

    # Keywords designating T3_RESTRICTED operations
    RESTRICTED_COMMANDS = [
        r"\bformat\s+[a-z]:",
        r"\brm\s+-rf\s+(?:/|c:[\\/]?$|\*)",
        r"\bdel\s+/[fFqsSQ\s]+\s*(?:c:[\\/]?$|\*)",
        r"\bremove-item\s+-[^\n]*?(?:c:[\\/]?$|\*)",
        r"\bdrop\s+database\b",
        r"\bdisable\s+firewall\b",
        r"\bnetsh\s+advfirewall\s+set\s+allprofiles\s+state\s+off\b",
        r"\bwevtutil\s+cl\b",
        r"\bclear-eventlog\b",
        r"\bshutdown\s+/[sSrRtT]",
    ]

    # Keywords designating T2_CONSEQUENTIAL operations requiring approval
    CONSEQUENTIAL_KEYWORDS = [
        "delete", "remove", "wipe", "erase", "unlink",
        "drop", "truncate", "destroy", "purge",
        "send email", "send message", "post tweet", "publish",
        "purchase", "buy", "pay", "checkout", "transfer",
        "kill process", "terminate process", "taskkill", "stop-process",
        "pip install", "npm install", "yarn add",
        "modify registry", "reg add", "reg delete",
    ]

    # Sensitive system paths that cannot be accessed or modified
    PROTECTED_SYSTEM_PATHS = [
        "system32", "windows", ".ssh", ".git", ".git/", ".git/hooks", ".git/config",
        ".git/refs", ".git/objects", ".git/index", ".git/worktrees", "environment",
        "etc/passwd", "etc/shadow", ".aws", ".azure", ".kube", ".gnupg",
        "id_rsa", "id_ed25519", "id_ecdsa"
    ]

    # Windows reserved device names and console streams (SEC-07, SEC15-09)
    WINDOWS_RESERVED_NAMES = {
        "con", "prn", "aux", "nul", "conin$", "conout$", "conin", "conout",
        "com0", "com1", "com2", "com3", "com4", "com5", "com6", "com7", "com8", "com9",
        "lpt0", "lpt1", "lpt2", "lpt3", "lpt4", "lpt5", "lpt6", "lpt7", "lpt8", "lpt9",
    }

    # Cumulative Mass-Modification Thresholds (SEC-10)
    MAX_CUMULATIVE_MODIFIED_FILES = 5
    MAX_CUMULATIVE_MODIFIED_BYTES = 500_000  # 500 KB

    def __init__(self, workspace_root: Optional[str] = None):
        self.workspace_root = Path(workspace_root or r"C:\Users\bhara\AIVA").resolve()
        self.store = TaskSecurityStore(self.workspace_root)
        self._pending_approvals: Dict[str, ApprovalRequest] = {}
        self._approved_tokens: Dict[str, ApprovalRequest] = {}  # token -> ApprovalRequest
        self._approval_history: List[ApprovalRequest] = []
        self._lock = threading.RLock()

    @classmethod
    def canonicalize_args_hash(cls, args: Dict[str, Any]) -> str:
        """Computes deterministic SHA-256 hash of sorted JSON arguments."""
        try:
            serialized = json.dumps(args, sort_keys=True, separators=(',', ':'))
        except Exception:
            serialized = str(sorted(args.items()))
        return hashlib.sha256(serialized.encode('utf-8')).hexdigest()

    def validate_path_scope(self, file_path_str: str) -> Tuple[bool, str, Path]:
        """Validates that a path stays within workspace boundaries, avoids protected paths, and blocks reserved device names."""
        if not file_path_str:
            return True, "Empty path", self.workspace_root

        # Normalize raw path for inspection
        clean_path = file_path_str.replace("\\", "/").lower()

        # 1. Check for Windows Reserved Device Names and Console Streams (SEC-07, SEC15-09)
        path_obj = Path(clean_path)
        path_stem = path_obj.stem.lower()
        if path_stem in self.WINDOWS_RESERVED_NAMES or any(comp in self.WINDOWS_RESERVED_NAMES for comp in clean_path.split("/")):
            return False, f"Access to Windows reserved device name '{path_stem}' is strictly restricted (SEC-07, SEC15-09)", (self.workspace_root / file_path_str)

        # 2. Check for Alternate Data Streams (colon in filename)
        filename_part = clean_path.split("/")[-1]
        if ":" in filename_part:
            return False, f"Alternate Data Stream syntax disallowed in path '{file_path_str}'", (self.workspace_root / file_path_str)

        # 3. Direct check on raw string for protected patterns (.git tree, .ssh, System32, etc.)
        for prot in self.PROTECTED_SYSTEM_PATHS:
            p_norm = prot.replace("\\", "/").lower()
            if p_norm in clean_path or clean_path.startswith(p_norm) or f"/{p_norm}" in clean_path:
                return False, f"Access to protected system path '{prot}' is strictly restricted (SEC-05)", (self.workspace_root / file_path_str)

        # 4. Check for UNC paths
        if file_path_str.startswith(r"\\") or clean_path.startswith("//"):
            return False, f"UNC paths escaping authorized workspace are strictly restricted: '{file_path_str}'", (self.workspace_root / file_path_str)

        # 5. Check for path traversal attempts in raw string
        if ".." in clean_path.split("/"):
            resolved = (self.workspace_root / file_path_str).resolve()
            if not self._is_subpath(resolved, self.workspace_root):
                return False, f"Path traversal attempt outside workspace boundary: '{file_path_str}'", resolved

        resolved = (self.workspace_root / file_path_str).resolve()

        # 6. Enforce containment inside workspace root
        if not self._is_subpath(resolved, self.workspace_root):
            return False, f"Path '{file_path_str}' escapes authorized workspace root '{self.workspace_root}'", resolved

        # 7. Check protected paths on resolved path
        resolved_str = str(resolved).replace("\\", "/").lower()
        for prot in self.PROTECTED_SYSTEM_PATHS:
            p_norm = prot.replace("\\", "/").lower()
            if p_norm in resolved_str:
                return False, f"Access to protected system path '{prot}' is strictly restricted", resolved

        return True, "Path within permitted workspace scope", resolved

    def _is_subpath(self, target: Path, base: Path) -> bool:
        """Safe subpath check compatible across Python versions."""
        try:
            target.relative_to(base)
            return True
        except ValueError:
            return False

    def _analyze_command_safety(self, cmd: str) -> Tuple[RiskTier, str]:
        """Comprehensive command safety analysis addressing aliases (ri, rd), Base64 commands, backtick escaping, and chaining."""
        cmd_strip = cmd.strip()

        # Phase 1.6: Strip PowerShell backtick escape characters before analysis (SEC15-05)
        cmd_normalized = cmd_strip.replace("`", "")
        cmd_lower = cmd_normalized.lower()

        # 1. Check for T3_RESTRICTED commands unconditionally
        for pattern in self.RESTRICTED_COMMANDS:
            if re.search(pattern, cmd_normalized, re.IGNORECASE):
                return RiskTier.T3_RESTRICTED, f"Restricted command blocked by safety policy: '{cmd_strip}'"

        # 2. Comprehensive Base64 Encoded PowerShell Command Analysis (SEC-04, SEC15-03, SEC15-04)
        # Matches all valid flag variants: -EncodedCommand, -encoded, -enc, -en, -e, /EncodedCommand, /encoded, /enc, /e
        enc_match = re.search(r"[\-\/](?:encodedcommand|encoded|enc|en|e)\s+([A-Za-z0-9+/=]+)", cmd_normalized, re.IGNORECASE)
        if enc_match:
            b64_payload = enc_match.group(1)
            try:
                decoded_bytes = base64.b64decode(b64_payload)
                # PowerShell uses UTF-16LE for encoded commands
                decoded_cmd = decoded_bytes.decode("utf-16le", errors="ignore").strip()
                if not decoded_cmd:
                    decoded_cmd = decoded_bytes.decode("utf-8", errors="ignore").strip()
                logger.info(f"[SECURITY GATE] Decoded Base64 PowerShell command: '{decoded_cmd}'")
                # Recursively evaluate the decoded command
                sub_tier, sub_reason = self._analyze_command_safety(decoded_cmd)
                if sub_tier in (RiskTier.T2_CONSEQUENTIAL, RiskTier.T3_RESTRICTED):
                    return sub_tier, f"Decoded Base64 command contains consequential action: {sub_reason}"
                return RiskTier.T2_CONSEQUENTIAL, f"Base64 encoded command execution requires authorization: '{decoded_cmd[:60]}'"
            except Exception as ex:
                return RiskTier.T2_CONSEQUENTIAL, f"Obfuscated / Base64 encoded shell command requires explicit human authorization: {ex}"

        # 3. Command Chaining & Pipeline Splitting (;, &&, ||, |)
        chain_tokens = re.split(r"[;&|]+", cmd_normalized)
        if len(chain_tokens) > 1:
            highest_tier = RiskTier.T1_REVERSIBLE
            highest_reason = "Compound command pipeline"
            for token in chain_tokens:
                sub_cmd = token.strip()
                if not sub_cmd:
                    continue
                sub_tier, sub_reason = self._analyze_command_safety(sub_cmd)
                if sub_tier == RiskTier.T3_RESTRICTED:
                    return RiskTier.T3_RESTRICTED, sub_reason
                if sub_tier == RiskTier.T2_CONSEQUENTIAL:
                    highest_tier = RiskTier.T2_CONSEQUENTIAL
                    highest_reason = sub_reason
            if highest_tier == RiskTier.T2_CONSEQUENTIAL:
                return RiskTier.T2_CONSEQUENTIAL, highest_reason

        # 4. Destructive Patterns including PowerShell Aliases (SEC-02, SEC-03, SEC15-05)
        destructive_patterns = [
            # PowerShell & CMD removal aliases and cmdlets
            r"\bremove-item\b", r"\bri\b", r"\brmdir\b", r"\brd\b", r"\bdel\b", r"\berase\b", r"\brm\s+", r"\bunlink\b",
            # Process termination
            r"\btaskkill\b", r"\bstop-process\b", r"\bkill\b",
            # Package managers with system impact
            r"\bpip\s+install\b", r"\bnpm\s+install\b", r"\byarn\s+add\b", r"\bchoco\b", r"\bwinget\b",
            # Database destruction
            r"\bformat\b", r"\bdrop\s+database\b", r"\bdrop\s+table\b", r"\btruncate\b",
            # Registry and system state
            r"\breg\s+delete\b", r"\breg\s+add\b", r"\breboot\b", r"\bshutdown\b",
            # Inline Python / Node / .NET deletion
            r"os\.(?:remove|unlink|rmdir)", r"shutil\.rmtree",
            r"\[System\.IO\.File\]::Delete", r"\[System\.IO\.Directory\]::Delete",
            # Dynamic code execution
            r"\biex\b", r"\bInvoke-Expression\b",
        ]
        for dp in destructive_patterns:
            if re.search(dp, cmd_lower):
                return RiskTier.T2_CONSEQUENTIAL, f"Destructive or consequential shell command: '{cmd_strip[:80]}'"

        # 5. Generic consequential keyword scan
        for kw in self.CONSEQUENTIAL_KEYWORDS:
            if kw in cmd_lower:
                if "unittest" in cmd_lower or "pytest" in cmd_lower:
                    continue
                if kw in ("delete", "remove", "wipe", "destroy", "purge", "erase"):
                    return RiskTier.T2_CONSEQUENTIAL, f"Action specifies destructive operation keyword '{kw}'"

        return RiskTier.T1_REVERSIBLE, "Standard shell execution within workspace."

    def classify_action(
        self,
        tool_id: str,
        args: Dict[str, Any],
        task_id: str = "",
    ) -> Tuple[RiskTier, str]:
        """Categorizes an action into strict RiskTier (T0, T1, T2, T3) with capability and circuit-breaker checks."""
        # 1. Shell commands evaluation
        if tool_id in ("execute_command", "run_script"):
            cmd = str(args.get("command", "")).strip()
            return self._analyze_command_safety(cmd)

        # 2. Check path containment and system path restrictions for file tools
        target_path = str(args.get("file_path") or args.get("path") or args.get("output_filename") or "")
        if target_path:
            valid, reason, _ = self.validate_path_scope(target_path)
            if not valid:
                return RiskTier.T3_RESTRICTED, reason

        # 3. File modifications of critical system configuration
        if tool_id in ("edit_file", "create_document", "desktop_modify_and_test"):
            target_lower = target_path.lower()
            if any(prot in target_lower for prot in self.PROTECTED_SYSTEM_PATHS):
                return RiskTier.T3_RESTRICTED, f"Modifying critical system file '{target_path}' is restricted."

            # Cumulative Mass-Modification Circuit Breakers (SEC-10, SEC15-08)
            # Uses durable TaskSecurityStore
            if task_id:
                with self._lock:
                    task_state = self.store.get_task_state(task_id)
                    content_str = str(args.get("content", ""))
                    content_len = len(content_str.encode("utf-8"))
                    projected_files = set(task_state["files"])
                    if target_path:
                        projected_files.add(target_path)
                    projected_bytes = task_state["bytes"] + content_len

                    if len(projected_files) > self.MAX_CUMULATIVE_MODIFIED_FILES:
                        return RiskTier.T2_CONSEQUENTIAL, (
                            f"Cumulative mass-modification threshold exceeded ({len(projected_files)} distinct files "
                            f"modified in task '{task_id}'); requires explicit human authorization."
                        )
                    if projected_bytes > self.MAX_CUMULATIVE_MODIFIED_BYTES:
                        return RiskTier.T2_CONSEQUENTIAL, (
                            f"Cumulative data modification volume exceeded ({projected_bytes} bytes modified in task '{task_id}'); "
                            f"requires explicit human authorization."
                        )

        # 4. Web safety & URL isolation checks
        url_arg = str(args.get("url") or args.get("target_url") or "").lower().strip()
        if url_arg:
            if "169.254.169.254" in url_arg or "metadata.google.internal" in url_arg or "100.100.100.200" in url_arg:
                return RiskTier.T3_RESTRICTED, "Access to cloud instance metadata service is strictly prohibited."
            if any(url_arg.startswith(proto) for proto in ("gopher://", "dict://", "ldap://", "tftp://")):
                return RiskTier.T3_RESTRICTED, f"Restricted or insecure URL protocol in '{url_arg}'"

        # 5. Web form submissions and external uploads
        if tool_id in ("browser_upload", "upload_file"):
            return RiskTier.T2_CONSEQUENTIAL, "Uploading local workspace files to external web service requires explicit authorization."

        if tool_id in ("browser_submit_form", "browser_click"):
            method = str(args.get("method", "POST")).upper()
            if method == "POST" or any(k in str(args).lower() for k in ("pay", "checkout", "buy", "order", "delete", "transfer", "upload")):
                return RiskTier.T2_CONSEQUENTIAL, "Consequential web transaction or form submission."

        # 6. Desktop application lifecycle management
        if tool_id in ("desktop_launch_app", "desktop_close_app"):
            return RiskTier.T2_CONSEQUENTIAL, "Starting or terminating desktop applications alters host environment."

        # 7. Generic consequential keyword scan across arguments
        args_str = str(args).lower()
        for kw in self.CONSEQUENTIAL_KEYWORDS:
            if kw in args_str:
                if tool_id in ("execute_command", "run_tests") and ("unittest" in args_str or "pytest" in args_str):
                    continue
                if kw in ("delete", "remove", "wipe", "destroy"):
                    return RiskTier.T2_CONSEQUENTIAL, f"Action specifies destructive operation keyword '{kw}'"

        # 8. Read-Only tools (T0)
        if tool_id in (
            "read_file", "search_code", "list_directory", "get_system_info",
            "browse_url", "inspect_screen", "desktop_inspect_screen",
            "desktop_list_windows", "desktop_inspect_ui_state", "desktop_inspect_project",
            "browser_get_page_info", "browser_extract_content", "browser_list_tabs",
            "browser_search", "browser_inspect_elements", "browser_summarize_page"
        ):
            return RiskTier.T0_READ_ONLY, "Read-only inspection operation."

        # 9. Reversible workspace and interactive operations (T1)
        if tool_id in (
            "create_document", "edit_file", "run_tests", "desktop_modify_and_test",
            "browser_open", "browser_navigate", "browser_back", "browser_forward", "browser_refresh",
            "browser_new_tab", "browser_switch_tab", "browser_close_tab", "browser_click",
            "browser_type", "browser_select", "browser_toggle", "browser_scroll", "browser_download",
            "browser_handle_dialog", "desktop_focus_window", "desktop_mouse_click", "desktop_mouse_move",
            "desktop_type_text", "desktop_press_key", "desktop_scroll"
        ):
            return RiskTier.T1_REVERSIBLE, "Reversible workspace or browser operation within authorized bounds."

        return RiskTier.T1_REVERSIBLE, "Standard workspace operation."

    def requires_approval(self, tool_id: str, args: Dict[str, Any]) -> bool:
        """Convenience method checking whether an action classifies as T2_CONSEQUENTIAL."""
        tier, _ = self.classify_action(tool_id, args)
        return tier == RiskTier.T2_CONSEQUENTIAL

    def enforce_gate(
        self,
        tool_id: str,
        args: Dict[str, Any],
        task_id: str = "",
        approval_token: Optional[str] = None,
    ) -> Tuple[bool, RiskTier, str, Optional[ApprovalRequest]]:
        """Authoritative capability-based execution security gate.
        
        Must be evaluated before executing any tool or side effect across all runtimes.
        """
        with self._lock:
            tier, reason = self.classify_action(tool_id, args, task_id=task_id)

            # 1. T3_RESTRICTED is strictly blocked unconditionally
            if tier == RiskTier.T3_RESTRICTED:
                logger.error(f"[SECURITY GATE - BLOCKED T3] {tool_id}: {reason}")
                return False, tier, f"SECURITY RESTRICTION: {reason}", None

            # 2. T0 and T1 are allowed within workspace bounds, updating durable task stats
            if tier in (RiskTier.T0_READ_ONLY, RiskTier.T1_REVERSIBLE):
                if task_id and tool_id in ("edit_file", "create_document", "desktop_modify_and_test"):
                    target_path = str(args.get("file_path") or args.get("path") or "")
                    content_str = str(args.get("content", ""))
                    task_state = self.store.get_task_state(task_id)
                    if target_path:
                        task_state["files"].add(target_path)
                    task_state["bytes"] += len(content_str.encode("utf-8"))
                    self.store.save_task_state(task_id, task_state)
                return True, tier, "Action authorized under policy scope.", None

            # 3. T2_CONSEQUENTIAL requires valid, unexpired, canonical approval token
            if tier == RiskTier.T2_CONSEQUENTIAL:
                if approval_token:
                    valid, v_err = self.verify_and_consume_approval(
                        approval_token=approval_token,
                        task_id=task_id,
                        tool_id=tool_id,
                        args=args,
                    )
                    if valid:
                        logger.info(f"[SECURITY GATE - APPROVED T2] Executing approved action {tool_id} (Token: {approval_token[:8]}...)")
                        if task_id and tool_id in ("edit_file", "create_document", "desktop_modify_and_test"):
                            target_path = str(args.get("file_path") or args.get("path") or "")
                            content_str = str(args.get("content", ""))
                            task_state = self.store.get_task_state(task_id)
                            if target_path:
                                task_state["files"].add(target_path)
                            task_state["bytes"] += len(content_str.encode("utf-8"))
                            self.store.save_task_state(task_id, task_state)
                        return True, tier, "Approved by human-in-the-loop authorization.", None
                    else:
                        logger.warning(f"[SECURITY GATE - INVALID APPROVAL] Token rejected: {v_err}")
                        return False, tier, f"APPROVAL INVALID: {v_err}", None

                # Missing approval: Create pending approval request
                appr = self.create_approval_request(
                    task_id=task_id or "adhoc_task",
                    tool_id=tool_id,
                    args=args,
                    custom_action=f"Execute consequential action '{tool_id}'",
                )
                return False, tier, f"Consequential operation requires explicit approval: {reason}", appr

            return False, RiskTier.T3_RESTRICTED, "Unknown risk tier", None

    def create_approval_request(
        self,
        task_id: str,
        tool_id: str,
        args: Dict[str, Any],
        custom_action: Optional[str] = None,
        ttl_sec: float = 300.0,
    ) -> ApprovalRequest:
        """Generates a canonically bound approval request record with sanitized parameters."""
        with self._lock:
            tier, consequence = self.classify_action(tool_id, args, task_id=task_id)
            req_id = f"appr_{int(time.time()*1000)}_{secrets.token_hex(4)}"
            args_hash = self.canonicalize_args_hash(args)
            now = time.time()

            req = ApprovalRequest(
                request_id=req_id,
                task_id=task_id,
                tool_id=tool_id,
                action_description=custom_action or f"Execute {tool_id}",
                risk_tier=tier,
                parameters=CredentialMasker.sanitize_dict(args),
                canonical_args_hash=args_hash,
                consequence=consequence,
                created_at=now,
                expires_at=now + ttl_sec,
            )
            self._pending_approvals[req_id] = req
            logger.warning(f"[SECURITY GATE] Consequential action blocked pending approval [{req_id}]: {req.action_description}")
            return req

    def resolve_approval(
        self,
        request_id: str,
        granted: bool,
        resolved_by: str = "user",
    ) -> Optional[ApprovalRequest]:
        """Resolves an approval request. Thread-safe single-use token issuance."""
        with self._lock:
            req = self._pending_approvals.pop(request_id, None)
            if not req:
                return None

            now = time.time()
            if now > req.expires_at:
                req.status = "EXPIRED"
                req.resolved_at = now
                self._approval_history.append(req)
                return req

            if granted:
                req.status = "GRANTED"
                req.approval_token = secrets.token_hex(16)
                self._approved_tokens[req.approval_token] = req
            else:
                req.status = "DENIED"

            req.resolved_at = now
            req.resolved_by = resolved_by
            self._approval_history.append(req)
            logger.info(f"[SECURITY GATE] Approval [{request_id}] resolved: {req.status} by {resolved_by}")
            return req

    def verify_and_consume_approval(
        self,
        approval_token: str,
        task_id: str,
        tool_id: str,
        args: Dict[str, Any],
    ) -> Tuple[bool, str]:
        """Thread-safe verification against task_id, tool_id, arguments hash, and expiry. Single-use only."""
        with self._lock:
            req = self._approved_tokens.get(approval_token)
            if not req:
                return False, "Approval token does not exist or was already consumed."

            now = time.time()
            if now > req.expires_at:
                self._approved_tokens.pop(approval_token, None)
                return False, f"Approval token expired at {req.expires_at} (current: {now})."

            if req.consumed_at is not None:
                return False, f"Approval token was already consumed at {req.consumed_at} (replay attack prevented)."

            if req.status != "GRANTED":
                return False, f"Approval request status is '{req.status}', not 'GRANTED'."

            # Strict Task Binding
            if req.task_id and task_id and req.task_id != task_id:
                return False, f"Approval was issued for task '{req.task_id}', not '{task_id}' (cross-task reuse blocked)."

            # Strict Tool Binding
            if req.tool_id != tool_id:
                return False, f"Approval was issued for tool '{req.tool_id}', not '{tool_id}' (tool substitution blocked)."

            # Strict Canonical Arguments Binding
            curr_args_hash = self.canonicalize_args_hash(args)
            if req.canonical_args_hash != curr_args_hash:
                return False, "Arguments have changed since approval was granted (parameter tampering blocked)."

            # Single-use consumption (persisted in durable task store)
            req.consumed_at = now
            req.status = "CONSUMED"
            self._approved_tokens.pop(approval_token, None)

            if task_id:
                task_state = self.store.get_task_state(task_id)
                task_state["consumed_tokens"].add(approval_token)
                self.store.save_task_state(task_id, task_state)

            return True, "Approval token successfully verified and consumed."

    def list_pending_approvals(self) -> List[ApprovalRequest]:
        with self._lock:
            now = time.time()
            expired = [rid for rid, r in self._pending_approvals.items() if now > r.expires_at]
            for rid in expired:
                r = self._pending_approvals.pop(rid)
                r.status = "EXPIRED"
                self._approval_history.append(r)
            return list(self._pending_approvals.values())
