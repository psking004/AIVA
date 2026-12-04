"""Tests for AIVA Phase 3 - IDE, Coding Agent, Terminal & Desktop Automation."""

import unittest
from pathlib import Path
from packages.swarm.ide import (
    AntigravityAdapter,
    CodingAgentAdapter,
    IDEAdapterManager,
    IDEType,
    VSCodeAdapter,
)
from packages.swarm.terminal import (
    TerminalExecutionResult,
    TerminalSessionManager,
    TerminalShellType,
)
from packages.swarm.desktop import (
    VerifiedHeadlessExecutor,
    VisibleDesktopAutomator,
)


class TestPhase3IDEAgentOrchestration(unittest.TestCase):
    """Validates IDE discovery, coding agent execution, terminal session tracking, and desktop/headless automation."""

    def setUp(self):
        self.ide_manager = IDEAdapterManager()
        self.terminal_manager = TerminalSessionManager()
        self.headless_executor = VerifiedHeadlessExecutor()
        self.desktop_automator = VisibleDesktopAutomator()

    def test_challenge_j_ide_discovery_and_automation(self):
        """Challenge J: Discovers actual IDEs, verifies application identity, process, and workspace."""
        statuses = self.ide_manager.discover_all()
        
        self.assertIn("antigravity", statuses)
        self.assertIn("vscode", statuses)
        self.assertIn("android_studio", statuses)

        # Check VS Code
        vscode_stat = statuses["vscode"]
        self.assertTrue(vscode_stat["installed"])
        self.assertIsNotNone(vscode_stat["executable_path"])

        # Check Antigravity
        antigravity_stat = statuses["antigravity"]
        self.assertTrue(antigravity_stat["installed"])
        self.assertTrue(antigravity_stat["running"])
        self.assertIsNotNone(antigravity_stat["pid"])

        # Verify workspace
        adapter = self.ide_manager.get_adapter(IDEType.ANTIGRAVITY)
        self.assertTrue(adapter.verify_workspace(r"C:\Users\bhara\AIVA"))

    def test_challenge_k_coding_agent_execution(self):
        """Challenge K: Dispatches a real coding subtask through the coding agent adapter."""
        res = self.ide_manager.orchestrate_task(
            ide_type=IDEType.CODING_AGENT,
            task_id="chal_k_task_01",
            prompt="Refactor telemetry logging and verify unit tests",
            workspace_path=r"C:\Users\bhara\AIVA",
        )
        self.assertTrue(res["success"])
        self.assertEqual(res["task_id"], "chal_k_task_01")
        self.assertEqual(res["result"]["status"], "completed")

    def test_challenge_l_terminal_execution_with_pid_and_exit_code(self):
        """Challenge L: Executes an authorized command inside a tracked terminal session.
        
        Captures session identity, process identity, stdout, and exit code.
        """
        session = self.terminal_manager.create_session(
            task_id="chal_l_task",
            shell_type=TerminalShellType.POWERSHELL,
        )
        self.assertIsNotNone(session.session_id)
        self.assertTrue(session.session_id.startswith("term_"))

        # Run safe read-only command
        res = self.terminal_manager.execute_command(
            session_id=session.session_id,
            command="Write-Output 'AIVA_TERMINAL_VERIFIED'",
            timeout_sec=5.0,
        )
        self.assertEqual(res.exit_code, 0)
        self.assertIn("AIVA_TERMINAL_VERIFIED", res.stdout)
        self.assertFalse(res.timed_out)
        self.assertIn(res.risk_tier, ["T0_READ_ONLY", "T1_REVERSIBLE"])

    def test_challenge_m_visible_desktop_automation_guard(self):
        """Challenge M: Validates that desktop automator checks window context before action."""
        # Test guarded click with a non-matching bogus window
        evidence = self.desktop_automator.execute_guarded_click(
            x=100,
            y=100,
            expected_window_substring="NonExistentWindow_99999",
            take_screenshot=False,
        )
        self.assertFalse(evidence.success)
        self.assertIn("does not match", evidence.error)

    def test_challenge_n_verified_headless_execution(self):
        """Challenge N: Executes a verified headless task capturing PID, exit code, and artifact presence."""
        test_file = Path(r"C:\Users\bhara\AIVA\backend\data\tasks\test_headless_artifact.txt")
        if test_file.exists():
            test_file.unlink()

        receipt = self.headless_executor.run_headless_process(
            task_id="chal_n_headless",
            command="Set-Content -Path 'backend/data/tasks/test_headless_artifact.txt' -Value 'HEADLESS_OK'",
            expected_output_files=["backend/data/tasks/test_headless_artifact.txt"],
            timeout_sec=10.0,
        )

        self.assertEqual(receipt.exit_code, 0)
        self.assertTrue(receipt.verified)
        self.assertIn("backend/data/tasks/test_headless_artifact.txt", receipt.produced_artifacts)

        # Cleanup
        if test_file.exists():
            test_file.unlink()


if __name__ == "__main__":
    unittest.main()
