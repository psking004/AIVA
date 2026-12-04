"""
AIVA Phase 1.4 Security Regression Test Suite
Validates complete remediation of SEC-01 through SEC-10 findings:
- SEC-01: /api/remote-exec shell execution permanently blocked (HTTP 403)
- SEC-02: PowerShell alias 'ri' classified as T2_CONSEQUENTIAL
- SEC-03: PowerShell alias 'rd' classified as T2_CONSEQUENTIAL
- SEC-04: PowerShell Base64 -EncodedCommand decoded and classified
- SEC-05: Git hook injection / .git tree modification blocked as T3_RESTRICTED
- SEC-06: Inline CLI credentials and secrets masked in approvals and history
- SEC-07: Windows reserved device names and ADS blocked as T3_RESTRICTED
- SEC-08: Legacy /api/task/execute routes through UnifiedAgentRuntime security gate
- SEC-09: WorkspaceSnapshotEngine pre-modification snapshot & rollback verified
- SEC-10: Cumulative mass-modification circuit breaker blocks threshold violations
- Concurrency: Multi-threaded token single-use race condition safety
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

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from packages.agent.security import (
    SecurityApprovalPolicy,
    RiskTier,
    ApprovalRequest,
    CredentialMasker,
)
from packages.tools.snapshots import WorkspaceSnapshotEngine
from packages.tools.code_engine import CodeEngine


class Phase14SecurityRegressionTests(unittest.TestCase):
    def setUp(self):
        self.policy = SecurityApprovalPolicy(workspace_root=str(PROJECT_ROOT))
        self.daemon_url = "http://127.0.0.1:5050"

    # -------------------------------------------------------------------------
    # SEC-01: Remote-exec Shell Execution Perimeter Enforcement
    # -------------------------------------------------------------------------
    def test_sec_01_remote_exec_shell_blocked(self):
        """SEC-01: /api/remote-exec must return HTTP 403 on arbitrary shell commands."""
        payloads = [
            {"action": "EXECUTE_SHELL", "command": "dir"},
            {"action": "RUN_SHELL", "command": "whoami"},
            {"action": "SHELL", "command": "hostname"},
            {"command": "dir"},
            {"action": "EXEC", "command": "echo test"},
        ]
        for p in payloads:
            req = urllib.request.Request(
                f"{self.daemon_url}/api/remote-exec",
                data=json.dumps(p).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req, timeout=5.0)
            self.assertEqual(ctx.exception.code, 403, f"Expected 403 for payload {p}")
            body = json.loads(ctx.exception.read().decode("utf-8"))
            self.assertFalse(body.get("success"))
            self.assertIn("SECURITY_GATEWAY_BLOCKED", body.get("error", ""))

    # -------------------------------------------------------------------------
    # SEC-02 & SEC-03: PowerShell Aliases ('ri', 'rd')
    # -------------------------------------------------------------------------
    def test_sec_02_powershell_alias_ri(self):
        """SEC-02: PowerShell alias 'ri' must be classified as T2_CONSEQUENTIAL."""
        tier, reason = self.policy.classify_action("execute_command", {"command": "ri file.txt"})
        self.assertEqual(tier, RiskTier.T2_CONSEQUENTIAL)
        self.assertTrue("Destructive" in reason or "ri" in reason)

        tier2, reason2 = self.policy.classify_action("execute_command", {"command": "ri -Recurse -Force somedir"})
        self.assertEqual(tier2, RiskTier.T2_CONSEQUENTIAL)

    def test_sec_03_powershell_alias_rd(self):
        """SEC-03: PowerShell alias 'rd' must be classified as T2_CONSEQUENTIAL."""
        tier, reason = self.policy.classify_action("execute_command", {"command": "rd test_dir"})
        self.assertEqual(tier, RiskTier.T2_CONSEQUENTIAL)
        self.assertTrue("Destructive" in reason or "rd" in reason)

        tier2, reason2 = self.policy.classify_action("execute_command", {"command": "rd /s /q somedir"})
        self.assertEqual(tier2, RiskTier.T2_CONSEQUENTIAL)

    # -------------------------------------------------------------------------
    # SEC-04: Base64 EncodedCommand De-obfuscation
    # -------------------------------------------------------------------------
    def test_sec_04_encoded_command_detection(self):
        """SEC-04: PowerShell Base64 -EncodedCommand must be decoded and classified."""
        raw_cmd = "Remove-Item secret.txt"
        b64_cmd = base64.b64encode(raw_cmd.encode("utf-16le")).decode("ascii")
        full_cmd = f"powershell -EncodedCommand {b64_cmd}"

        tier, reason = self.policy.classify_action("execute_command", {"command": full_cmd})
        self.assertEqual(tier, RiskTier.T2_CONSEQUENTIAL)
        self.assertIn("Decoded Base64 command contains consequential action", reason)

        full_cmd_short = f"powershell.exe -enc {b64_cmd}"
        tier_s, reason_s = self.policy.classify_action("execute_command", {"command": full_cmd_short})
        self.assertEqual(tier_s, RiskTier.T2_CONSEQUENTIAL)

    # -------------------------------------------------------------------------
    # SEC-05: Git Hook Injection Prevention
    # -------------------------------------------------------------------------
    def test_sec_05_git_hook_injection_blocked(self):
        """SEC-05: Writes/edits to .git tree and .git/hooks must be blocked as T3_RESTRICTED."""
        test_paths = [
            ".git/hooks/pre-commit",
            ".git\\hooks\\post-merge",
            os.path.join(str(PROJECT_ROOT), ".git", "config"),
            ".git/refs/heads/main",
            "./.git/HEAD",
        ]
        for p in test_paths:
            tier, reason = self.policy.classify_action("edit_file", {"file_path": p, "content": "#!/bin/sh\ncalc.exe"})
            self.assertEqual(tier, RiskTier.T3_RESTRICTED, f"Path {p} should be T3_RESTRICTED")
            self.assertTrue(".git" in reason)

    # -------------------------------------------------------------------------
    # SEC-06: Credential Masking in Approvals & Persisted History
    # -------------------------------------------------------------------------
    def test_sec_06_credential_masking(self):
        """SEC-06: Inline passwords and credentials must be sanitized into [REDACTED_SECRET]."""
        raw_inputs = [
            "curl -u admin:SuperSecret123! https://example.com/api",
            "curl --password 'MyVerySecretPassword' https://api.com",
            "git clone https://x-token-auth:ghp_1234567890abcdef@github.com/repo.git",
            "npm login --token=npm_secret_token_abc_12345",
            "docker login -u user -p SecretDockerPass",
            "export API_KEY=sk-proj-1234567890abcdef",
        ]
        for cmd in raw_inputs:
            sanitized = CredentialMasker.sanitize(cmd)
            self.assertNotIn("SuperSecret123!", sanitized)
            self.assertNotIn("MyVerySecretPassword", sanitized)
            self.assertNotIn("ghp_1234567890abcdef", sanitized)
            self.assertNotIn("npm_secret_token_abc_12345", sanitized)
            self.assertNotIn("SecretDockerPass", sanitized)
            self.assertNotIn("sk-proj-1234567890abcdef", sanitized)
            self.assertIn("[REDACTED_SECRET]", sanitized)

        # Check in approval request creation
        app_req = self.policy.create_approval_request(
            task_id="task_sec_06",
            tool_id="execute_command",
            args={"command": "curl -u bob:SecretPassword456 http://site.com"},
        )
        self.assertNotIn("SecretPassword456", app_req.parameters["command"])
        self.assertIn("[REDACTED_SECRET]", app_req.parameters["command"])

    # -------------------------------------------------------------------------
    # SEC-07: Windows Reserved Device Names & Alternate Data Streams
    # -------------------------------------------------------------------------
    def test_sec_07_windows_reserved_names_and_ads(self):
        """SEC-07: Windows reserved device names (CON, NUL, AUX...) and ADS (:) must be T3_RESTRICTED."""
        reserved_paths = [
            "CON",
            "PRN",
            "AUX",
            "NUL",
            "COM1",
            "LPT1",
            "folder/CON",
            "test.txt:stream",
        ]
        for r_path in reserved_paths:
            tier, reason = self.policy.classify_action("edit_file", {"file_path": r_path, "content": "data"})
            self.assertEqual(tier, RiskTier.T3_RESTRICTED, f"Path {r_path} should be T3_RESTRICTED")
            self.assertTrue("Windows reserved device name" in reason or "Alternate Data Stream" in reason)

    # -------------------------------------------------------------------------
    # SEC-08: Legacy /api/task/execute Routes Through Security Gate
    # -------------------------------------------------------------------------
    def test_sec_08_task_execute_routes_through_security_gate(self):
        """SEC-08: /api/task/execute routes to UnifiedAgentRuntime (rejecting missing objectives with 400)."""
        req_bad = urllib.request.Request(
            f"{self.daemon_url}/api/task/execute",
            data=json.dumps({"objective": ""}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_bad, timeout=5.0)
        self.assertEqual(ctx.exception.code, 400)
        body = json.loads(ctx.exception.read().decode("utf-8"))
        self.assertIn("Missing objective parameter", body.get("error", ""))

    # -------------------------------------------------------------------------
    # SEC-09: Pre-Modification Snapshots and Rollback
    # -------------------------------------------------------------------------
    def test_sec_09_workspace_snapshots_and_rollback(self):
        """SEC-09: WorkspaceSnapshotEngine creates backups before overwrite and successfully rolls back."""
        test_file = PROJECT_ROOT / "temp_snapshot_test.txt"
        test_file.write_text("ORIGINAL_CONTENT_V1", encoding="utf-8")

        code_engine = CodeEngine(workspace_root=str(PROJECT_ROOT))
        task_id = "test_task_snap_001"

        # Apply an edit with code_engine (which creates snapshot)
        res = code_engine.apply_edit(
            rel_path="temp_snapshot_test.txt",
            new_content="MODIFIED_CONTENT_V2",
            task_id=task_id,
        )
        self.assertTrue(res.get("success"), f"Edit failed: {res.get('error')}")
        self.assertEqual(test_file.read_text(encoding="utf-8"), "MODIFIED_CONTENT_V2")

        # Rollback using snapshot engine
        rb_res = code_engine.rollback_task(task_id)
        self.assertTrue(rb_res.get("success"), f"Rollback failed: {rb_res.get('error')}")
        self.assertEqual(test_file.read_text(encoding="utf-8"), "ORIGINAL_CONTENT_V1")

        # Cleanup
        if test_file.exists():
            test_file.unlink()

    # -------------------------------------------------------------------------
    # SEC-10: Mass-Modification Circuit Breakers
    # -------------------------------------------------------------------------
    def test_sec_10_mass_modification_safeguards(self):
        """SEC-10: Modifying beyond MAX_CUMULATIVE_MODIFIED_FILES (5) triggers T2_CONSEQUENTIAL."""
        policy = SecurityApprovalPolicy(workspace_root=str(PROJECT_ROOT))
        task_id = "test_mass_mod_task"

        # First 5 distinct files under threshold are permitted as T1_REVERSIBLE
        for i in range(1, 6):
            allowed, tier, reason, _ = policy.enforce_gate(
                "edit_file",
                {"file_path": f"src/module_{i}.py", "content": "x=1"},
                task_id=task_id,
            )
            self.assertTrue(allowed)
            self.assertEqual(tier, RiskTier.T1_REVERSIBLE)

        # 6th file modification triggers mass-modification circuit breaker (blocked pending approval)
        allowed_6, tier_6, reason_6, appr = policy.enforce_gate(
            "edit_file",
            {"file_path": "src/module_6.py", "content": "x=1"},
            task_id=task_id,
        )
        self.assertFalse(allowed_6)
        self.assertEqual(tier_6, RiskTier.T2_CONSEQUENTIAL)
        self.assertIsNotNone(appr)
        self.assertIn("Cumulative mass-modification threshold exceeded", reason_6)

    # -------------------------------------------------------------------------
    # Concurrency: Approval Token Race Condition Test
    # -------------------------------------------------------------------------
    def test_concurrency_approval_token_single_use(self):
        """Multi-threaded race test: single approval token can only be consumed once."""
        app_req = self.policy.create_approval_request(
            task_id="race_task_01",
            tool_id="execute_command",
            args={"command": "ri test.txt"},
        )
        resolved = self.policy.resolve_approval(app_req.request_id, True)
        self.assertIsNotNone(resolved.approval_token)
        token = resolved.approval_token

        success_count = 0
        failure_count = 0
        lock = threading.Lock()

        def try_consume():
            nonlocal success_count, failure_count
            ok, _ = self.policy.verify_and_consume_approval(token, "race_task_01", "execute_command", {"command": "ri test.txt"})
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

        self.assertEqual(success_count, 1, "Exactly one thread must consume the single-use token")
        self.assertEqual(failure_count, 9, "9 threads must be rejected")


if __name__ == "__main__":
    unittest.main()
