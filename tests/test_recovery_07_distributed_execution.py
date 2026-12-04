"""Comprehensive Test Battery for AIVA Recovery 07: Distributed Execution Core.

Tests authentication, replay defense, idempotency, capability adapters,
process verification, file sandboxing, node registry, task dispatch, SSE event streaming,
and physical execution on PC-B.
"""

import json
import logging
import os
import platform
import subprocess
import time
import unittest
import urllib.error
import urllib.request
import uuid

from packages.swarm.nodes.auth import NodeSecurityManager
from packages.swarm.nodes.protocol import (
    NodeIdentity,
    TaskRequest,
    ExecutionReceipt,
    VerificationVerdict,
    TaskState,
)
from packages.swarm.nodes.adapters import ExecutionAdapterRegistry
from packages.swarm.nodes.verifier import TaskVerifier
from packages.swarm.nodes.event_bus import TaskEventBus
from packages.swarm.nodes.node_agent import NodeAgent
from packages.swarm.nodes.orchestrator import TaskOrchestrator
from packages.swarm.nodes.gateway import TaskGateway

logging.basicConfig(level=logging.WARNING)


class TestSecurityAndAuth(unittest.TestCase):
    """Unit tests for security, auth tokens, replay defense, and path sandboxing."""

    def setUp(self):
        self.workspace = os.path.abspath("./test_workspace_sec")
        os.makedirs(self.workspace, exist_ok=True)
        self.sec = NodeSecurityManager(
            cluster_token="test-cluster-token-xyz-123",
            workspace_dir=self.workspace,
        )

    def tearDown(self):
        import shutil
        if os.path.exists(self.workspace):
            shutil.rmtree(self.workspace, ignore_errors=True)

    def test_token_validation(self):
        self.assertTrue(self.sec.validate_auth_token("test-cluster-token-xyz-123"))
        self.assertFalse(self.sec.validate_auth_token("wrong-token"))
        self.assertFalse(self.sec.validate_auth_token(""))
        self.assertFalse(self.sec.validate_auth_token(None))

    def test_timestamp_replay_defense(self):
        now = time.time()
        ok, _ = self.sec.validate_timestamp(now)
        self.assertTrue(ok)

        # Skew > 60s
        old_time = now - 120.0
        ok, msg = self.sec.validate_timestamp(old_time)
        self.assertFalse(ok)
        self.assertIn("TIMESTAMP_SKEW_EXCEEDED", msg)

        # Missing timestamp
        ok, msg = self.sec.validate_timestamp(None)
        self.assertFalse(ok)
        self.assertIn("MISSING_REQUEST_TIMESTAMP", msg)

    def test_idempotency_and_duplicate_request(self):
        req_id = str(uuid.uuid4())
        is_dup, _, _ = self.sec.check_duplicate_request(req_id)
        self.assertFalse(is_dup)

        self.sec.record_request_in_flight(req_id)
        is_dup, status, _ = self.sec.check_duplicate_request(req_id)
        self.assertTrue(is_dup)
        self.assertEqual(status, "IN_FLIGHT")

        fake_receipt = {"task_id": "t1", "status": "completed"}
        self.sec.record_request_completed(req_id, fake_receipt)
        is_dup, status, cached = self.sec.check_duplicate_request(req_id)
        self.assertTrue(is_dup)
        self.assertEqual(status, "COMPLETED")
        self.assertEqual(cached, fake_receipt)

    def test_path_sandboxing_and_traversal_defense(self):
        # Valid relative path inside workspace
        ok, _, canonical = self.sec.sandbox_file_path("sub/test.txt")
        self.assertTrue(ok)
        self.assertTrue(canonical.startswith(self.workspace))

        # Traversal escape
        ok, msg, _ = self.sec.sandbox_file_path("../escape.txt")
        self.assertFalse(ok)
        self.assertIn("SANDBOX_VIOLATION", msg)

        # Deep traversal escape
        ok, msg, _ = self.sec.sandbox_file_path("foo/../../../../windows/system32/cmd.exe")
        self.assertFalse(ok)
        self.assertIn("SANDBOX_VIOLATION", msg)

    def test_application_whitelist(self):
        ok, _, binary = self.sec.validate_application_name("notepad")
        self.assertTrue(ok)
        self.assertEqual(binary, "notepad.exe")

        ok, _, binary = self.sec.validate_application_name("calculator")
        self.assertTrue(ok)
        self.assertEqual(binary, "calc.exe")

        ok, msg, _ = self.sec.validate_application_name("powershell.exe")
        self.assertFalse(ok)
        self.assertIn("APPLICATION_NOT_APPROVED", msg)


class TestPhysicalExecutionAndVerification(unittest.TestCase):
    """Integration & physical execution tests on PC-B."""

    @classmethod
    def setUpClass(cls):
        cls.workspace = r"C:\AIVA_Workspace"
        os.makedirs(cls.workspace, exist_ok=True)
        cls.cluster_token = "aiva-test-cluster-token-2026"

        # Start PC-B Node Agent on port 5052
        cls.agent = NodeAgent(
            node_id="aiva-node-pc-b",
            name="PC-B",
            port=5052,
            host="127.0.0.1",
            cluster_token=cls.cluster_token,
            workspace_dir=cls.workspace,
        )
        cls.agent.start(blocking=False)

        # Start Task Gateway & Orchestrator on port 5051
        cls.event_bus = TaskEventBus(log_file_path=os.path.join(cls.workspace, "test_events.jsonl"))
        cls.security = NodeSecurityManager(cluster_token=cls.cluster_token, workspace_dir=cls.workspace)
        cls.verifier = TaskVerifier(security_manager=cls.security)
        cls.orchestrator = TaskOrchestrator(
            security_manager=cls.security,
            event_bus=cls.event_bus,
            verifier=cls.verifier,
        )
        cls.gateway = TaskGateway(port=5051, host="127.0.0.1", orchestrator=cls.orchestrator)
        cls.gateway.start(blocking=False)
        time.sleep(0.5)

        # Register PC-B Node with Gateway
        identity = cls.agent.identity
        identity.transport_url = "http://127.0.0.1:5052"
        cls.orchestrator.registry.register_node(identity)

    @classmethod
    def tearDownClass(cls):
        cls.agent.stop()
        cls.gateway.stop()

    def test_01_gateway_health_and_node_registration(self):
        req = urllib.request.Request("http://127.0.0.1:5051/health")
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        self.assertEqual(data["status"], "healthy")
        self.assertGreaterEqual(data["cluster_nodes_online"], 1)

    def test_02_pc_b_system_info_task_and_verification(self):
        """Dispatches real diagnostic system info task to PC-B and verifies evidence."""
        result = self.orchestrator.dispatch_task(
            capability="system_info",
            action="get_system_info",
            parameters={},
            target_node="pc-b",
            timeout_seconds=5,
        )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["state"], TaskState.VERIFIED.value)
        self.assertIsNotNone(result["receipt"])
        self.assertIsNotNone(result["verification"])

        receipt = result["receipt"]
        self.assertEqual(receipt["status"], "completed")
        self.assertEqual(receipt["node_id"], "aiva-node-pc-b")
        res_data = receipt["result"]
        self.assertEqual(res_data["hostname"], platform.node())
        self.assertGreater(res_data["cpu_cores"], 0)

        # Independent verification check
        verdict = result["verification"]
        self.assertTrue(verdict["verified"])
        self.assertIn(f"VALID_HOSTNAME: {platform.node()}", verdict["checks_passed"])

    def test_03_pc_b_workspace_file_operations_lifecycle(self):
        """Creates a file on disk, verifies physical content and hash, reads it, deletes it, and verifies absence."""
        test_filename = f"recovery07_test_{int(time.time())}.txt"
        test_content = "AIVA Recovery 07 Distributed Verified Workspace File Content"

        # 1. Create File
        create_res = self.orchestrator.dispatch_task(
            capability="file_operations",
            action="create_file",
            parameters={"file_path": test_filename, "content": test_content},
            target_node="pc-b",
        )
        self.assertEqual(create_res["status"], "completed")
        self.assertEqual(create_res["state"], TaskState.VERIFIED.value)
        file_path = create_res["receipt"]["result"]["file_path"]
        self.assertTrue(os.path.exists(file_path))

        # Independent verification check for creation
        v_create = create_res["verification"]
        self.assertTrue(v_create["verified"])
        self.assertIn("PHYSICAL_FILE_EXISTS_ON_DISK", v_create["checks_passed"])
        self.assertIn("FILE_CONTENT_EXACT_MATCH", v_create["checks_passed"])

        # 2. Read File
        read_res = self.orchestrator.dispatch_task(
            capability="file_operations",
            action="read_file",
            parameters={"file_path": test_filename},
            target_node="pc-b",
        )
        self.assertEqual(read_res["status"], "completed")
        self.assertEqual(read_res["receipt"]["result"]["content"], test_content)
        self.assertTrue(read_res["verification"]["verified"])

        # 3. Delete File
        del_res = self.orchestrator.dispatch_task(
            capability="file_operations",
            action="delete_file",
            parameters={"file_path": test_filename},
            target_node="pc-b",
        )
        self.assertEqual(del_res["status"], "completed")
        self.assertFalse(os.path.exists(file_path))
        self.assertTrue(del_res["verification"]["verified"])
        self.assertIn("FILE_ABSENCE_CONFIRMED_ON_DISK", del_res["verification"]["checks_passed"])

    def test_04_pc_b_application_launch_and_process_table_verification(self):
        """Launches Notepad on PC-B, captures real PID, and verifies process in OS process table."""
        launch_res = self.orchestrator.dispatch_task(
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            target_node="pc-b",
        )
        self.assertEqual(launch_res["status"], "completed")
        self.assertEqual(launch_res["state"], TaskState.VERIFIED.value)

        receipt = launch_res["receipt"]
        pid = receipt["result"]["pid"]
        self.assertIsInstance(pid, int)
        self.assertGreater(pid, 0)

        # Independent verification
        verdict = launch_res["verification"]
        self.assertTrue(verdict["verified"])
        self.assertIn(f"PROCESS_EXISTS_IN_OS_TABLE: PID {pid}", verdict["checks_passed"])
        self.assertTrue(verdict["evidence"]["live_process_detected"])

        # Clean up: close the launched Notepad test process
        try:
            import psutil
            if psutil.pid_exists(pid):
                psutil.Process(pid).terminate()
        except Exception:
            pass

    def test_05_explicit_routing_and_offline_failure_truthfulness(self):
        """Tests that targeting an offline/unregistered node (PC-A) fails truthfully with NO silent redirection."""
        fail_res = self.orchestrator.dispatch_task(
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            target_node="pc-a",  # PC-A is not registered on 5051 yet
        )
        self.assertEqual(fail_res["status"], "failed")
        self.assertEqual(fail_res["state"], TaskState.FAILED.value)
        self.assertIn("ROUTING_FAILED", fail_res["error"])
        # Proof that it was NOT silently redirected to PC-B
        self.assertIsNone(fail_res["receipt"])

    def test_06_unsupported_capability_rejection(self):
        """Tests that an unsupported capability is rejected prior to dispatch."""
        bad_res = self.orchestrator.dispatch_task(
            capability="arbitrary_shell_execution",
            action="format_hard_drive",
            parameters={},
            target_node="pc-b",
        )
        self.assertEqual(bad_res["status"], "failed")
        self.assertIn("ROUTING_FAILED", bad_res["error"])

    def test_07_server_sent_events_stream_verification(self):
        """Verifies that actual lifecycle events were generated, buffered, and delivered via SSE."""
        history = self.event_bus.get_history()
        self.assertGreater(len(history), 5)
        event_types = [ev.event_type for ev in history]

        self.assertIn("task.created", event_types)
        self.assertIn("task.assigned", event_types)
        self.assertIn("task.dispatched", event_types)
        self.assertIn("node.acknowledged", event_types)
        self.assertIn("task.completed", event_types)
        self.assertIn("task.verifying", event_types)
        self.assertIn("task.verified", event_types)


if __name__ == "__main__":
    unittest.main()
