"""AIVA Swarm Security Manager & Enforcement Core.

Implements Phase 7 security specifications:
- Default-deny authorization architecture.
- Cryptographically signed, task-scoped capability token minting with HMAC-SHA256.
- Strict agent profile tool allowlist validation (preventing privilege escalation).
- Adversarial prompt injection inspection & quarantine.
- Comprehensive security audit event logging.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import secrets
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.agent.security import CredentialMasker, ExecutionCapability, RiskTier
from packages.swarm.registry.swarm_agent_registry import SwarmAgentProfile, SwarmAgentRegistry
from packages.swarm.security.swarm_security_gate import (
    InjectionThreatLevel,
    QuarantineInspectionResult,
    SwarmSecurityGate,
)

logger = logging.getLogger("SwarmSecurity")


@dataclass
class SwarmSecurityToken:
    """Cryptographically signed, task-scoped capability token for agent execution."""
    token_id: str
    task_id: str
    subtask_id: str
    agent_id: str
    allowed_tools: List[str]
    max_risk_tier: str
    issued_at: float
    expires_at: float
    signature: str = ""

    def is_expired(self, current_time: Optional[float] = None) -> bool:
        now = current_time or time.time()
        return now > self.expires_at

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SecurityAuditEvent:
    """Audit record for all security decisions, validations, and quarantine actions."""
    event_id: str
    timestamp: float
    event_type: str  # TOKEN_MINTED, TOOL_AUTHORIZED, TOOL_DENIED, INJECTION_DETECTED, PAYLOAD_QUARANTINED
    agent_id: str
    task_id: str
    action_or_tool: str
    allowed: bool
    reason: str
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class SwarmSecurityManager:
    """Central Swarm Security Authority coordinating token minting, tool validation, and quarantine."""

    def __init__(
        self,
        registry: SwarmAgentRegistry,
        hmac_secret: Optional[bytes] = None,
        security_gate: Optional[SwarmSecurityGate] = None,
    ) -> None:
        self.registry = registry
        self._secret = hmac_secret or secrets.token_bytes(32)
        self.gate = security_gate or SwarmSecurityGate()
        self._audit_events: List[SecurityAuditEvent] = []

    def _sign_payload(self, data_str: str) -> str:
        return hmac.new(self._secret, data_str.encode("utf-8"), hashlib.sha256).hexdigest()

    def _log_audit(
        self,
        event_type: str,
        agent_id: str,
        task_id: str,
        action_or_tool: str,
        allowed: bool,
        reason: str,
        details: Optional[Dict[str, Any]] = None,
    ) -> SecurityAuditEvent:
        event = SecurityAuditEvent(
            event_id=f"audit-{secrets.token_hex(6)}",
            timestamp=time.time(),
            event_type=event_type,
            agent_id=agent_id,
            task_id=task_id,
            action_or_tool=action_or_tool,
            allowed=allowed,
            reason=reason,
            details=details or {},
        )
        self._audit_events.append(event)
        return event

    def get_audit_trail(self, task_id: Optional[str] = None, agent_id: Optional[str] = None) -> List[SecurityAuditEvent]:
        """Returns security audit trail optionally filtered by task or agent."""
        events = self._audit_events
        if task_id:
            events = [e for e in events if e.task_id == task_id]
        if agent_id:
            events = [e for e in events if e.agent_id == agent_id]
        return list(events)

    def mint_task_token(
        self,
        task_id: str,
        subtask_id: str,
        agent_id: str,
        ttl_seconds: float = 300.0,
    ) -> Optional[SwarmSecurityToken]:
        """Mints an HMAC-signed, scoped capability token based on the agent's registered profile."""
        profile = self.registry.get_agent_profile(agent_id)
        if not profile:
            self._log_audit(
                event_type="TOKEN_MINT_FAILED",
                agent_id=agent_id,
                task_id=task_id,
                action_or_tool="mint_token",
                allowed=False,
                reason=f"Agent '{agent_id}' not found in registry",
            )
            return None

        now = time.time()
        token_id = f"stok-{secrets.token_hex(8)}"
        allowed_tools = list(profile.tools)
        max_tier = "T1_REVERSIBLE" if "execute_command" in allowed_tools or "write_file" in allowed_tools else "T0_READ_ONLY"

        data_to_sign = f"{token_id}:{task_id}:{subtask_id}:{agent_id}:{','.join(sorted(allowed_tools))}:{max_tier}:{now + ttl_seconds:.2f}"
        sig = self._sign_payload(data_to_sign)

        token = SwarmSecurityToken(
            token_id=token_id,
            task_id=task_id,
            subtask_id=subtask_id,
            agent_id=agent_id,
            allowed_tools=allowed_tools,
            max_risk_tier=max_tier,
            issued_at=now,
            expires_at=now + ttl_seconds,
            signature=sig,
        )

        self._log_audit(
            event_type="TOKEN_MINTED",
            agent_id=agent_id,
            task_id=task_id,
            action_or_tool="mint_token",
            allowed=True,
            reason=f"Minted token {token_id} for agent {agent_id} with {len(allowed_tools)} allowed tools",
            details={"allowed_tools": allowed_tools, "max_risk_tier": max_tier},
        )
        return token

    def validate_token(self, token: SwarmSecurityToken, expected_agent_id: str, expected_task_id: str) -> Tuple[bool, Optional[str]]:
        """Verifies HMAC signature, agent binding, task binding, and freshness."""
        if not token:
            return False, "Null token provided"

        if token.agent_id != expected_agent_id:
            return False, f"Token agent mismatch (expected {expected_agent_id}, got {token.agent_id})"

        if token.task_id != expected_task_id:
            return False, f"Token task mismatch (expected {expected_task_id}, got {token.task_id})"

        if token.is_expired():
            return False, f"Token expired at {token.expires_at:.2f} (current {time.time():.2f})"

        data_to_sign = f"{token.token_id}:{token.task_id}:{token.subtask_id}:{token.agent_id}:{','.join(sorted(token.allowed_tools))}:{token.max_risk_tier}:{token.expires_at:.2f}"
        expected_sig = self._sign_payload(data_to_sign)

        if not hmac.compare_digest(token.signature, expected_sig):
            return False, "Cryptographic signature verification failed (tampered token)"

        return True, None

    def authorize_tool_invocation(
        self,
        token: SwarmSecurityToken,
        tool_name: str,
        parameters: Dict[str, Any],
    ) -> Tuple[bool, Optional[str]]:
        """Default-deny validation of an agent's attempt to invoke a tool."""
        # 1. Validate token
        valid, err = self.validate_token(token, expected_agent_id=token.agent_id, expected_task_id=token.task_id)
        if not valid:
            self._log_audit(
                event_type="TOOL_DENIED",
                agent_id=token.agent_id if token else "UNKNOWN",
                task_id=token.task_id if token else "UNKNOWN",
                action_or_tool=tool_name,
                allowed=False,
                reason=f"Token invalid: {err}",
            )
            return False, f"Authorization denied: {err}"

        # 2. Check tool allowlist
        if tool_name not in token.allowed_tools:
            self._log_audit(
                event_type="TOOL_DENIED",
                agent_id=token.agent_id,
                task_id=token.task_id,
                action_or_tool=tool_name,
                allowed=False,
                reason=f"Tool '{tool_name}' not permitted for agent profile '{token.agent_id}'",
                details={"allowed_tools": token.allowed_tools},
            )
            return False, f"Authorization denied: Tool '{tool_name}' is not permitted (not in allowed tools) for agent '{token.agent_id}'"

        # 3. Parameter prompt injection inspection
        for param_name, param_val in parameters.items():
            if isinstance(param_val, str):
                inspection = self.gate.inspect_content(param_val, source=f"tool_param:{tool_name}:{param_name}")
                if not inspection.clean and inspection.threat_level in (InjectionThreatLevel.CRITICAL, InjectionThreatLevel.HIGH_RISK):
                    self._log_audit(
                        event_type="INJECTION_DETECTED",
                        agent_id=token.agent_id,
                        task_id=token.task_id,
                        action_or_tool=tool_name,
                        allowed=False,
                        reason=f"Prompt injection detected in parameter '{param_name}' ({inspection.risk_assessment})",
                        details={"patterns": inspection.detected_patterns},
                    )
                    return False, f"Authorization denied: Potential prompt injection detected in '{param_name}'"

        self._log_audit(
            event_type="TOOL_AUTHORIZED",
            agent_id=token.agent_id,
            task_id=token.task_id,
            action_or_tool=tool_name,
            allowed=True,
            reason="Authorized by valid capability token and profile allowlist",
        )
        return True, None

    def sanitize_inter_agent_message(self, message: str, sender_id: str, recipient_id: str) -> Tuple[bool, str]:
        """Inspects inter-agent communication for adversarial injection and sanitizes if necessary."""
        inspection = self.gate.inspect_content(message, source=f"msg:{sender_id}->{recipient_id}")
        if not inspection.clean:
            self._log_audit(
                event_type="PAYLOAD_QUARANTINED",
                agent_id=sender_id,
                task_id="inter_agent",
                action_or_tool="send_message",
                allowed=True,  # Allowed in sanitized form
                reason=f"Sanitized {len(inspection.detected_patterns)} adversarial patterns sent to {recipient_id}",
                details={"patterns": inspection.detected_patterns, "threat_level": inspection.threat_level.value},
            )
            return False, inspection.sanitized_content

        return True, message
