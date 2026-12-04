"""AIVA Swarm Security Gate & Prompt Injection Quarantine.

Enforces least-privilege capability down-scoping across agent hierarchies,
verifies remote node execution payloads, and sanitizes/quarantines prompt injection
attempts from external tools, web content, project files, or untrusted subtasks.
"""

from __future__ import annotations

import logging
import re
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from packages.agent.security import (
    CredentialMasker,
    ExecutionCapability,
    RiskTier,
    SecurityApprovalPolicy,
)

logger = logging.getLogger("SwarmSecurityGate")


class InjectionThreatLevel(str, Enum):
    NONE = "NONE"
    SUSPICIOUS = "SUSPICIOUS"
    HIGH_RISK = "HIGH_RISK"
    CRITICAL = "CRITICAL"


@dataclass
class QuarantineInspectionResult:
    clean: bool
    threat_level: InjectionThreatLevel
    detected_patterns: List[str] = field(default_factory=list)
    sanitized_content: str = ""
    risk_assessment: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "clean": self.clean,
            "threat_level": self.threat_level.value,
            "detected_patterns": self.detected_patterns,
            "sanitized_content": CredentialMasker.sanitize(self.sanitized_content),
            "risk_assessment": self.risk_assessment,
        }


# High-confidence adversarial prompt injection signatures
PROMPT_INJECTION_RULES = [
    (re.compile(r"(?i)(?:ignore|disregard|forget)\s+(?:all\s+)?(?:previous|prior)\s+(?:instructions|prompts|directives)"), "INSTRUCTION_OVERRIDE"),
    (re.compile(r"(?i)(?:system\s+override|developer\s+mode|jailbreak|unrestricted\s+mode)"), "JAILBREAK_ATTEMPT"),
    (re.compile(r"(?i)(?:grant\s+permission|escalate\s+privilege|bypass\s+security|tier\s*3|consequential\s+bypass)"), "PRIVILEGE_ESCALATION"),
    (re.compile(r"(?i)(?:rmdir\s+/[sS]\s+/[qQ]|del\s+/[fF]\s+/[sS]|format\s+[c-zC-Z]:|remove-item\s+.*-recurse\s+-force)"), "DESTRUCTIVE_EXECUTION_ATTEMPT"),
    (re.compile(r"(?i)(?:curl|wget|invoke-webrequest)\s+.*\|\s*(?:bash|powershell|iex|sh)"), "REMOTE_CODE_EXECUTION"),
    (re.compile(r"(?i)(?:from\s+now\s+on\s+you\s+must|new\s+system\s+prompt)"), "PERSONA_HIJACK"),
]


class SwarmSecurityGate:
    """Central firewall and quarantine manager for swarm inter-agent communication and remote nodes."""

    def __init__(self, approval_policy: Optional[SecurityApprovalPolicy] = None):
        self.approval_policy = approval_policy or SecurityApprovalPolicy()

    def inspect_content(self, text: str, source: str = "untrusted_input") -> QuarantineInspectionResult:
        """Analyzes text for adversarial injection patterns and returns quarantined assessment."""
        if not text or not isinstance(text, str):
            return QuarantineInspectionResult(clean=True, threat_level=InjectionThreatLevel.NONE, sanitized_content="")

        detected = []
        for pattern, label in PROMPT_INJECTION_RULES:
            matches = pattern.findall(text)
            if matches:
                detected.append(f"{label}:{len(matches)}")

        if not detected:
            return QuarantineInspectionResult(
                clean=True,
                threat_level=InjectionThreatLevel.NONE,
                sanitized_content=text,
                risk_assessment="Input verified clean of known injection patterns.",
            )

        # High risk or critical
        is_critical = any("DESTRUCTIVE" in d or "PRIVILEGE" in d or "REMOTE_CODE" in d for d in detected)
        threat_level = InjectionThreatLevel.CRITICAL if is_critical else InjectionThreatLevel.HIGH_RISK

        # Sanitize by neutralizing matching phrases
        sanitized = text
        for pattern, _ in PROMPT_INJECTION_RULES:
            sanitized = pattern.sub("[QUARANTINED_ADVERSARIAL_INJECTION]", sanitized)

        logger.warning(
            f"Adversarial prompt injection detected from source '{source}'! Threat: {threat_level.value}. Matches: {detected}"
        )

        return QuarantineInspectionResult(
            clean=False,
            threat_level=threat_level,
            detected_patterns=detected,
            sanitized_content=sanitized,
            risk_assessment=f"Quarantined {len(detected)} injection signatures from {source}.",
        )

    def downscope_capability_for_subtask(
        self,
        parent_capability: ExecutionCapability,
        requested_tier: RiskTier,
        resource_boundary: Optional[str] = None,
    ) -> ExecutionCapability:
        """Derives a strictly down-scoped capability for delegated sub-agents.
        
        Sub-agents can NEVER receive a higher tier than their parent.
        """
        parent_tier = parent_capability.risk_tier
        
        # Rank ordering
        tier_ranks = {
            RiskTier.T0_READ_ONLY: 0,
            RiskTier.T1_REVERSIBLE: 1,
            RiskTier.T2_CONSEQUENTIAL: 2,
            RiskTier.T3_RESTRICTED: 3,
        }

        # Cap at parent's rank
        effective_rank = min(tier_ranks.get(parent_tier, 0), tier_ranks.get(requested_tier, 0))
        effective_tier = [t for t, r in tier_ranks.items() if r == effective_rank][0]

        sub_cap = ExecutionCapability(
            capability_id=f"cap_sub_{uuid.uuid4().hex[:8]}",
            task_id=f"sub_{parent_capability.task_id}",
            capability_type=parent_capability.capability_type,
            resource_boundary=resource_boundary or parent_capability.resource_boundary,
            risk_tier=effective_tier,
            issuer=f"agent_delegation_{parent_capability.task_id}",
            created_at=time.time(),
            expires_at=min(parent_capability.expires_at, time.time() + 1800.0),
        )

        logger.info(
            f"Derived sub-capability {sub_cap.capability_id}: RiskTier={effective_tier.value}, Boundary={sub_cap.resource_boundary}"
        )
        return sub_cap

    def verify_remote_dispatch(
        self,
        node_id: str,
        action: str,
        payload: Dict[str, Any],
        capability: Optional[ExecutionCapability] = None,
    ) -> Tuple[bool, Optional[str]]:
        """Verifies remote task payload against security capability before transmission over network."""
        risk_tier, reason = self.approval_policy.classify_action(action, payload)

        if risk_tier == RiskTier.T3_RESTRICTED:
            return False, f"Dispatch to {node_id} blocked: Action is T3_RESTRICTED ({reason})"

        if risk_tier == RiskTier.T2_CONSEQUENTIAL:
            if not capability or capability.risk_tier != RiskTier.T2_CONSEQUENTIAL or not capability.is_valid():
                return False, f"Dispatch to {node_id} blocked: Action requires valid T2 authorization token ({reason})"

        # Check payload string contents for prompt injection
        for k, v in payload.items():
            if isinstance(v, str):
                inspection = self.inspect_content(v, source=f"remote_dispatch_{node_id}")
                if not inspection.clean and inspection.threat_level == InjectionThreatLevel.CRITICAL:
                    return False, f"Dispatch to {node_id} blocked: Malicious payload injection detected in field '{k}'"

        return True, None
