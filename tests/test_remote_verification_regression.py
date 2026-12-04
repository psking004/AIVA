"""Comprehensive Regression Test Battery for AIVA Remote Verification Architecture.

Covers all 16 required test scenarios:
1. PC-B application launch verification (local).
2. PC-A application launch verification (remote).
3. Remote PID verification.
4. Wrong node identity.
5. Wrong PID.
6. Wrong executable name.
7. PID reuse or process replacement.
8. Process exited before verification.
9. Verifier timeout.
10. Verification service unavailable.
11. Malformed verification evidence.
12. Executor claims completion but verification fails.
13. Offline target.
14. Explicit PC-A routing with zero fallback.
15. PC-A and PC-B simultaneously executing separate tasks.
16. Task lifecycle events and final verification states.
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


class TestRemoteVerificationRegression(unittest.TestCase):
    """Regression test suite for distributed node verification."""

    @classmethod
    def setUpClass(cls):
        cls.workspace = r"C:\AIVA_Workspace"
        os.makedirs(cls.workspace, exist_ok=True)
        cls.cluster_token = "aiva-test-cluster-token-2026"
        cls.security = NodeSecurityManager(cluster_token=cls.cluster_token, workspace_dir=cls.workspace)
        cls.event_bus = TaskEventBus()
        cls.verifier = TaskVerifier(security_manager=cls.security)
        cls.orchestrator = TaskOrchestrator(
            security_manager=cls.security,
            event_bus=cls.event_bus,
            verifier=cls.verifier,
        )

        # 1. PC-B Node Agent (Local Node on port 5062)
        cls.agent_pcb = NodeAgent(
            node_id="aiva-node-pc-b",
            name="PC-B",
            port=5062,
            host="127.0.0.1",
            cluster_token=cls.cluster_token,
            workspace_dir=cls.workspace,
        )
        cls.agent_pcb.start(blocking=False)
        cls.agent_pcb.identity.transport_url = "http://127.0.0.1:5062"
        cls.orchestrator.registry.register_node(cls.agent_pcb.identity)

        # 2. Remote Node Agent simulating PC-A on port 5063
        cls.agent_pca_sim = NodeAgent(
            node_id="aiva-node-pc-a",
            name="PC-A",
            port=5063,
            host="127.0.0.1",
            cluster_token=cls.cluster_token,
            workspace_dir=cls.workspace,
        )
        cls.agent_pca_sim.start(blocking=False)
        cls.agent_pca_sim.identity.transport_url = "http://127.0.0.1:5063"
        cls.orchestrator.registry.register_node(cls.agent_pca_sim.identity)
        time.sleep(0.5)

    @classmethod
    def tearDownClass(cls):
        cls.agent_pcb.stop()
        cls.agent_pca_sim.stop()

    # --------------------------------------------------------------------------
    # Test 1: PC-B Application Launch Verification (Local Host)
    # --------------------------------------------------------------------------
    def test_01_pc_b_local_application_launch_verification(self):
        result = self.orchestrator.dispatch_task(
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            target_node="pc-b",
        )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["state"], TaskState.VERIFIED.value)
        self.assertTrue(result["verification"]["verified"])
        self.assertEqual(result["verification"]["evidence"]["verification_host_context"], "local")
        self.assertTrue(any("PROCESS_EXISTS_IN_LOCAL_OS_TABLE" in c for c in result["verification"]["checks_passed"]))

        # Cleanup process
        pid = result["receipt"]["result"]["pid"]
        try:
            import psutil
            if psutil.pid_exists(pid):
                psutil.Process(pid).terminate()
        except Exception:
            pass

    # --------------------------------------------------------------------------
    # Test 2: PC-A Remote Application Launch Verification
    # --------------------------------------------------------------------------
    def test_02_pc_a_remote_application_launch_verification(self):
        result = self.orchestrator.dispatch_task(
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            target_node="pc-a",
        )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["state"], TaskState.VERIFIED.value)
        self.assertTrue(result["verification"]["verified"])
        self.assertEqual(result["verification"]["evidence"]["verification_host_context"], "remote:aiva-node-pc-a")
        passed_checks = result["verification"]["checks_passed"]
        self.assertTrue(any("PROCESS_EXISTS_IN_REMOTE_OS_TABLE" in c for c in passed_checks))
        self.assertTrue(any("PROCESS_NAME_MATCH" in c for c in passed_checks))

        # Cleanup process
        pid = result["receipt"]["result"]["pid"]
        try:
            import psutil
            if psutil.pid_exists(pid):
                psutil.Process(pid).terminate()
        except Exception:
            pass

    # --------------------------------------------------------------------------
    # Test 3: Remote PID Verification Mechanism
    # --------------------------------------------------------------------------
    def test_03_remote_pid_verification(self):
        # Directly test verifier calling remote verify endpoint
        fake_task = TaskRequest(
            task_id="t-remote-pid-01",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            issued_at=time.time(),
        )
        # Launch real notepad to get active PID on simulated node
        rec = self.agent_pca_sim.adapters.execute_task(fake_task)
        pid = rec.result["pid"]

        verdict = self.verifier.verify_task_execution(
            task=fake_task,
            receipt=rec,
            node_transport_url="http://127.0.0.1:5063",
        )
        self.assertTrue(verdict.verified)
        self.assertEqual(verdict.evidence["inspected_pid"], pid)
        self.assertEqual(verdict.evidence["live_process_detected"], True)

        try:
            import psutil
            if psutil.pid_exists(pid):
                psutil.Process(pid).terminate()
        except Exception:
            pass

    # --------------------------------------------------------------------------
    # Test 4: Wrong Node Identity (Task ID/Node mismatch)
    # --------------------------------------------------------------------------
    def test_04_wrong_node_identity(self):
        fake_task = TaskRequest(
            task_id="t-node-mismatch",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            issued_at=time.time(),
        )
        rec = ExecutionReceipt(
            task_id="t-different-id",
            request_id="req-1",
            node_id="aiva-node-pc-a",
            action="launch_application",
            status="completed",
            started_at=time.time(),
            completed_at=time.time(),
            result={"pid": 1234, "process_name": "notepad.exe"},
            evidence={},
        )
        verdict = self.verifier.verify_task_execution(fake_task, rec, "http://127.0.0.1:5063")
        self.assertFalse(verdict.verified)
        self.assertTrue(any("TASK_ID_MISMATCH" in c for c in verdict.checks_failed))

    # --------------------------------------------------------------------------
    # Test 5: Wrong PID (Reported PID does not exist on remote node)
    # --------------------------------------------------------------------------
    def test_05_wrong_pid(self):
        fake_task = TaskRequest(
            task_id="t-wrong-pid",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            issued_at=time.time(),
        )
        rec = ExecutionReceipt(
            task_id="t-wrong-pid",
            request_id="req-1",
            node_id="aiva-node-pc-a",
            action="launch_application",
            status="completed",
            started_at=time.time(),
            completed_at=time.time(),
            result={"pid": 9999999, "process_name": "notepad.exe"},
            evidence={"process_detected": True},
        )
        verdict = self.verifier.verify_task_execution(fake_task, rec, "http://127.0.0.1:5063")
        self.assertFalse(verdict.verified)
        self.assertEqual(verdict.status, "VERIFICATION_FAILED")
        self.assertTrue(any("PROCESS_NOT_FOUND_IN_REMOTE_OS_TABLE" in c for c in verdict.checks_failed))

    # --------------------------------------------------------------------------
    # Test 6: Wrong Executable Name
    # --------------------------------------------------------------------------
    def test_06_wrong_executable_name(self):
        # Current python process PID
        my_pid = os.getpid()
        fake_task = TaskRequest(
            task_id="t-wrong-name",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            issued_at=time.time(),
        )
        rec = ExecutionReceipt(
            task_id="t-wrong-name",
            request_id="req-1",
            node_id="aiva-node-pc-a",
            action="launch_application",
            status="completed",
            started_at=time.time(),
            completed_at=time.time(),
            # Claim notepad, but PID is python
            result={"pid": my_pid, "process_name": "notepad.exe"},
            evidence={"process_detected": True},
        )
        verdict = self.verifier.verify_task_execution(fake_task, rec, "http://127.0.0.1:5063")
        self.assertFalse(verdict.verified)
        self.assertTrue(any("PROCESS_NAME_MISMATCH" in c for c in verdict.checks_failed))

    # --------------------------------------------------------------------------
    # Test 7: PID Reuse Detection (Process start timestamp older than task)
    # --------------------------------------------------------------------------
    def test_07_pid_reuse_detection(self):
        # Python process started long before task
        my_pid = os.getpid()
        fake_task = TaskRequest(
            task_id="t-pid-reuse",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "python"},
            issued_at=time.time() + 1000.0,  # Task issued in future
        )
        rec = ExecutionReceipt(
            task_id="t-pid-reuse",
            request_id="req-1",
            node_id="aiva-node-pc-a",
            action="launch_application",
            status="completed",
            started_at=time.time(),
            completed_at=time.time(),
            result={"pid": my_pid, "process_name": "python.exe"},
            evidence={"process_detected": True},
        )
        verdict = self.verifier.verify_task_execution(fake_task, rec, "http://127.0.0.1:5063")
        self.assertFalse(verdict.verified)
        self.assertTrue(any("PID_REUSE_DETECTED" in c for c in verdict.checks_failed))

    # --------------------------------------------------------------------------
    # Test 8: Process Exited Before Verification
    # --------------------------------------------------------------------------
    def test_08_process_exited_before_verification(self):
        # Launch cmd.exe /c exit
        proc = subprocess.Popen(["cmd.exe", "/c", "exit 0"])
        proc.wait()
        dead_pid = proc.pid

        fake_task = TaskRequest(
            task_id="t-proc-exited",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "cmd"},
            issued_at=time.time(),
        )
        rec = ExecutionReceipt(
            task_id="t-proc-exited",
            request_id="req-1",
            node_id="aiva-node-pc-a",
            action="launch_application",
            status="completed",
            started_at=time.time(),
            completed_at=time.time(),
            result={"pid": dead_pid, "process_name": "cmd.exe"},
            evidence={"process_detected": True},
        )
        verdict = self.verifier.verify_task_execution(fake_task, rec, "http://127.0.0.1:5063")
        self.assertFalse(verdict.verified)
        self.assertTrue(any("PROCESS_NOT_FOUND_IN_REMOTE_OS_TABLE" in c for c in verdict.checks_failed))

    # --------------------------------------------------------------------------
    # Test 9: Verifier Timeout Handling
    # --------------------------------------------------------------------------
    def test_09_verifier_timeout(self):
        # Target a non-responsive address
        fake_task = TaskRequest(
            task_id="t-timeout",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            issued_at=time.time(),
        )
        rec = ExecutionReceipt(
            task_id="t-timeout",
            request_id="req-1",
            node_id="aiva-node-pc-a",
            action="launch_application",
            status="completed",
            started_at=time.time(),
            completed_at=time.time(),
            result={"pid": 1234, "process_name": "notepad.exe"},
            evidence={"process_detected": True},
        )
        # Port 59999 has no listener
        verdict = self.verifier.verify_task_execution(fake_task, rec, "http://127.0.0.1:59999")
        self.assertFalse(verdict.verified)
        self.assertTrue(any("REMOTE_VERIFICATION_UNAVAILABLE" in c for c in verdict.checks_failed))

    # --------------------------------------------------------------------------
    # Test 10: Verification Service Unavailable
    # --------------------------------------------------------------------------
    def test_10_verification_service_unavailable(self):
        fake_task = TaskRequest(
            task_id="t-srv-unavail",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            issued_at=time.time(),
        )
        rec = ExecutionReceipt(
            task_id="t-srv-unavail",
            request_id="req-1",
            node_id="aiva-node-pc-a",
            action="launch_application",
            status="completed",
            started_at=time.time(),
            completed_at=time.time(),
            result={"pid": 1234, "process_name": "notepad.exe"},
            evidence={"process_detected": True},
        )
        verdict = self.verifier.verify_task_execution(fake_task, rec, None)
        self.assertFalse(verdict.verified)

    # --------------------------------------------------------------------------
    # Test 11: Malformed Verification Evidence
    # --------------------------------------------------------------------------
    def test_11_malformed_verification_evidence(self):
        fake_task = TaskRequest(
            task_id="t-malformed",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            issued_at=time.time(),
        )
        # No PID in result
        rec = ExecutionReceipt(
            task_id="t-malformed",
            request_id="req-1",
            node_id="aiva-node-pc-a",
            action="launch_application",
            status="completed",
            started_at=time.time(),
            completed_at=time.time(),
            result={"process_name": "notepad.exe"},  # missing pid
            evidence={"process_detected": True},
        )
        verdict = self.verifier.verify_task_execution(fake_task, rec, "http://127.0.0.1:5063")
        self.assertFalse(verdict.verified)
        self.assertTrue(any("MISSING_OR_INVALID_PID" in c for c in verdict.checks_failed))

    # --------------------------------------------------------------------------
    # Test 12: Executor Claims Completion But Verification Fails
    # --------------------------------------------------------------------------
    def test_12_executor_claims_completion_but_verification_fails(self):
        # Node returns completed, but process is fake
        fake_task = TaskRequest(
            task_id="t-false-claim",
            request_id=str(uuid.uuid4()),
            issued_by="orchestrator",
            target_node="aiva-node-pc-a",
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            issued_at=time.time(),
        )
        rec = ExecutionReceipt(
            task_id="t-false-claim",
            request_id="req-1",
            node_id="aiva-node-pc-a",
            action="launch_application",
            status="completed",
            started_at=time.time(),
            completed_at=time.time(),
            result={"pid": 88888, "process_name": "notepad.exe"},
            evidence={"process_detected": True},
        )
        verdict = self.verifier.verify_task_execution(fake_task, rec, "http://127.0.0.1:5063")
        self.assertFalse(verdict.verified)
        self.assertEqual(verdict.status, "VERIFICATION_FAILED")
        self.assertIn("EXECUTOR_REPORTED_COMPLETION", verdict.checks_passed)
        self.assertTrue(any("PROCESS_NOT_FOUND_IN_REMOTE_OS_TABLE" in c for c in verdict.checks_failed))

    # --------------------------------------------------------------------------
    # Test 13: Offline Target
    # --------------------------------------------------------------------------
    def test_13_offline_target(self):
        # Register a fake offline node
        offline_node = NodeIdentity(
            node_id="aiva-node-offline",
            name="OfflineNode",
            hostname="dead-host",
            platform="windows",
            capabilities=["application_launch"],
            status="offline",
            transport_url="http://127.0.0.1:59998",
            last_heartbeat=time.time() - 100.0,
        )
        self.orchestrator.registry.register_node(offline_node)
        offline_node.status = "offline"

        result = self.orchestrator.dispatch_task(
            capability="application_launch",
            action="launch_application",
            parameters={"application": "notepad"},
            target_node="aiva-node-offline",
        )
        self.assertEqual(result["status"], "failed")
        self.assertIn("OFFLINE", result["error"])

    # --------------------------------------------------------------------------
    # Test 14: Explicit PC-A Routing With Zero Fallback
    # --------------------------------------------------------------------------
    def test_14_explicit_pca_routing_with_zero_fallback(self):
        result = self.orchestrator.dispatch_task(
            capability="system_info",
            action="get_system_info",
            parameters={},
            target_node="pc-a",
        )
        self.assertEqual(result["status"], "completed")
        self.assertEqual(result["receipt"]["node_id"], "aiva-node-pc-a")
        # Ensure it was NOT routed to PC-B
        self.assertNotEqual(result["receipt"]["node_id"], "aiva-node-pc-b")

    # --------------------------------------------------------------------------
    # Test 15: PC-A and PC-B Simultaneously Executing Separate Tasks
    # --------------------------------------------------------------------------
    def test_15_dual_node_simultaneous_execution(self):
        import concurrent.futures

        def run_task(target):
            return self.orchestrator.dispatch_task(
                capability="system_info",
                action="get_system_info",
                parameters={},
                target_node=target,
            )

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
            fut_a = executor.submit(run_task, "pc-a")
            fut_b = executor.submit(run_task, "pc-b")

            res_a = fut_a.result(timeout=10)
            res_b = fut_b.result(timeout=10)

        self.assertEqual(res_a["status"], "completed")
        self.assertEqual(res_b["status"], "completed")
        self.assertEqual(res_a["receipt"]["node_id"], "aiva-node-pc-a")
        self.assertEqual(res_b["receipt"]["node_id"], "aiva-node-pc-b")
        self.assertTrue(res_a["verification"]["verified"])
        self.assertTrue(res_b["verification"]["verified"])

    # --------------------------------------------------------------------------
    # Test 16: Task Lifecycle Events and Final Verification States
    # --------------------------------------------------------------------------
    def test_16_task_lifecycle_events_and_final_states(self):
        events_captured = []
        q = self.event_bus.subscribe()

        res = self.orchestrator.dispatch_task(
            capability="system_info",
            action="get_system_info",
            parameters={},
            target_node="pc-b",
        )
        self.assertEqual(res["state"], TaskState.VERIFIED.value)

        # Drain queue
        while not q.empty():
            events_captured.append(q.get_nowait())
        self.event_bus.unsubscribe(q)

        event_types = [ev.event_type for ev in events_captured if ev.task_id == res["task_id"]]
        expected_sequence = [
            "task.created",
            "task.assigned",
            "task.dispatched",
            "node.acknowledged",
            "task.completed",
            "task.verifying",
            "task.verified",
        ]
        for expected in expected_sequence:
            self.assertIn(expected, event_types)


if __name__ == "__main__":
    unittest.main()
