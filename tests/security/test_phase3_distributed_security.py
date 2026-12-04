"""Tests for AIVA Phase 3 - Distributed Node Network Security."""

import unittest
from packages.agent.security import (
    CredentialMasker,
    ExecutionCapability,
    RiskTier,
    SecurityApprovalPolicy,
)
from packages.swarm.nodes import (
    DistributedNodeManager,
    NodePowerState,
)
from packages.swarm.security import (
    InjectionThreatLevel,
    SwarmSecurityGate,
)


class TestPhase3DistributedSecurity(unittest.TestCase):
    """Validates node authentication, credential sanitization across network boundaries, and remote payload containment."""

    def setUp(self):
        self.node_manager = DistributedNodeManager()
        self.security_gate = SwarmSecurityGate()

    def test_unauthenticated_node_spoofing_rejected(self):
        """Verifies that an attacker cannot spoof an existing node identity with a counterfeit token."""
        # PC-A is registered with a known internal token
        # Malicious client tries to re-register PC-A with counterfeit token
        with self.assertRaises(PermissionError):
            self.node_manager.register_node(
                node_id="node_pca",
                name="PC-A",
                auth_token="counterfeit_attacker_token_999",
                ip_address="192.168.1.99",
            )

    def test_forged_heartbeat_rejected(self):
        """Verifies that heartbeats with invalid authentication tokens are discarded."""
        authenticated = self.node_manager.record_heartbeat(
            node_id="node_pcb",
            auth_token="invalid_forged_token",
            resource_metrics={"cpu": 99.0},
        )
        self.assertFalse(authenticated)

    def test_credential_leakage_prevented_in_remote_payloads(self):
        """Verifies that cross-node messages and logs are sanitized of secrets."""
        raw_payload = {
            "task_id": "remote_task_01",
            "api_key": "AIzaSyD-1234567890abcdefghijklmnopqr",
            "db_password": "super_secret_admin_pass_99!",
            "command": "python -c 'print(1)'",
        }
        sanitized = CredentialMasker.sanitize_dict(raw_payload)
        self.assertNotIn("AIzaSyD-1234567890abcdefghijklmnopqr", str(sanitized))
        self.assertNotIn("super_secret_admin_pass_99!", str(sanitized))
        self.assertEqual(sanitized["api_key"], "[REDACTED_SECRET]")

    def test_remote_dispatch_blocked_for_dangerous_commands(self):
        """Verifies that dangerous system commands are blocked at the perimeter before dispatch."""
        cap = ExecutionCapability(
            capability_id="cap_remote_t1",
            task_id="task_remote_01",
            capability_type="remote_task",
            resource_boundary=r"C:\Users\bhara\AIVA",
            risk_tier=RiskTier.T1_REVERSIBLE,
            issuer="orchestrator",
            created_at=100.0,
            expires_at=2000.0,
        )

        # Attempt to dispatch restricted system formatting command
        allowed, reason = self.security_gate.verify_remote_dispatch(
            node_id="node_pcb",
            action="shell_execution",
            payload={"command": "format C: /fs:NTFS"},
            capability=cap,
        )
        self.assertFalse(allowed)
        self.assertIn("blocked", reason.lower())


if __name__ == "__main__":
    unittest.main()
