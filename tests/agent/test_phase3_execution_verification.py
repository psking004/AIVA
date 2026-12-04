"""Tests for AIVA Phase 3 - Execution State, Truthfulness & Verification Engine."""

import unittest
from pathlib import Path
from packages.swarm.lifecycle.truthfulness_engine import (
    DetailedTaskState,
    ExecutionTruthfulnessEngine,
)


class TestPhase3ExecutionVerification(unittest.TestCase):
    """Validates the 25-state truthfulness engine, interruption recovery, and rejection of false claims."""

    def setUp(self):
        self.ledger_file = Path(r"C:\Users\bhara\AIVA\backend\data\tasks\test_verification_ledger.jsonl")
        if self.ledger_file.exists():
            self.ledger_file.unlink()
        self.engine = ExecutionTruthfulnessEngine(ledger_path=str(self.ledger_file))

    def tearDown(self):
        if self.ledger_file.exists():
            self.ledger_file.unlink()

    def test_challenge_t_rejection_of_unsupported_completion(self):
        """Challenge T: Rejects agent claiming COMPLETED_VERIFIED without valid independent verification receipt."""
        tid = "task_chal_t"
        self.engine.record_evidence(tid, DetailedTaskState.CREATED)
        self.engine.transition_state(tid, DetailedTaskState.PLANNING, {"planned": True})
        self.engine.transition_state(tid, DetailedTaskState.NODE_SELECTION, {"node": "node_pca"})
        self.engine.transition_state(tid, DetailedTaskState.TASK_DISPATCHED, {"agent": "agent_coder"})
        self.engine.transition_state(tid, DetailedTaskState.EXECUTION_ACKNOWLEDGED, {"ack": True})
        self.engine.transition_state(tid, DetailedTaskState.RUNNING, {"pid": 12345}, process_id=12345)
        self.engine.transition_state(tid, DetailedTaskState.VERIFYING, {"verifying": True})

        # Attempt to claim COMPLETED_VERIFIED with false/missing verification receipt
        res_state = self.engine.transition_state(
            tid,
            DetailedTaskState.COMPLETED_VERIFIED,
            evidence={"output": "Claimed success without artifacts", "verification_receipt": {"verified": False}},
        )
        # Must be demoted to COMPLETED_UNVERIFIED
        self.assertEqual(res_state, DetailedTaskState.COMPLETED_UNVERIFIED)

    def test_challenge_u_false_background_execution_prevention(self):
        """Challenge U: Verifies that transitions without genuine evidence are strictly rejected."""
        tid = "task_chal_u"
        self.engine.record_evidence(tid, DetailedTaskState.CREATED)
        self.engine.transition_state(tid, DetailedTaskState.PLANNING, {})
        self.engine.transition_state(tid, DetailedTaskState.NODE_SELECTION, {})
        self.engine.transition_state(tid, DetailedTaskState.TASK_DISPATCHED, {})

        # Attempt to transition directly to RUNNING without EXECUTION_ACKNOWLEDGED
        with self.assertRaises(ValueError):
            self.engine.transition_state(tid, DetailedTaskState.RUNNING, {"pid": 9999})

        # Acknowledge execution
        self.engine.transition_state(tid, DetailedTaskState.EXECUTION_ACKNOWLEDGED, {"ack": True})

        # Attempt to transition to RUNNING without PID or heartbeat evidence
        with self.assertRaises(ValueError):
            self.engine.transition_state(tid, DetailedTaskState.RUNNING, {"notes": "no pid provided"})

    def test_challenge_p_and_q_interruption_and_recovery(self):
        """Challenges P & Q: Simulates stale heartbeat/interruption and recovers task cleanly."""
        tid = "task_chal_pq"
        self.engine.record_evidence(tid, DetailedTaskState.CREATED)
        self.engine.transition_state(tid, DetailedTaskState.PLANNING, {})
        self.engine.transition_state(tid, DetailedTaskState.NODE_SELECTION, {})
        self.engine.transition_state(tid, DetailedTaskState.TASK_DISPATCHED, {})
        self.engine.transition_state(tid, DetailedTaskState.EXECUTION_ACKNOWLEDGED, {})
        self.engine.transition_state(tid, DetailedTaskState.RUNNING, {"pid": 1111}, process_id=1111)

        # Simulate heartbeat timeout
        self.engine._last_heartbeat[tid] = 0.0
        stale = self.engine.detect_stale_tasks(timeout_sec=5.0)
        self.assertIn(tid, stale)
        self.assertEqual(self.engine.get_task_state(tid), DetailedTaskState.INTERRUPTED)

        # Recover task safely
        recovered_state = self.engine.transition_state(
            tid,
            DetailedTaskState.RECOVERING,
            {"action": "initiating_checkpoint_recovery"},
        )
        self.assertEqual(recovered_state, DetailedTaskState.RECOVERING)

        # Resume running with new PID
        resumed_state = self.engine.transition_state(
            tid,
            DetailedTaskState.RUNNING,
            {"pid": 2222, "resumed": True},
            process_id=2222,
        )
        self.assertEqual(resumed_state, DetailedTaskState.RUNNING)

    def test_credential_sanitization_in_evidence_ledger(self):
        """Verifies that secrets and API keys are automatically redacted in recorded evidence."""
        tid = "task_secret"
        record = self.engine.record_evidence(
            task_id=tid,
            state=DetailedTaskState.CREATED,
            details={"api_key": "AIzaSyD-1234567890abcdefghijklmnopqr", "token": "ghp_123456789012345678901234567890123456"},
        )
        evidence_list = self.engine.get_task_evidence(tid)
        self.assertGreater(len(evidence_list), 0)
        stored_details = evidence_list[0]["details"]
        self.assertNotIn("AIzaSyD-1234567890abcdefghijklmnopqr", str(stored_details))
        self.assertIn("[REDACTED]", str(stored_details))


if __name__ == "__main__":
    unittest.main()
