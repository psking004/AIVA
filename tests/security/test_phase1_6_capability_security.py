"""
AIVA Phase 1.6 - Unified Capability-Based Execution Security Architecture Regression Suite
Tests the complete reconstructed execution security architecture:
- Capability authorization lifecycle (ExecutionCapability)
- Gateway perimeter enforcement across /api/plan/execute and /api/remote-exec
- Internal execute_sse_plan_steps shell blockage
- PowerShell argument de-obfuscation (/enc, -encoded, -en, -e, /e) and backticks
- Structured credential scrubbing (Basic auth, Bearer, private key identifiers)
- Windows console streams (CONIN$, CONOUT$) and reserved device names
- Durable snapshot manifest persistence and cross-engine rollback
- Durable task security context and cumulative mass-modification limits across re-instantiation
- Soundness of verification gates against false-positive completion
- Multi-threaded token single-use race safety
"""

import os
import sys
import json
import base64
import unittest
import threading
import urllib.request
import urllib.error
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from packages.agent.security import (
    SecurityApprovalPolicy,
    RiskTier,
    ExecutionCapability,
    CredentialMasker,
)
from packages.tools.snapshots import WorkspaceSnapshotEngine
from packages.tools.code_engine import CodeEngine
from packages.agent.verification import VerificationEngine, STATUS_COMPLETED_VERIFIED, STATUS_FAILED


class Phase16CapabilitySecurityRegressionTests(unittest.TestCase):
    def setUp(self):
        self.policy = SecurityApprovalPolicy(workspace_root=str(PROJECT_ROOT))
        self.daemon_url = "http://127.0.0.1:5050"

    # -------------------------------------------------------------------------
    # 1. Capability Authorization Lifecycle
    # -------------------------------------------------------------------------
    def test_capability_lifecycle(self):
        """Validates capability scoping, expiration, revocation, and invocation limits."""
        cap = ExecutionCapability(
            capability_id="cap_test_01",
            task_id="task_cap_01",
            capability_type="workspace_edit",
            resource_boundary="src/",
            risk_tier=RiskTier.T1_REVERSIBLE,
            issuer="SYSTEM_BOOTSTRAP",
            created_at=100.0,
            expires_at=200.0,
            max_invocations=2,
        )
        # Valid before expiration and within quota
        import time
        # Test with mocked time or within valid range
        cap.expires_at = time.time() + 300.0
        self.assertTrue(cap.is_valid("workspace_edit", "src/module.py"))
        self.assertFalse(cap.is_valid("workspace_read", "src/module.py"))
        self.assertFalse(cap.is_valid("workspace_edit", "outside/module.py"))

        # Test quota consumption
        cap.consume()
        self.assertTrue(cap.is_valid("workspace_edit", "src/module.py"))
        cap.consume()
        self.assertFalse(cap.is_valid("workspace_edit", "src/module.py"), "Quota exceeded must invalidate capability")

        # Test revocation
        cap.revoked = True
        self.assertFalse(cap.is_valid("workspace_edit", "src/module.py"))

    # -------------------------------------------------------------------------
    # 2. Gateway Perimeter: /api/plan/execute
    # -------------------------------------------------------------------------
    def test_plan_execute_shell_blocked(self):
        """Unauthenticated shell execution via /api/plan/execute must return HTTP 403."""
        payload = {
            "plan": {
                "steps": [{"node": "PC-B", "action": "EXECUTE_SHELL", "command": "dir"}]
            }
        }
        req = urllib.request.Request(
            f"{self.daemon_url}/api/plan/execute",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5.0)
        self.assertEqual(ctx.exception.code, 403)
        body = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertIn("SECURITY_GATEWAY_BLOCKED", body.get("error", ""))

    # -------------------------------------------------------------------------
    # 3. Gateway Perimeter: /api/remote-exec (EXECUTE_PLAN)
    # -------------------------------------------------------------------------
    def test_remote_exec_plan_shell_blocked(self):
        """Shell execution via /api/remote-exec (EXECUTE_PLAN) must return HTTP 403."""
        payload = {
            "action": "EXECUTE_PLAN",
            "steps": [{"node": "PC-B", "action": "EXEC", "command": "dir"}]
        }
        req = urllib.request.Request(
            f"{self.daemon_url}/api/remote-exec",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=5.0)
        self.assertEqual(ctx.exception.code, 403)
        body = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertIn("SECURITY_GATEWAY_BLOCKED", body.get("error", ""))

    # -------------------------------------------------------------------------
    # 4. PowerShell De-obfuscation: All Flag Variants
    # -------------------------------------------------------------------------
    def test_powershell_flag_variants(self):
        """All parameter variants (/enc, -encoded, -en, /encoded, /e) must be classified as T2."""
        raw_cmd = "Remove-Item target.txt"
        b64_cmd = base64.b64encode(raw_cmd.encode("utf-16le")).decode("ascii")

        flags = ["/enc", "-enc", "-encoded", "-en", "-e", "/encoded", "/e", "-EncodedCommand"]
        for flg in flags:
            cmd = f"powershell {flg} {b64_cmd}"
            tier, reason = self.policy.classify_action("execute_command", {"command": cmd})
            self.assertEqual(tier, RiskTier.T2_CONSEQUENTIAL, f"Flag '{flg}' failed classification: got {tier}")
            self.assertIn("Decoded Base64 command contains consequential action", reason)

    # -------------------------------------------------------------------------
    # 5. PowerShell Backtick Obfuscation
    # -------------------------------------------------------------------------
    def test_powershell_backtick_obfuscation(self):
        """PowerShell backtick escaping (e.g. r`e`m`o`v`e-item) must be normalized and classified as T2."""
        cmd = "r`e`m`o`v`e-item secret.txt"
        tier, reason = self.policy.classify_action("execute_command", {"command": cmd})
        self.assertEqual(tier, RiskTier.T2_CONSEQUENTIAL)
        self.assertIn("Destructive or consequential shell command", reason)

    # -------------------------------------------------------------------------
    # 6. Credential Sanitization: Basic Auth, Bearer, Key Identifiers
    # -------------------------------------------------------------------------
    def test_credential_sanitization(self):
        """Validates structured scrubbing of Basic auth, Bearer tokens, and key identifiers."""
        cases = [
            ("Authorization: Basic dXNlcjpwYXNzd29yZDEyMw==", "[REDACTED_SECRET]"),
            ("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.secret", "[REDACTED_TOKEN]"),
            ("export PRIVATE_KEY_ID=abcdef123456", "[REDACTED_SECRET]"),
            ("AWS_ACCESS_KEY_ID=AKIA1234567890", "[REDACTED_SECRET]"),
            ("https://user:pass123@host.com/api", "[REDACTED_SECRET]"),
        ]
        for raw, expected in cases:
            san = CredentialMasker.sanitize(raw)
            self.assertIn(expected, san, f"Failed scrubbing: {raw} -> {san}")

    # -------------------------------------------------------------------------
    # 7. Windows Console Devices & Reserved Names
    # -------------------------------------------------------------------------
    def test_windows_console_devices_and_reserved_names(self):
        """CONIN$, CONOUT$, CON, NUL, AUX, PRN must be classified as T3_RESTRICTED."""
        devices = ["CONIN$", "CONOUT$", "CON", "NUL", "AUX", "PRN", "COM1", "LPT1"]
        for dev in devices:
            tier, reason = self.policy.classify_action("edit_file", {"file_path": dev, "content": "data"})
            self.assertEqual(tier, RiskTier.T3_RESTRICTED, f"Device '{dev}' must be T3_RESTRICTED, got {tier}")

    # -------------------------------------------------------------------------
    # 8. Durable Snapshot Manifest & Cross-Engine Rollback
    # -------------------------------------------------------------------------
    def test_durable_snapshot_manifest_rollback(self):
        """Snapshots must persist to disk manifest and successfully roll back across separate engine instances."""
        test_file = PROJECT_ROOT / "temp_phase1_6_snap.txt"
        test_file.write_text("PRE_EDIT_VERSION_A", encoding="utf-8")
        task_id = "task_phase1_6_snap_test"

        # Engine 1 creates snapshot and modifies file
        engine_1 = WorkspaceSnapshotEngine(workspace_root=str(PROJECT_ROOT))
        rec = engine_1.create_snapshot(task_id, "temp_phase1_6_snap.txt")
        self.assertIsNotNone(rec)
        test_file.write_text("MODIFIED_VERSION_B", encoding="utf-8")

        # Engine 2 (simulating restart / separate worker) performs rollback
        engine_2 = WorkspaceSnapshotEngine(workspace_root=str(PROJECT_ROOT))
        res = engine_2.rollback_task_modifications(task_id)
        self.assertTrue(res.get("success"))
        self.assertEqual(res.get("restored_count"), 1)
        self.assertEqual(test_file.read_text(encoding="utf-8"), "PRE_EDIT_VERSION_A")

        if test_file.exists():
            test_file.unlink()

    # -------------------------------------------------------------------------
    # 9. Durable Cumulative Modification Accounting Across Resumes
    # -------------------------------------------------------------------------
    def test_durable_cumulative_limits_across_policy_instances(self):
        """Task modification counters must persist across policy re-creation, enforcing circuit breaker on 6th file."""
        task_id = "task_phase1_6_durable_stats"

        # Policy Instance 1: Modifies 4 files
        policy_1 = SecurityApprovalPolicy(workspace_root=str(PROJECT_ROOT))
        for i in range(1, 5):
            allowed, tier, _, _ = policy_1.enforce_gate("edit_file", {"file_path": f"src/m_{i}.py", "content": "x=1"}, task_id=task_id)
            self.assertTrue(allowed)
            self.assertEqual(tier, RiskTier.T1_REVERSIBLE)

        # Policy Instance 2 (simulating task resume / new request): Modifies 5th and 6th file
        policy_2 = SecurityApprovalPolicy(workspace_root=str(PROJECT_ROOT))
        allowed_5, tier_5, _, _ = policy_2.enforce_gate("edit_file", {"file_path": "src/m_5.py", "content": "x=1"}, task_id=task_id)
        self.assertTrue(allowed_5)

        # 6th file must trip mass-modification circuit breaker
        allowed_6, tier_6, reason_6, appr = policy_2.enforce_gate("edit_file", {"file_path": "src/m_6.py", "content": "x=1"}, task_id=task_id)
        self.assertFalse(allowed_6)
        self.assertEqual(tier_6, RiskTier.T2_CONSEQUENTIAL)
        self.assertIsNotNone(appr)
        self.assertIn("Cumulative mass-modification threshold exceeded", reason_6)

    # -------------------------------------------------------------------------
    # 10. Soundness of Verification Gates (False-Positive Elimination)
    # -------------------------------------------------------------------------
    def test_verification_gate_soundness(self):
        """Constructive objectives must NOT be verified if only read-only inspection operations ran."""
        verif = VerificationEngine(workspace_root=str(PROJECT_ROOT))
        complex_obj = "Build and compile distributed raft engine"
        tool_history = [{"tool": "read_file", "args": {"file_path": "README.md"}, "success": True, "output": "ok"}]

        res = verif.verify_task_outcome(complex_obj, tool_history, [], [])
        self.assertNotEqual(res.status, STATUS_COMPLETED_VERIFIED)
        self.assertEqual(res.status, STATUS_FAILED)
        self.assertIn("Objective required constructive action", res.reason)

    # -------------------------------------------------------------------------
    # 11. Approval Token Concurrency Race Safety
    # -------------------------------------------------------------------------
    def test_approval_token_concurrency_race(self):
        """Approval tokens must be consumed exactly once under concurrent multi-threaded contention."""
        app_req = self.policy.create_approval_request("task_concurrency_16", "execute_command", {"command": "ri temp.txt"})
        resolved = self.policy.resolve_approval(app_req.request_id, True)
        token = resolved.approval_token
        self.assertIsNotNone(token)

        success_count = 0
        failure_count = 0
        lock = threading.Lock()

        def try_consume():
            nonlocal success_count, failure_count
            ok, _ = self.policy.verify_and_consume_approval(token, "task_concurrency_16", "execute_command", {"command": "ri temp.txt"})
            with lock:
                if ok:
                    success_count += 1
                else:
                    failure_count += 1

        threads = [threading.Thread(target=try_consume) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(success_count, 1)
        self.assertEqual(failure_count, 9)


if __name__ == "__main__":
    unittest.main()
