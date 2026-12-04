import copy
import time
import unittest

from packages.swarm.nodes.auth import NodeSecurityManager
from packages.swarm.nodes.protocol import ExecutionReceipt, TaskRequest
from packages.swarm.nodes.receipt_signing import (
    canonical_receipt_bytes,
    sign_receipt,
    validate_android_receipt,
    verify_receipt_signature,
)
from packages.swarm.nodes.verifier import TaskVerifier


TOKEN = "aiva-test-cluster-key-2026"
EXPECTED_CANONICAL = """AIVA-ANDROID-RECEIPT-V1
task_id:dGFzay12ZWN0b3ItMDAx
request_id:cmVxLXZlY3Rvci0wMDE
node_id:YWl2YS1ub2RlLWFuZHJvaWQ
action:YW5kcm9pZF9zeXN0ZW1faW5mbw
status:Y29tcGxldGVk
started_at_ms:1795781364259
completed_at_ms:1795781364262
nonce:MDAwMDAwMDAtMDAwMC00MDAwLTgwMDAtMDAwMDAwMDAwMDAx
payload:eyJlcnJvciI6bnVsbCwiZXZpZGVuY2UiOnsiZGV0YWlsIjoiY2Fmw6kiLCJzYW1wbGVfcmF0aW8iOjEuMjUsInZlcmlmaWVkX21vZGVsIjoiSTI0MDUiLCJ2ZXJpZmllZF9zZGsiOjM2fSwicmVzdWx0Ijp7ImF2YWlsYWJsZV9yYW1fbWIiOjIwOTksImJhdHRlcnlfcGN0IjoxMDAsIm1vZGVsIjoiSTI0MDUiLCJvc192ZXJzaW9uIjoiMTYiLCJzZGtfbGV2ZWwiOjM2fX0
"""
EXPECTED_SIGNATURE = "37b4df18dfe8d191d95b25a8e18c8c54d1b07445a2320129c184af0fa556d76e"


def vector():
    return {
        "task_id": "task-vector-001",
        "request_id": "req-vector-001",
        "node_id": "aiva-node-android",
        "action": "android_system_info",
        "status": "completed",
        "started_at_ms": 1795781364259,
        "completed_at_ms": 1795781364262,
        "nonce": "00000000-0000-4000-8000-000000000001",
        "result": {
            "os_version": "16", "sdk_level": 36, "model": "I2405",
            "battery_pct": 100, "available_ram_mb": 2099,
        },
        "evidence": {"verified_sdk": 36, "verified_model": "I2405", "detail": "café", "sample_ratio": 1.25},
        "error": None,
    }


class AndroidReceiptSigningTests(unittest.TestCase):
    def test_python_bytes_and_signature_match_kotlin_fixed_vector(self):
        self.assertEqual(canonical_receipt_bytes(vector()).decode("utf-8"), EXPECTED_CANONICAL)
        self.assertEqual(sign_receipt(vector(), TOKEN), EXPECTED_SIGNATURE)
        self.assertTrue(verify_receipt_signature({**vector(), "signature": EXPECTED_SIGNATURE}, TOKEN))

    def test_signed_fields_and_payload_are_integrity_protected(self):
        original = vector()
        signature = sign_receipt(original, TOKEN)
        for field, changed in (
            ("completed_at_ms", original["completed_at_ms"] + 1),
            ("task_id", "task-modified"),
            ("node_id", "aiva-node-other"),
            ("action", "android_notification"),
        ):
            tampered = copy.deepcopy(original)
            tampered[field] = changed
            tampered["signature"] = signature
            self.assertFalse(verify_receipt_signature(tampered, TOKEN), field)
        tampered = copy.deepcopy(original)
        tampered["result"]["battery_pct"] = 99
        tampered["signature"] = signature
        self.assertFalse(verify_receipt_signature(tampered, TOKEN), "telemetry payload")

    def test_python_signature_is_kotlin_verifiable_vector(self):
        # Kotlin unit test independently computes these same bytes and verifies this signature.
        self.assertEqual(sign_receipt(vector(), TOKEN), EXPECTED_SIGNATURE)

    def test_gateway_requires_a_valid_fresh_signed_receipt(self):
        receipt = vector()
        now_ms = int(time.time() * 1000)
        receipt["started_at_ms"] = now_ms - 100
        receipt["completed_at_ms"] = now_ms
        receipt["started_at"] = (now_ms - 100) / 1000
        receipt["completed_at"] = now_ms / 1000
        receipt["signature"] = sign_receipt(receipt, TOKEN)
        self.assertEqual(validate_android_receipt(receipt, TOKEN, now_ms), (True, "OK"))
        receipt.pop("signature")
        self.assertEqual(validate_android_receipt(receipt, TOKEN, now_ms)[1], "ANDROID_RECEIPT_SIGNATURE_REQUIRED")
        receipt["signature"] = sign_receipt(receipt, TOKEN)
        self.assertEqual(validate_android_receipt(receipt, TOKEN, now_ms + 61_000)[1], "ANDROID_RECEIPT_EXPIRED")

    def test_replay_nonce_remains_rejected(self):
        security = NodeSecurityManager(cluster_token=TOKEN)
        self.assertEqual(security.validate_nonce("receipt-nonce-fixed"), (True, "OK"))
        self.assertEqual(security.validate_nonce("receipt-nonce-fixed"), (False, "NONCE_REPLAYED"))

    def test_expired_signed_receipt_is_rejected(self):
        now_ms = int(time.time() * 1000)
        receipt_data = {
            "task_id": "task-expired", "request_id": "req-expired",
            "node_id": "aiva-node-android", "action": "android_system_info",
            "status": "completed", "started_at_ms": now_ms - 180_000,
            "completed_at_ms": now_ms - 180_000,
            "started_at": (now_ms - 180_000) / 1000,
            "completed_at": (now_ms - 180_000) / 1000,
            "nonce": "expired-receipt-nonce", "result": {"os_version": "16", "sdk_level": 36, "model": "I2405", "battery_pct": 80},
            "evidence": {}, "error": None,
        }
        receipt_data["signature"] = sign_receipt(receipt_data, TOKEN)
        task = TaskRequest(
            task_id=receipt_data["task_id"], request_id=receipt_data["request_id"],
            issued_by="test", target_node=receipt_data["node_id"],
            capability="android_system_info", action=receipt_data["action"],
            parameters={}, timeout_seconds=30, issued_at=time.time() - 200,
        )
        receipt = ExecutionReceipt.from_dict(receipt_data)
        verdict = TaskVerifier(NodeSecurityManager(cluster_token=TOKEN)).verify_task_execution(task, receipt)
        self.assertFalse(verdict.verified)
        self.assertIn("ANDROID_RECEIPT_EXPIRED", verdict.checks_failed)


if __name__ == "__main__":
    unittest.main()
