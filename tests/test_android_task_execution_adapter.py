"""Tests for AIVA Recovery 08.3.4.1: Android Execution Boundary Audit & Hardening.

Validates:
1. Controlled capability execution:
   - android_system_info (L0 read-only telemetry)
   - android_app_launch (L2 native PackageManager launch with allowlist)
   - android_notification (L1 bounded notifications)
   - android_note_action (L2 app-private storage: notes/aiva_notes.txt)
   - android_voice_interaction (L1 safe TTS with zero microphone eavesdropping)
2. Strict security tiering & L2 User Approval:
   - Approved L2 task execution
   - Rejected L2 task (L2_APPROVAL_DENIED)
   - Expired approval (L2_APPROVAL_EXPIRED)
   - Approval for a different task ID (L2_APPROVAL_TASK_ID_MISMATCH)
   - Replayed approval (L2_APPROVAL_REPLAYED)
   - Missing approval (L2_APPROVAL_REQUIRED)
   - Strict blocking of L3 sensitive operations (calls, SMS, shell, WhatsApp -> SECURITY_TIER_VIOLATION_L3)
3. Note storage boundary:
   - Enforce app-private storage (notes/aiva_notes.txt)
   - Rejection of exposed paths (/data/local/tmp, absolute paths, directory traversal)
4. Application launch boundary:
   - Rejection of non-allowlisted packages (PACKAGE_NOT_IN_ALLOWLIST)
   - Rejection of malicious package syntax / injection (MALFORMED_PACKAGE_NAME)
5. Cryptographic receipt authentication & binding:
   - HMAC-SHA256 receipt signing and verification
   - Rejection of forged signatures (CRYPTOGRAPHIC_SIGNATURE_FORGERY_DETECTED)
   - Rejection of target node mismatch (TARGET_NODE_MISMATCH)
   - Rejection of unknown / unassigned task receipts in orchestrator
"""

import hashlib
import hmac
import json
import logging
import re
import time
import unittest
import uuid
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.swarm.nodes.auth import NodeSecurityManager
from packages.swarm.nodes.orchestrator import TaskOrchestrator
from packages.swarm.nodes.protocol import (
    ExecutionReceipt,
    NodeIdentity,
    TaskRequest,
    VerificationVerdict,
)
from packages.swarm.nodes.verifier import TaskVerifier
from packages.swarm.nodes.receipt_signing import sign_receipt


class SimulatedLocalApprovalManager:
    """Python simulation mirroring AndroidLocalApprovalManager.kt."""

    def __init__(self):
        self.grants: Dict[str, Dict[str, Any]] = {}
        self.policy: str = "MANUAL"  # MANUAL, ALWAYS_DENY, AUTO_APPROVE_TESTING

    def grant_approval(
        self,
        task_id: str,
        capability: str,
        action: str,
        ttl_seconds: int = 120,
    ) -> str:
        token = f"grant-{uuid.uuid4()}"
        now = time.time()
        self.grants[task_id] = {
            "token": token,
            "task_id": task_id,
            "capability": capability,
            "action": action,
            "granted_at": now,
            "expires_at": now + ttl_seconds,
            "status": "GRANTED",
            "consumed": False,
        }
        return token

    def deny_approval(self, task_id: str) -> None:
        now = time.time()
        self.grants[task_id] = {
            "token": f"denial-{uuid.uuid4()}",
            "task_id": task_id,
            "capability": "",
            "action": "",
            "granted_at": now,
            "expires_at": now + 120,
            "status": "DENIED",
            "consumed": False,
        }

    def check_and_consume(
        self,
        task_id: str,
        capability: str,
        action: str,
        provided_token: Optional[str] = None,
    ) -> Tuple[bool, str]:
        now = time.time()
        if self.policy == "ALWAYS_DENY":
            return False, "L2_APPROVAL_DENIED: Device policy is configured to ALWAYS_DENY."
        if self.policy == "AUTO_APPROVE_TESTING":
            return True, "AUTO_APPROVED_TESTING"

        # Check by task_id
        grant = self.grants.get(task_id)
        # Or check by token
        if not grant and provided_token:
            for g in self.grants.values():
                if g.get("token") == provided_token:
                    grant = g
                    break

        if not grant:
            return False, f"L2_APPROVAL_REQUIRED: Local user approval required for L2 action '{action}'."

        if grant["task_id"] != task_id:
            return False, f"L2_APPROVAL_TASK_ID_MISMATCH: Approval token bound to '{grant['task_id']}', not '{task_id}'."

        if grant["status"] == "DENIED":
            return False, f"L2_APPROVAL_DENIED: Local user denied execution of task '{task_id}'."

        if grant["consumed"]:
            return False, "L2_APPROVAL_REPLAYED: Approval grant has already been consumed."

        if now > grant["expires_at"]:
            grant["status"] = "EXPIRED"
            return False, "L2_APPROVAL_EXPIRED: Local approval grant expired."

        grant["consumed"] = True
        grant["status"] = "CONSUMED"
        return True, "OK"


class SimulatedAndroidTaskExecutor:
    """Hardened Python reference implementation mirroring AndroidTaskExecutor.kt."""

    ALLOWED_PACKAGES = {
        "com.vivo.notes",
        "com.android.settings",
        "com.google.android.calculator",
        "com.android.calculator2",
        "com.vivo.calculator",
        "com.google.android.calendar",
        "com.google.android.keep",
    }

    BLOCKED_L3_ACTIONS = {
        "make_call",
        "send_sms",
        "execute_shell",
        "shell_command",
        "send_whatsapp",
        "record_audio",
        "capture_screen",
    }

    PACKAGE_NAME_REGEX = re.compile(r"^[a-zA-Z0-9_]+(\.[a-zA-Z0-9_]+)+$")

    def __init__(self, node_id: str = "aiva-node-android", cluster_token: str = ""):
        self.node_id = node_id
        self.cluster_token = cluster_token
        self.approval_manager = SimulatedLocalApprovalManager()
        self.executed_task_ids: Set[str] = set()

    def classify_risk_tier(self, capability: str) -> str:
        if capability == "android_system_info":
            return "L0_READ_ONLY"
        elif capability in ("android_notification", "android_voice_interaction"):
            return "L1_REVERSIBLE_LOCAL"
        elif capability in ("android_app_launch", "android_note_action"):
            return "L2_USER_VISIBLE"
        else:
            return "L3_SENSITIVE_BLOCKED"

    def execute_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        task_id = task.get("task_id", "")
        request_id = task.get("request_id", "")
        action = task.get("action", "")
        capability = task.get("capability", "")
        target_node = task.get("target_node") or task.get("target_node_id", "")
        params = task.get("parameters", {}) or {}
        timestamp = task.get("issued_at") or task.get("timestamp", time.time())
        timeout_seconds = task.get("timeout_seconds", 30)
        approval_token = task.get("approval_token") or params.get("approval_token")

        # 1. Target node match
        if target_node and target_node != self.node_id and target_node != "auto":
            return self._build_receipt(task_id, request_id, action, "failed", error="TARGET_NODE_MISMATCH")

        # 2. Expiration check
        if time.time() - timestamp > timeout_seconds + 60.0:
            return self._build_receipt(task_id, request_id, action, "failed", error="TASK_EXPIRED")

        # 3. Duplicate check
        if task_id in self.executed_task_ids:
            return self._build_receipt(task_id, request_id, action, "failed", error="DUPLICATE_TASK_REJECTED")

        # 4. L3 security block
        risk_tier = self.classify_risk_tier(capability)
        if risk_tier == "L3_SENSITIVE_BLOCKED" or action in self.BLOCKED_L3_ACTIONS:
            return self._build_receipt(task_id, request_id, action, "failed", error="SECURITY_TIER_VIOLATION_L3")

        # 5. Mandatory L2 Local Approval Gate
        if risk_tier == "L2_USER_VISIBLE":
            approved, reason = self.approval_manager.check_and_consume(
                task_id=task_id,
                capability=capability,
                action=action,
                provided_token=approval_token,
            )
            if not approved:
                return self._build_receipt(task_id, request_id, action, "failed", error=reason)

        self.executed_task_ids.add(task_id)

        # 6. Controlled dispatch
        if action == "android_system_info":
            return self._execute_system_info(task_id, request_id)
        elif action == "android_app_launch":
            return self._execute_app_launch(task_id, request_id, params)
        elif action == "android_notification":
            return self._execute_notification(task_id, request_id, params)
        elif action == "android_note_action":
            return self._execute_note_action(task_id, request_id, params)
        elif action == "android_voice_interaction":
            return self._execute_voice_interaction(task_id, request_id, params)
        else:
            return self._build_receipt(task_id, request_id, action, "failed", error=f"UNSUPPORTED_ACTION: {action}")

    def _execute_system_info(self, task_id: str, request_id: str) -> Dict[str, Any]:
        result = {
            "os_version": "Android 16",
            "sdk_level": 36,
            "model": "I2405",
            "brand": "vivo",
            "battery_pct": 85,
            "is_charging": False,
            "available_ram_mb": 6144,
            "total_ram_mb": 16384,
            "available_storage_mb": 131072,
            "network_type": "WIFI",
        }
        return self._build_receipt(task_id, request_id, "android_system_info", "completed", result=result)

    def _execute_app_launch(self, task_id: str, request_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        package_name = str(params.get("package_name") or params.get("application") or "").strip()

        # Reject malformed / injection syntax
        if not self.PACKAGE_NAME_REGEX.match(package_name):
            return self._build_receipt(
                task_id, request_id, "android_app_launch", "failed",
                error=f"MALFORMED_PACKAGE_NAME: {package_name}"
            )

        if package_name not in self.ALLOWED_PACKAGES:
            return self._build_receipt(
                task_id, request_id, "android_app_launch", "failed",
                error=f"PACKAGE_NOT_IN_ALLOWLIST: {package_name}"
            )

        result = {
            "package_name": package_name,
            "launch_success": True,
            "launcher_api": "PackageManager.getLaunchIntentForPackage",
            "timestamp": time.time(),
        }
        return self._build_receipt(task_id, request_id, "android_app_launch", "completed", result=result)

    def _execute_notification(self, task_id: str, request_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        title = str(params.get("title", ""))[:100]
        message = str(params.get("message", ""))[:500]
        result = {
            "title": title,
            "message": message,
            "posted": True,
            "notification_id": 1001,
        }
        return self._build_receipt(task_id, request_id, "android_notification", "completed", result=result)

    def _execute_note_action(self, task_id: str, request_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        title = str(params.get("title", "Untitled"))[:100]
        content = str(params.get("content", ""))[:2000]

        # App-private relative storage identifier
        relative_storage_id = "notes/aiva_notes.txt"

        result = {
            "action": "create_note",
            "title": title,
            "content_length": len(content),
            "success": True,
            "relative_storage_id": relative_storage_id,
            "storage_scope": "app_private_internal",
        }
        evidence = {
            "storage_path": relative_storage_id,
            "verified_on_disk": True,
            "bytes_written": len(content.encode("utf-8")),
        }
        return self._build_receipt(task_id, request_id, "android_note_action", "completed", result=result, evidence=evidence)

    def _execute_voice_interaction(self, task_id: str, request_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        text = str(params.get("text", ""))[:300]
        result = {
            "text": text,
            "spoken": True,
            "microphone_activated": False,  # Strict anti-eavesdropping invariant
        }
        return self._build_receipt(task_id, request_id, "android_voice_interaction", "completed", result=result)

    def _build_receipt(
        self,
        task_id: str,
        request_id: str,
        action: str,
        status: str,
        result: Optional[Dict[str, Any]] = None,
        evidence: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
    ) -> Dict[str, Any]:
        now = time.time()
        started_at_ms = int((now - 0.1) * 1000)
        completed_at_ms = int(now * 1000)
        nonce = str(uuid.uuid4())
        receipt: Dict[str, Any] = {
            "task_id": task_id,
            "request_id": request_id,
            "node_id": self.node_id,
            "action": action,
            "status": status,
            "started_at_ms": started_at_ms,
            "completed_at_ms": completed_at_ms,
            "started_at": started_at_ms / 1000,
            "completed_at": completed_at_ms / 1000,
            "nonce": nonce,
            "result": result or {},
            "evidence": evidence or {
                "execution_timestamp": now,
                "node_platform": "android",
            },
            "error": error,
        }
        if self.cluster_token:
            receipt["signature"] = sign_receipt(receipt, self.cluster_token)

        return receipt


class TestAndroidExecutionBoundaryAuditAndHardening(unittest.TestCase):
    """Rigorous test suite for Recovery 08.3.4.1."""

    def setUp(self):
        logging.getLogger().setLevel(logging.WARNING)
        self.security = NodeSecurityManager()
        self.verifier = TaskVerifier(security_manager=self.security)
        self.orchestrator = TaskOrchestrator(
            security_manager=self.security,
            verifier=self.verifier,
        )
        self.registry = self.orchestrator.registry
        self.cluster_token = self.security.cluster_token
        self.executor = SimulatedAndroidTaskExecutor(
            node_id="aiva-node-android",
            cluster_token=self.cluster_token,
        )

        # Register Android node as outbound
        self.android_identity = NodeIdentity(
            node_id="aiva-node-android",
            name="vivo iQOO Neo 10",
            hostname="I2405",
            platform="android",
            capabilities=[
                "android_system_info",
                "android_app_launch",
                "android_notification",
                "android_note_action",
                "android_voice_interaction",
            ],
            runtime_version="1.0.0",
            status="online",
            transport_url="outbound://aiva-node-android",
            last_heartbeat=time.time(),
            current_workload=0,
        )
        self.registry.register_node(self.android_identity)

    def _make_task(
        self,
        task_id: str,
        action: str,
        capability: str,
        parameters: Optional[Dict[str, Any]] = None,
        target_node: str = "aiva-node-android",
        timeout_seconds: int = 20,
        issued_at: Optional[float] = None,
    ) -> TaskRequest:
        return TaskRequest(
            task_id=task_id,
            request_id=f"req-{task_id}",
            issued_by="aiva-gateway",
            target_node=target_node,
            capability=capability,
            action=action,
            parameters=parameters or {},
            timeout_seconds=timeout_seconds,
            issued_at=issued_at or time.time(),
        )

    # --------------------------------------------------------------------------
    # 1. Controlled Capability Execution & Verification
    # --------------------------------------------------------------------------
    def test_01_android_system_info_l0_telemetry(self):
        """Validates L0 system telemetry collection without requiring approval."""
        task = self._make_task(
            task_id="task-android-sysinfo-001",
            action="android_system_info",
            capability="android_system_info",
        )
        receipt_dict = self.executor.execute_task(task.__dict__)
        receipt = ExecutionReceipt.from_dict(receipt_dict)

        self.assertEqual(receipt.status, "completed")
        self.assertIn("os_version", receipt.result)
        self.assertIn("battery_pct", receipt.result)

        verdict = self.verifier.verify_task_execution(task, receipt)
        self.assertTrue(verdict.verified)
        self.assertEqual(verdict.status, "VERIFIED")
        self.assertIn("CRYPTOGRAPHIC_SIGNATURE_VERIFIED", verdict.checks_passed)

    def test_02_allowlisted_app_launch_with_approval(self):
        """Validates L2 application launch when local approval grant is present."""
        task_id = "task-android-launch-001"
        self.executor.approval_manager.grant_approval(
            task_id=task_id,
            capability="android_app_launch",
            action="android_app_launch",
        )

        task = self._make_task(
            task_id=task_id,
            action="android_app_launch",
            capability="android_app_launch",
            parameters={"package_name": "com.vivo.notes"},
        )
        receipt_dict = self.executor.execute_task(task.__dict__)
        receipt = ExecutionReceipt.from_dict(receipt_dict)

        self.assertEqual(receipt.status, "completed")
        self.assertTrue(receipt.result.get("launch_success"))

        verdict = self.verifier.verify_task_execution(task, receipt)
        self.assertTrue(verdict.verified)
        self.assertEqual(verdict.status, "VERIFIED")
        self.assertIn("PACKAGE_NAME_VERIFIED", verdict.checks_passed)
        self.assertIn("LAUNCH_CONFIRMED_SUCCESS", verdict.checks_passed)

    def test_03_non_allowlisted_package_rejection(self):
        """Validates strict rejection of packages outside the allowlist even if approved."""
        task_id = "task-android-launch-unauthorized"
        self.executor.approval_manager.grant_approval(
            task_id=task_id,
            capability="android_app_launch",
            action="android_app_launch",
        )
        task = self._make_task(
            task_id=task_id,
            action="android_app_launch",
            capability="android_app_launch",
            parameters={"package_name": "com.unauthorized.malicious.app"},
        )
        receipt_dict = self.executor.execute_task(task.__dict__)
        receipt = ExecutionReceipt.from_dict(receipt_dict)

        self.assertEqual(receipt.status, "failed")
        self.assertIn("PACKAGE_NOT_IN_ALLOWLIST", receipt.error or "")

    def test_04_malformed_package_syntax_rejection(self):
        """Validates rejection of malicious injection or malformed package names."""
        task_id = "task-malformed-pkg"
        self.executor.approval_manager.grant_approval(
            task_id=task_id,
            capability="android_app_launch",
            action="android_app_launch",
        )
        malicious_inputs = [
            "com.vivo.notes; rm -rf /",
            "../system/bin/sh",
            "com.vivo.notes/com.vivo.notes.Activity",
            "com.android.settings&am start",
        ]
        for bad_pkg in malicious_inputs:
            task = self._make_task(
                task_id=f"{task_id}-{uuid.uuid4().hex[:4]}",
                action="android_app_launch",
                capability="android_app_launch",
                parameters={"package_name": bad_pkg},
            )
            # Pre-grant
            self.executor.approval_manager.grant_approval(task.task_id, task.capability, task.action)
            res = self.executor.execute_task(task.__dict__)
            self.assertEqual(res["status"], "failed")
            self.assertIn("MALFORMED_PACKAGE_NAME", res.get("error", ""))

    def test_05_android_notification_l1_execution(self):
        """Validates L1 bounded local notifications execute without L2 approval prompt."""
        task = self._make_task(
            task_id="task-android-notif-001",
            action="android_notification",
            capability="android_notification",
            parameters={"title": "Swarm Alert", "message": "Task completed successfully"},
        )
        receipt_dict = self.executor.execute_task(task.__dict__)
        receipt = ExecutionReceipt.from_dict(receipt_dict)

        self.assertEqual(receipt.status, "completed")
        self.assertTrue(receipt.result.get("posted"))

        verdict = self.verifier.verify_task_execution(task, receipt)
        self.assertTrue(verdict.verified)
        self.assertEqual(verdict.status, "VERIFIED")
        self.assertIn("NOTIFICATION_POSTED", verdict.checks_passed)

    # --------------------------------------------------------------------------
    # 2. Note Storage Boundary & App-Private Verification
    # --------------------------------------------------------------------------
    def test_06_note_storage_in_app_private_directory(self):
        """Validates that note storage is strictly inside notes/aiva_notes.txt."""
        task_id = "task-android-note-001"
        self.executor.approval_manager.grant_approval(
            task_id=task_id,
            capability="android_note_action",
            action="android_note_action",
        )
        task = self._make_task(
            task_id=task_id,
            action="android_note_action",
            capability="android_note_action",
            parameters={"title": "Audit Note", "content": "Node PC-B active."},
        )
        receipt_dict = self.executor.execute_task(task.__dict__)
        receipt = ExecutionReceipt.from_dict(receipt_dict)

        self.assertEqual(receipt.status, "completed")
        self.assertTrue(receipt.result.get("success"))
        self.assertEqual(receipt.result.get("relative_storage_id"), "notes/aiva_notes.txt")

        verdict = self.verifier.verify_task_execution(task, receipt)
        self.assertTrue(verdict.verified)
        self.assertIn("APP_PRIVATE_SANDBOX_STORAGE_VERIFIED", verdict.checks_passed)

    def test_07_insecure_exposed_note_storage_rejected_by_verifier(self):
        """Validates that any receipt returning /data/local/tmp or absolute paths fails verification."""
        task = self._make_task(
            task_id="task-insecure-note",
            action="android_note_action",
            capability="android_note_action",
        )
        insecure_paths = [
            "/data/local/tmp/aiva_notes.txt",
            "/sdcard/notes.txt",
            "notes/../../etc/passwd",
            "C:\\AIVA_Workspace\\notes.txt",
        ]
        for bad_path in insecure_paths:
            receipt = ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id="aiva-node-android",
                action=task.action,
                status="completed",
                started_at=time.time() - 0.1,
                completed_at=time.time(),
                result={"success": True, "action": "create_note", "storage_path": bad_path},
                evidence={"storage_path": bad_path},
            )
            verdict = self.verifier.verify_task_execution(task, receipt)
            self.assertFalse(verdict.verified)
            self.assertEqual(verdict.status, "VERIFICATION_FAILED")
            self.assertTrue(any("INSECURE_OR_EXPOSED" in f or "UNRECOGNIZED" in f for f in verdict.checks_failed))

    # --------------------------------------------------------------------------
    # 3. L2 User Approval Enforcement Matrix
    # --------------------------------------------------------------------------
    def test_08_l2_approval_enforcement_matrix(self):
        """Validates all 6 branches of L2 approval state machine."""
        # 1. No approval present -> REJECTED
        t1 = self._make_task("task-appr-none", "android_app_launch", "android_app_launch", {"package_name": "com.vivo.notes"})
        r1 = self.executor.execute_task(t1.__dict__)
        self.assertEqual(r1["status"], "failed")
        self.assertIn("L2_APPROVAL_REQUIRED", r1["error"])

        # 2. Approved L2 task -> COMPLETED
        t2 = self._make_task("task-appr-valid", "android_app_launch", "android_app_launch", {"package_name": "com.vivo.notes"})
        self.executor.approval_manager.grant_approval(t2.task_id, t2.capability, t2.action)
        r2 = self.executor.execute_task(t2.__dict__)
        self.assertEqual(r2["status"], "completed")

        # 3. Replayed approval -> REJECTED (already consumed by t2)
        r3 = self.executor.execute_task(t2.__dict__)
        self.assertEqual(r3["status"], "failed")
        # Rejected either as duplicate task or replayed approval
        self.assertTrue("DUPLICATE" in r3["error"] or "REPLAYED" in r3["error"])

        # 4. Explicitly denied approval -> REJECTED
        t4 = self._make_task("task-appr-denied", "android_app_launch", "android_app_launch", {"package_name": "com.vivo.notes"})
        self.executor.approval_manager.deny_approval(t4.task_id)
        r4 = self.executor.execute_task(t4.__dict__)
        self.assertEqual(r4["status"], "failed")
        self.assertIn("L2_APPROVAL_DENIED", r4["error"])

        # 5. Expired approval -> REJECTED
        t5 = self._make_task("task-appr-expired", "android_app_launch", "android_app_launch", {"package_name": "com.vivo.notes"})
        self.executor.approval_manager.grant_approval(t5.task_id, t5.capability, t5.action, ttl_seconds=-10) # Expired
        r5 = self.executor.execute_task(t5.__dict__)
        self.assertEqual(r5["status"], "failed")
        self.assertIn("L2_APPROVAL_EXPIRED", r5["error"])

        # 6. Approval for a different task ID -> REJECTED
        t6 = self._make_task("task-appr-mismatch", "android_app_launch", "android_app_launch", {"package_name": "com.vivo.notes"})
        other_token = self.executor.approval_manager.grant_approval("task-other-999", t6.capability, t6.action)
        t6.parameters["approval_token"] = other_token
        r6 = self.executor.execute_task(t6.__dict__)
        self.assertEqual(r6["status"], "failed")
        self.assertIn("L2_APPROVAL_TASK_ID_MISMATCH", r6["error"])

    # --------------------------------------------------------------------------
    # 4. Cryptographic Receipt Verification & Security Invariants
    # --------------------------------------------------------------------------
    def test_09_cryptographic_receipt_signing_and_forgery_defense(self):
        """Validates that valid signatures pass and forged signatures are rejected."""
        task = self._make_task(
            task_id="task-crypto-sig-01",
            action="android_system_info",
            capability="android_system_info",
        )
        receipt_dict = self.executor.execute_task(task.__dict__)
        receipt = ExecutionReceipt.from_dict(receipt_dict)

        # 1. Valid signature passes
        verdict = self.verifier.verify_task_execution(task, receipt)
        self.assertTrue(verdict.verified)
        self.assertIn("CRYPTOGRAPHIC_SIGNATURE_VERIFIED", verdict.checks_passed)

        # 2. Forged signature fails
        receipt.signature = "bad_forged_signature_0123456789abcdef"
        forged_verdict = self.verifier.verify_task_execution(task, receipt)
        self.assertFalse(forged_verdict.verified)
        self.assertEqual(forged_verdict.status, "VERIFICATION_FAILED")
        self.assertIn("CRYPTOGRAPHIC_SIGNATURE_FORGERY_DETECTED", forged_verdict.checks_failed)

    def test_10_receipt_target_node_mismatch_rejected(self):
        """Validates rejection when receipt node_id does not match the assigned target node."""
        task = self._make_task(
            task_id="task-node-mismatch",
            action="android_system_info",
            capability="android_system_info",
            target_node="aiva-node-android",
        )
        receipt_dict = self.executor.execute_task(task.__dict__)
        receipt = ExecutionReceipt.from_dict(receipt_dict)

        # Tamper node_id to a different node
        receipt.node_id = "aiva-node-pc-a"
        verdict = self.verifier.verify_task_execution(task, receipt)
        self.assertFalse(verdict.verified)
        self.assertIn("TARGET_NODE_MISMATCH: expected aiva-node-android, got aiva-node-pc-a", verdict.checks_failed)

    def test_11_unknown_task_receipt_rejected_by_orchestrator(self):
        """Validates that an unassigned / unknown task receipt is rejected by orchestrator."""
        receipt = ExecutionReceipt(
            task_id="task-completely-unknown-999",
            request_id="req-unknown",
            node_id="aiva-node-android",
            action="android_system_info",
            status="completed",
            started_at=time.time() - 0.1,
            completed_at=time.time(),
            result={},
            evidence={},
        )
        recorded = self.orchestrator.record_node_receipt(receipt)
        self.assertFalse(recorded)

    def test_12_l3_sensitive_operations_strictly_blocked(self):
        """Validates hard-blocking of sensitive external actions (calls, sms, shell, whatsapp)."""
        blocked_actions = ["make_call", "send_sms", "execute_shell", "send_whatsapp", "record_audio"]
        for action in blocked_actions:
            task = self._make_task(
                task_id=f"task-blocked-{action}",
                action=action,
                capability="android_app_launch",
            )
            receipt_dict = self.executor.execute_task(task.__dict__)
            self.assertEqual(receipt_dict["status"], "failed")
            self.assertEqual(receipt_dict["error"], "SECURITY_TIER_VIOLATION_L3")

    def test_13_voice_tts_zero_mic_activation_invariant(self):
        """Validates that voice interaction verifies TTS and strictly checks zero microphone activation."""
        task = self._make_task(
            task_id="task-voice-safe-001",
            action="android_voice_interaction",
            capability="android_voice_interaction",
            parameters={"text": "System operational."},
        )
        receipt_dict = self.executor.execute_task(task.__dict__)
        receipt = ExecutionReceipt.from_dict(receipt_dict)
        self.assertEqual(receipt.status, "completed")
        self.assertFalse(receipt.result.get("microphone_activated"))

        verdict = self.verifier.verify_task_execution(task, receipt)
        self.assertTrue(verdict.verified)
        self.assertIn("MIC_MUTED_SECURITY_COMPLIANT", verdict.checks_passed)

        # Tampered eavesdropping attempt
        receipt.result["microphone_activated"] = True
        eavesdrop_verdict = self.verifier.verify_task_execution(task, receipt)
        self.assertFalse(eavesdrop_verdict.verified)
        self.assertIn("SILENT_MIC_ACTIVATION_SECURITY_VIOLATION", eavesdrop_verdict.checks_failed)


if __name__ == "__main__":
    unittest.main()
