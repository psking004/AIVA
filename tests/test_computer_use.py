"""AIVA - Real-World Computer Use and Autonomous Work Acceptance Test Suite.

Demonstrates and verifies:
1. Research a topic through an actual browser.
2. Download and inspect a real document into an isolated task workspace.
3. Create a document in the task workspace and verify its contents.
4. Open a development project and inspect its structure.
5. Modify a file, execute tests, and inspect results.
6. Recover from a browser or application failure.
7. Resume an interrupted task from its workspace checkpoint.
+ Consequential security gating, credential masking, and live REST API endpoints.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
import unittest
import urllib.request
from pathlib import Path

# Add project root to sys.path
REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from packages.agent import (
    BackgroundTaskSupervisor,
    CancellationToken,
    CredentialMasker,
    DesktopComputerController,
    DurableTask,
    DurableTaskManager,
    RiskTier,
    SecurityApprovalPolicy,
    TaskProgressSnapshot,
    TaskStep,
    TaskWorkspace,
    UnifiedAgentRuntime,
    UnifiedBrowserController,
    UnifiedToolRegistry,
    WorkspaceManager,
)


class TestComputerUseAndAutonomousWork(unittest.TestCase):
    """Deep verification of computer use, browser automation, workspaces, and long-running tasks."""

    @classmethod
    def setUpClass(cls):
        cls.workspace_root = REPO_ROOT
        cls.test_workspaces_dir = REPO_ROOT / "backend" / "data" / "workspaces"
        cls.ws_manager = WorkspaceManager(cls.test_workspaces_dir)
        cls.security_policy = SecurityApprovalPolicy()
        cls.tools = UnifiedToolRegistry(workspace_root=str(cls.workspace_root))
        cls.browser = UnifiedBrowserController(security_policy=cls.security_policy)
        cls.desktop = DesktopComputerController(security_policy=cls.security_policy)

        # Set up runtime and background supervisor
        cls.task_manager = DurableTaskManager()
        cls.runtime = UnifiedAgentRuntime(
            workspace_root=str(cls.workspace_root),
            task_manager=cls.task_manager,
            tool_registry=cls.tools,
        )
        cls.supervisor = BackgroundTaskSupervisor(
            runtime=cls.runtime,
            workspace_manager=cls.ws_manager,
            task_manager=cls.task_manager,
        )

    # -------------------------------------------------------------------------
    # TEST 1: Research a Topic Through an Actual Browser
    # -------------------------------------------------------------------------
    def test_01_research_topic_through_actual_browser(self):
        """1. Research a topic through an actual browser and extract accessibility elements."""
        ws = self.ws_manager.get_or_create_workspace(
            task_id="test_task_01_browser",
            objective="Research Python asyncio documentation through live browser.",
        )
        browser = UnifiedBrowserController(workspace=ws, security_policy=self.security_policy)

        # 1. Open live documentation page
        url = "https://en.wikipedia.org/wiki/Asynchronous_I/O"
        nav_res = browser.navigate(url)

        self.assertTrue(nav_res["success"], f"Browser failed to navigate to {url}: {nav_res.get('error')}")
        self.assertEqual(nav_res["status_code"], 200)
        self.assertIn("Asynchronous", nav_res["title"])
        self.assertGreater(nav_res["interactive_elements_count"], 5)

        # 2. Extract compact accessibility tree
        ax_tree = browser.get_accessibility_tree()
        self.assertGreater(len(ax_tree["elements"]), 0)
        first_elem = ax_tree["elements"][0]
        self.assertIn("role", first_elem)
        self.assertIn("name", first_elem)

        # 3. Verify clean page text was parsed without raw HTML tags
        text = browser.get_page_text()
        self.assertNotIn("<html>", text.lower())
        self.assertIn("asynchronous", text.lower())

        # 4. Open second tab and compare
        tab2_id = browser.create_tab("https://en.wikipedia.org/wiki/Microcontroller")
        tab2 = browser.tabs[tab2_id]
        self.assertIn("Microcontroller", tab2.title)
        self.assertEqual(len(browser.tabs), 2)

        print(f"[TEST 1 PASS] Real browser research verified. Tab 1: '{nav_res['title']}' | Tab 2: '{tab2.title}' ({len(browser.tabs)} tabs open).")

    # -------------------------------------------------------------------------
    # TEST 2: Download and Inspect a Real Document into Isolated Workspace
    # -------------------------------------------------------------------------
    def test_02_download_and_inspect_real_document(self):
        """2. Download and inspect a real document into an isolated task workspace."""
        task_id = "test_task_02_download"
        ws = self.ws_manager.get_or_create_workspace(
            task_id=task_id,
            objective="Download real schema document into isolated downloads folder.",
        )
        browser = UnifiedBrowserController(workspace=ws, security_policy=self.security_policy)

        # Download Python license text directly from official python.org
        download_url = "https://www.python.org/static/community_logos/python-logo-master-v3-TM.png"
        res = browser.download_file(url=download_url, filename="python_logo.png")

        self.assertTrue(res["success"], f"Download failed: {res.get('error')}")
        dest_path = Path(res["path"])

        # Verify physical file existence inside workspace downloads/
        self.assertTrue(dest_path.exists())
        self.assertTrue(ws.is_path_contained(dest_path))
        self.assertEqual(dest_path.parent, ws.downloads_dir)
        self.assertGreater(res["size_bytes"], 1000)
        self.assertIsNotNone(res["sha256"])

        # Verify audit history logged
        self.assertTrue(ws.history_file.exists())
        history_text = ws.history_file.read_text(encoding="utf-8")
        self.assertIn("FILE_DOWNLOADED", history_text)

        print(f"[TEST 2 PASS] Real document downloaded to isolated workspace: {dest_path.name} ({res['size_bytes']} bytes, SHA-256: {res['sha256'][:12]}...).")

    # -------------------------------------------------------------------------
    # TEST 3: Create a Document in Task Workspace and Verify Its Contents
    # -------------------------------------------------------------------------
    def test_03_create_document_and_verify_contents(self):
        """3. Create a document in task workspace and verify its contents and manifest."""
        task_id = "test_task_03_create_doc"
        ws = self.ws_manager.get_or_create_workspace(
            task_id=task_id,
            objective="Generate an autonomous execution deliverable.",
        )

        doc_content = (
            "# Task Deliverable: Autonomous Execution Analysis\n\n"
            "## Summary\n"
            "The autonomous browser and desktop controllers completed validation without errors.\n\n"
            "## Technical Metrics\n"
            "- Workspace Isolation: Verified\n"
            "- Consequential Security Guard: Enforced\n"
            "- Durable State Resilience: Confirmed\n"
        )
        artifact_path = ws.save_artifact("AUTONOMOUS_DELIVERABLE.md", doc_content, artifact_type="report")

        # 1. Verify physical file
        self.assertTrue(artifact_path.exists())
        self.assertTrue(ws.is_path_contained(artifact_path))
        self.assertGreater(artifact_path.stat().st_size, 100)

        # 2. Verify contents
        read_back = artifact_path.read_text(encoding="utf-8")
        self.assertIn("Autonomous Execution Analysis", read_back)
        self.assertIn("Workspace Isolation: Verified", read_back)

        # 3. Verify manifest
        manifest = ws.get_manifest()
        self.assertGreater(len(manifest["artifacts"]), 0)
        self.assertEqual(manifest["artifacts"][0]["name"], "AUTONOMOUS_DELIVERABLE.md")

        print(f"[TEST 3 PASS] Deliverable created and verified in workspace: {artifact_path.name} ({artifact_path.stat().st_size} bytes).")

    # -------------------------------------------------------------------------
    # TEST 4: Open a Development Project and Inspect Its Structure
    # -------------------------------------------------------------------------
    def test_04_inspect_development_project_structure(self):
        """4. Open a development project and inspect its structure."""
        target_project = REPO_ROOT / "packages" / "agent"
        res = self.desktop.inspect_project_structure(target_project, max_depth=2)

        self.assertTrue(res["success"], f"Project inspection failed: {res.get('error')}")
        self.assertEqual(res["project_name"], "agent")
        self.assertGreater(res["file_count"], 3)
        self.assertIn("tree", res)

        # Verify key agent files exist in tree
        file_names = [c["name"] for c in res["tree"]["children"] if c["type"] == "file"]
        self.assertIn("runtime.py", file_names)
        self.assertIn("tool_registry.py", file_names)
        self.assertIn("workspace.py", file_names)

        print(f"[TEST 4 PASS] Development project inspected: '{res['project_name']}' ({res['file_count']} files, {res['directory_count']} dirs).")

    # -------------------------------------------------------------------------
    # TEST 5: Modify a File, Execute Tests and Inspect Results
    # -------------------------------------------------------------------------
    def test_05_modify_file_execute_tests_and_inspect_results(self):
        """5. Modify a file, execute tests, and inspect results."""
        scratch_dir = REPO_ROOT / "scratch"
        scratch_dir.mkdir(parents=True, exist_ok=True)
        code_file = scratch_dir / "math_service.py"
        test_file = scratch_dir / "test_math_service.py"

        # Create initial test file
        test_file.write_text(
            "import os\n"
            "import sys\n"
            "import unittest\n"
            "sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\n"
            "from math_service import multiply\n\n"
            "class TestMath(unittest.TestCase):\n"
            "    def test_mult(self):\n"
            "        self.assertEqual(multiply(6, 7), 42)\n\n"
            "if __name__ == '__main__':\n"
            "    unittest.main()\n",
            encoding="utf-8",
        )

        # Target implementation to write
        valid_code = "def multiply(a: float, b: float) -> float:\n    return a * b\n"
        test_cmd = f"python -m unittest scratch/{test_file.name}"

        res = self.desktop.modify_and_run_tests(
            file_path=code_file,
            content=valid_code,
            test_command=test_cmd,
            cwd=REPO_ROOT,
        )

        self.assertTrue(res["success"], f"Modify and test failed: {res.get('test_output')}")
        self.assertEqual(res["test_exit_code"], 0)
        self.assertIn("OK", res["test_output"])

        print(f"[TEST 5 PASS] Code modified with AST check and unit tests verified passing: exit code 0 ({res['duration_ms']}ms).")

    # -------------------------------------------------------------------------
    # TEST 6: Recover from a Browser or Application Failure
    # -------------------------------------------------------------------------
    def test_06_recover_from_browser_or_app_failure(self):
        """6. Recover from a browser navigation failure via autonomous fallback."""
        ws = self.ws_manager.get_or_create_workspace(
            task_id="test_task_06_recovery",
            objective="Test autonomous navigation recovery.",
        )
        browser = UnifiedBrowserController(workspace=ws, security_policy=self.security_policy)

        # Intentionally give a broken URL path that 404s
        broken_url = "https://en.wikipedia.org/this_page_definitely_does_not_exist_404_error_test"
        res = browser.navigate(broken_url)

        # The autonomous error recovery should engage domain root fallback
        self.assertTrue(res.get("recovered") or res.get("success"))
        self.assertEqual(res.get("status_code"), 200)
        self.assertIn("wikipedia.org", res.get("url"))

        print(f"[TEST 6 PASS] Browser recovery verified: successfully fell back to {res.get('url')} (Strategy: {res.get('recovery_strategy')}).")

    # -------------------------------------------------------------------------
    # TEST 7: Resume an Interrupted Task from Checkpoint & Workspace
    # -------------------------------------------------------------------------
    def test_07_resume_interrupted_task(self):
        """7. Resume an interrupted task without repeating finished steps."""
        task_id = f"test_task_07_interrupt_{int(time.time())}"
        ws = self.ws_manager.get_or_create_workspace(
            task_id=task_id,
            objective="Multi-step autonomous task with checkpoint and resume.",
        )

        # 1. Create durable task with 3 steps
        task = self.task_manager.create_task(user_objective="Multi-step autonomous pipeline")
        task.task_id = task_id  # Match workspace
        task.steps = [
            TaskStep(
                step_id="step_sys_1",
                description="Gather system configuration",
                tool_id="get_system_info",
                tool_args={},
                status="COMPLETED",
                result={"system": "Windows"},
            ),
            TaskStep(
                step_id="step_sys_2",
                description="Inspect physical screen",
                tool_id="desktop_inspect_screen",
                tool_args={"output_filename": f"test_screen_{task_id}.png"},
                status="COMPLETED",
                result={"success": True},
            ),
            TaskStep(
                step_id="step_sys_3",
                description="Create workspace report deliverable",
                tool_id="create_document",
                tool_args={
                    "file_path": "docs/RESUMED_DELIVERABLE.md",
                    "title": "Resumed Deliverable",
                    "sections": {"Resumption Verification": "Step 3 completed after surviving restart."},
                },
                status="PENDING",
            ),
        ]
        task.status = "INTERRUPTED"
        task.current_step_index = 2
        self.task_manager.save_task(task)

        # Write interrupted progress snapshot
        prog = TaskProgressSnapshot(
            task_id=task_id,
            objective=task.user_objective,
            status="INTERRUPTED",
            percent_complete=66.6,
            current_step=2,
            total_steps=3,
            current_action="Interrupted before step 3",
            artifacts_count=0,
            last_heartbeat=time.time(),
        )
        ws.update_progress(prog)

        # 2. Resume task from disk
        summary = self.runtime.resume_task(task_id)

        self.assertTrue(summary.success)
        self.assertEqual(summary.status, "COMPLETED")
        self.assertEqual(summary.steps_completed, 3)

        # Verify deliverable exists
        doc_path = REPO_ROOT / "docs" / "RESUMED_DELIVERABLE.md"
        self.assertTrue(doc_path.exists())

        print(f"[TEST 7 PASS] Interrupted task resumed from step 3 and completed: {summary.spoken_summary[:65]}...")

    # -------------------------------------------------------------------------
    # TEST 8: Consequential Security Guard & Credential Masking
    # -------------------------------------------------------------------------
    def test_08_security_guard_and_credential_masking(self):
        """Verify consequential operation blocking and zero credential leakage."""
        # 1. Classification of consequential actions
        tier_safe, _ = self.security_policy.classify_action("read_file", {"file_path": "test.txt"})
        self.assertEqual(tier_safe, RiskTier.SAFE)

        tier_consequential, desc = self.security_policy.classify_action("execute_command", {"command": "Remove-Item -Recurse -Force /"})
        self.assertEqual(tier_consequential, RiskTier.CONSEQUENTIAL)
        self.assertTrue(self.security_policy.requires_approval("execute_command", {"command": "Remove-Item -Recurse -Force /"}))

        # 2. Approval lifecycle
        req = self.security_policy.create_approval_request("task_sec", "execute_command", {"command": "Remove-Item -Recurse -Force /"})
        self.assertEqual(req.status, "PENDING")
        self.security_policy.resolve_approval(req.request_id, granted=False)
        self.assertEqual(len(self.security_policy.list_pending_approvals()), 0)

        # 3. Credential masking
        raw_log = "Sending request with Bearer eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9 and password='SuperSecretPassword123!'"
        sanitized = CredentialMasker.sanitize(raw_log)
        self.assertNotIn("SuperSecretPassword123!", sanitized)
        self.assertIn("[REDACTED_SECRET]", sanitized)
        self.assertIn("[REDACTED_TOKEN]", sanitized)

        print(f"[SECURITY TEST PASS] Consequential actions gated, credentials masked zero-exposure: '{sanitized}'")

    # -------------------------------------------------------------------------
    # TEST 9: Live Daemon REST API Verification on Port 5050
    # -------------------------------------------------------------------------
    def test_09_live_daemon_computer_use_endpoints(self):
        """Verify live daemon endpoints at http://127.0.0.1:5050."""
        # 1. Query workspaces list
        req = urllib.request.Request("http://127.0.0.1:5050/api/agent/workspaces")
        with urllib.request.urlopen(req, timeout=5) as r:
            data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(data["success"])
            self.assertIn("workspaces", data)

        # 2. Submit background task
        req_bg = urllib.request.Request(
            "http://127.0.0.1:5050/api/agent/task/background",
            data=json.dumps({"objective": "Background system diagnostic check."}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req_bg, timeout=5) as r:
            bg_data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(bg_data["success"])
            self.assertIn("task_id", bg_data)

        print("[LIVE DAEMON PASS] Workspaces and background execution endpoints verified on port 5050.")


if __name__ == "__main__":
    unittest.main()
