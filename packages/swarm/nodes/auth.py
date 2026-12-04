"""AIVA Distributed Node Security & Authentication Module.

Handles token-based mutual authentication, request timestamp validation,
replay attack defense, request idempotency/deduplication, and strict path sandboxing.
"""

from __future__ import annotations

import hmac
import hashlib
import json
import logging
import os
import time
from pathlib import Path
from typing import Any, Dict, Optional, Set, Tuple

logger = logging.getLogger("NodeSecurity")

# Default permitted cluster workspace
DEFAULT_AIVA_WORKSPACE = os.environ.get("AIVA_WORKSPACE_DIR", r"C:\AIVA_Workspace")

# Maximum clock skew allowed for request timestamps (seconds)
MAX_CLOCK_SKEW_SECONDS = 60.0

# Supported capability whitelist
CAPABILITY_ACTION_MAP = {
    "application_launch": {"launch_application"},
    "system_info": {"get_system_info"},
    "file_operations": {"create_file", "read_file", "delete_file"},
    "android_system_info": {"get_system_info", "android_system_info"},
    "android_app_launch": {"launch_application", "android_app_launch"},
    "android_notification": {"create_notification", "android_notification"},
    "android_note_action": {"create_note", "android_note_action"},
    "android_voice_interaction": {"speak_response", "android_voice_interaction"},
}

# Application whitelist for application_launch capability
APPROVED_APPLICATIONS = {
    "notepad": "notepad.exe",
    "notepad.exe": "notepad.exe",
    "calc": "calc.exe",
    "calc.exe": "calc.exe",
    "calculator": "calc.exe",
}


class NodeSecurityManager:
    """Enforces authentication, authorization, replay defense, and path sandboxing."""

    def __init__(
        self,
        cluster_token: Optional[str] = None,
        workspace_dir: str = DEFAULT_AIVA_WORKSPACE,
    ):
        self.workspace_dir = os.path.abspath(workspace_dir)
        os.makedirs(self.workspace_dir, exist_ok=True)
        
        # Load cluster token from param, env, or local secret file
        self.cluster_token = (
            cluster_token
            or os.environ.get("AIVA_CLUSTER_TOKEN")
            or self._load_or_create_local_token()
        )
        
        # Request idempotency cache: {request_id: (timestamp, status, cached_receipt)}
        self._processed_requests: Dict[str, Tuple[float, str, Optional[Dict[str, Any]]]] = {}
        # Maximum entries to retain in cache
        self._max_cache_size = 1000
        # Anti-replay sliding nonce cache: {nonce: timestamp}
        self._seen_nonces: Dict[str, float] = {}

    def _load_or_create_local_token(self) -> str:
        """Loads cluster token from local config or generates a default node token."""
        token_path = os.path.join(self.workspace_dir, ".aiva_node_token")
        if os.path.exists(token_path):
            try:
                with open(token_path, "r", encoding="utf-8") as f:
                    t = f.read().strip()
                    if t:
                        return t
            except Exception as e:
                logger.warning(f"Failed to read existing node token from {token_path}: {e}")
                
        # Generate stable local cluster token
        generated_token = hashlib.sha256(f"aiva-cluster-node-{time.time()}".encode()).hexdigest()[:32]
        try:
            with open(token_path, "w", encoding="utf-8") as f:
                f.write(generated_token)
            # Restrict permissions on Windows if possible
            os.chmod(token_path, 0o600)
        except Exception as e:
            logger.warning(f"Could not persist cluster token to {token_path}: {e}")
        return generated_token

    def validate_auth_token(self, provided_token: Optional[str]) -> bool:
        """Validates the incoming node or orchestrator authentication token."""
        if not provided_token or not self.cluster_token:
            return False
        return hmac.compare_digest(provided_token.strip(), self.cluster_token.strip())

    def validate_timestamp(self, request_timestamp: Optional[float]) -> Tuple[bool, str]:
        """Ensures request timestamp is within permitted clock skew to prevent replay attacks."""
        if request_timestamp is None:
            return False, "MISSING_REQUEST_TIMESTAMP"
        
        now = time.time()
        skew = abs(now - float(request_timestamp))
        if skew > MAX_CLOCK_SKEW_SECONDS:
            return False, f"TIMESTAMP_SKEW_EXCEEDED: skew {skew:.2f}s exceeds limit {MAX_CLOCK_SKEW_SECONDS}s"
        return True, "OK"

    def validate_nonce(self, nonce: Optional[str]) -> Tuple[bool, str]:
        """Validates that nonce is unique and has not been seen within sliding window."""
        if not nonce:
            return True, "NO_NONCE"
        now = time.time()
        # Prune nonces older than 120s
        self._seen_nonces = {n: ts for n, ts in self._seen_nonces.items() if now - ts < 120.0}
        if nonce in self._seen_nonces:
            return False, "NONCE_REPLAYED"
        self._seen_nonces[nonce] = now
        return True, "OK"

    def validate_request_auth(
        self,
        token: Optional[str],
        timestamp: Optional[float],
        nonce: Optional[str] = None,
    ) -> Tuple[bool, str]:
        """Enforces token equality, timestamp freshness, and nonce replay defense."""
        if not self.validate_auth_token(token):
            return False, "UNAUTHORIZED_TOKEN"
        ts_ok, ts_err = self.validate_timestamp(timestamp)
        if not ts_ok:
            return False, ts_err
        if nonce:
            nonce_ok, nonce_err = self.validate_nonce(nonce)
            if not nonce_ok:
                return False, nonce_err
        return True, "AUTHORIZED"

    def check_duplicate_request(
        self, request_id: str
    ) -> Tuple[bool, Optional[str], Optional[Dict[str, Any]]]:
        """Checks if request_id has already been processed or is currently in flight.
        
        Returns: (is_duplicate, status, cached_receipt)
        """
        self._prune_cache()
        if request_id in self._processed_requests:
            _, status, cached_receipt = self._processed_requests[request_id]
            return True, status, cached_receipt
        return False, None, None

    def record_request_in_flight(self, request_id: str) -> None:
        """Marks a request as currently executing."""
        self._prune_cache()
        self._processed_requests[request_id] = (time.time(), "IN_FLIGHT", None)

    def record_request_completed(self, request_id: str, receipt: Dict[str, Any]) -> None:
        """Records completed execution receipt for idempotency retrieval."""
        self._processed_requests[request_id] = (time.time(), "COMPLETED", receipt)

    def _prune_cache(self) -> None:
        """Evicts cache entries older than 3600 seconds."""
        now = time.time()
        expired = [
            req_id for req_id, (ts, _, _) in self._processed_requests.items()
            if now - ts > 3600
        ]
        for req_id in expired:
            del self._processed_requests[req_id]

    def validate_capability_action(self, capability: str, action: str) -> Tuple[bool, str]:
        """Enforces capability authorization against the strict action whitelist."""
        allowed_actions = CAPABILITY_ACTION_MAP.get(capability)
        if not allowed_actions:
            return False, f"UNSUPPORTED_CAPABILITY: {capability}"
        if action not in allowed_actions:
            return False, f"UNAUTHORIZED_ACTION: action '{action}' is not permitted under capability '{capability}'"
        return True, "OK"

    def validate_application_name(self, app_name: str) -> Tuple[bool, str, Optional[str]]:
        """Validates that requested application is within the approved application whitelist."""
        if not app_name:
            return False, "EMPTY_APPLICATION_NAME", None
        
        cleaned = app_name.strip().lower()
        if cleaned in APPROVED_APPLICATIONS:
            return True, "OK", APPROVED_APPLICATIONS[cleaned]
        
        return False, f"APPLICATION_NOT_APPROVED: '{app_name}' is not in approved application whitelist", None

    def sandbox_file_path(self, relative_or_absolute_path: str) -> Tuple[bool, str, Optional[str]]:
        """Strictly validates that the target file path resides entirely within AIVA_WORKSPACE.
        
        Prevents directory traversal attacks (../), drive escapes, and unauthorized filesystem access.
        """
        if not relative_or_absolute_path:
            return False, "EMPTY_FILE_PATH", None
        
        # Strip dangerous null bytes or control characters
        cleaned = relative_or_absolute_path.strip().replace("\0", "")
        
        # If relative, anchor to workspace directory
        if not os.path.isabs(cleaned):
            target_path = os.path.join(self.workspace_dir, cleaned)
        else:
            target_path = cleaned

        # Resolve canonical absolute path resolving symlinks
        canonical_target = os.path.realpath(target_path)
        canonical_workspace = os.path.realpath(self.workspace_dir)

        # Enforce boundary: canonical_target must start with canonical_workspace
        try:
            common = os.path.commonpath([canonical_workspace, canonical_target])
            if common != canonical_workspace:
                return False, f"SANDBOX_VIOLATION: path '{cleaned}' escapes workspace '{self.workspace_dir}'", None
        except Exception as e:
            return False, f"INVALID_PATH: {e}", None

        return True, "OK", canonical_target
