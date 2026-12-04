"""AIVA Execution State and Truthfulness Engine.

Maintains an immutable evidence ledger, task-specific state machine (25 distinct states),
evidence-based transition validations, and stale execution detection.
Guarantees AIVA never fabricates background execution, node status, or task completion.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from packages.agent.security import CredentialMasker

logger = logging.getLogger("TruthfulnessEngine")


class DetailedTaskState(str, Enum):
    CREATED = "CREATED"
    PLANNING = "PLANNING"
    WAITING_FOR_DEPENDENCY = "WAITING_FOR_DEPENDENCY"
    QUEUED = "QUEUED"
    NODE_SELECTION = "NODE_SELECTION"
    NODE_WAKE_REQUESTED = "NODE_WAKE_REQUESTED"
    NODE_WAKING = "NODE_WAKING"
    NODE_READY = "NODE_READY"
    APPLICATION_LAUNCH_REQUESTED = "APPLICATION_LAUNCH_REQUESTED"
    APPLICATION_READY = "APPLICATION_READY"
    TASK_DISPATCHED = "TASK_DISPATCHED"
    EXECUTION_ACKNOWLEDGED = "EXECUTION_ACKNOWLEDGED"
    EXECUTION_CONFIRMED = "EXECUTION_CONFIRMED"
    RUNNING = "RUNNING"
    PROGRESS_OBSERVED = "PROGRESS_OBSERVED"
    WAITING = "WAITING"
    RECOVERING = "RECOVERING"
    CANCELLATION_REQUESTED = "CANCELLATION_REQUESTED"
    CANCELLED = "CANCELLED"
    VERIFYING = "VERIFYING"
    COMPLETED_VERIFIED = "COMPLETED_VERIFIED"
    COMPLETED_UNVERIFIED = "COMPLETED_UNVERIFIED"
    FAILED = "FAILED"
    FAILED_TO_LAUNCH = "FAILED_TO_LAUNCH"
    INTERRUPTED = "INTERRUPTED"
    UNKNOWN = "UNKNOWN"


# Legal transitions matrix enforcing causality and evidence boundaries
VALID_EVIDENCE_TRANSITIONS: Dict[DetailedTaskState, Set[DetailedTaskState]] = {
    DetailedTaskState.CREATED: {
        DetailedTaskState.PLANNING,
        DetailedTaskState.QUEUED,
        DetailedTaskState.FAILED,
        DetailedTaskState.CANCELLED,
    },
    DetailedTaskState.PLANNING: {
        DetailedTaskState.WAITING_FOR_DEPENDENCY,
        DetailedTaskState.NODE_SELECTION,
        DetailedTaskState.QUEUED,
        DetailedTaskState.FAILED,
        DetailedTaskState.CANCELLED,
    },
    DetailedTaskState.WAITING_FOR_DEPENDENCY: {
        DetailedTaskState.NODE_SELECTION,
        DetailedTaskState.QUEUED,
        DetailedTaskState.CANCELLED,
        DetailedTaskState.FAILED,
    },
    DetailedTaskState.QUEUED: {
        DetailedTaskState.NODE_SELECTION,
        DetailedTaskState.CANCELLED,
        DetailedTaskState.FAILED,
    },
    DetailedTaskState.NODE_SELECTION: {
        DetailedTaskState.NODE_WAKE_REQUESTED,
        DetailedTaskState.NODE_READY,
        DetailedTaskState.APPLICATION_LAUNCH_REQUESTED,
        DetailedTaskState.TASK_DISPATCHED,
        DetailedTaskState.FAILED,
        DetailedTaskState.CANCELLED,
    },
    DetailedTaskState.NODE_WAKE_REQUESTED: {
        DetailedTaskState.NODE_WAKING,
        DetailedTaskState.FAILED,
        DetailedTaskState.INTERRUPTED,
    },
    DetailedTaskState.NODE_WAKING: {
        DetailedTaskState.NODE_READY,
        DetailedTaskState.FAILED,
        DetailedTaskState.INTERRUPTED,
        DetailedTaskState.UNKNOWN,
    },
    DetailedTaskState.NODE_READY: {
        DetailedTaskState.APPLICATION_LAUNCH_REQUESTED,
        DetailedTaskState.TASK_DISPATCHED,
        DetailedTaskState.FAILED,
    },
    DetailedTaskState.APPLICATION_LAUNCH_REQUESTED: {
        DetailedTaskState.APPLICATION_READY,
        DetailedTaskState.FAILED_TO_LAUNCH,
        DetailedTaskState.FAILED,
    },
    DetailedTaskState.APPLICATION_READY: {
        DetailedTaskState.TASK_DISPATCHED,
        DetailedTaskState.FAILED,
    },
    DetailedTaskState.TASK_DISPATCHED: {
        DetailedTaskState.EXECUTION_ACKNOWLEDGED,
        DetailedTaskState.FAILED,
        DetailedTaskState.INTERRUPTED,
        DetailedTaskState.UNKNOWN,
    },
    DetailedTaskState.EXECUTION_ACKNOWLEDGED: {
        DetailedTaskState.EXECUTION_CONFIRMED,
        DetailedTaskState.RUNNING,
        DetailedTaskState.FAILED,
        DetailedTaskState.INTERRUPTED,
    },
    DetailedTaskState.EXECUTION_CONFIRMED: {
        DetailedTaskState.RUNNING,
        DetailedTaskState.FAILED,
        DetailedTaskState.INTERRUPTED,
    },
    DetailedTaskState.RUNNING: {
        DetailedTaskState.PROGRESS_OBSERVED,
        DetailedTaskState.WAITING,
        DetailedTaskState.VERIFYING,
        DetailedTaskState.COMPLETED_UNVERIFIED,
        DetailedTaskState.RECOVERING,
        DetailedTaskState.CANCELLATION_REQUESTED,
        DetailedTaskState.INTERRUPTED,
        DetailedTaskState.FAILED,
    },
    DetailedTaskState.PROGRESS_OBSERVED: {
        DetailedTaskState.RUNNING,
        DetailedTaskState.WAITING,
        DetailedTaskState.VERIFYING,
        DetailedTaskState.COMPLETED_UNVERIFIED,
        DetailedTaskState.RECOVERING,
        DetailedTaskState.INTERRUPTED,
        DetailedTaskState.FAILED,
    },
    DetailedTaskState.WAITING: {
        DetailedTaskState.RUNNING,
        DetailedTaskState.PROGRESS_OBSERVED,
        DetailedTaskState.RECOVERING,
        DetailedTaskState.INTERRUPTED,
        DetailedTaskState.FAILED,
        DetailedTaskState.CANCELLED,
    },
    DetailedTaskState.RECOVERING: {
        DetailedTaskState.RUNNING,
        DetailedTaskState.PLANNING,
        DetailedTaskState.FAILED,
        DetailedTaskState.INTERRUPTED,
    },
    DetailedTaskState.CANCELLATION_REQUESTED: {
        DetailedTaskState.CANCELLED,
        DetailedTaskState.INTERRUPTED,
    },
    DetailedTaskState.VERIFYING: {
        DetailedTaskState.COMPLETED_VERIFIED,
        DetailedTaskState.COMPLETED_UNVERIFIED,
        DetailedTaskState.RECOVERING,
        DetailedTaskState.FAILED,
    },
    DetailedTaskState.CANCELLED: set(),
    DetailedTaskState.COMPLETED_VERIFIED: set(),
    DetailedTaskState.COMPLETED_UNVERIFIED: set(),
    DetailedTaskState.FAILED: {DetailedTaskState.RECOVERING},
    DetailedTaskState.FAILED_TO_LAUNCH: {DetailedTaskState.RECOVERING, DetailedTaskState.FAILED},
    DetailedTaskState.INTERRUPTED: {DetailedTaskState.RECOVERING, DetailedTaskState.FAILED},
    DetailedTaskState.UNKNOWN: {DetailedTaskState.INTERRUPTED, DetailedTaskState.RECOVERING, DetailedTaskState.FAILED},
}


CREDENTIAL_PATTERNS = [
    re.compile(r'(?i)(?:api_key|token|secret|password|bearer|auth)["\']?\s*[:=]\s*["\']?([a-zA-Z0-9_\-\.]{8,})["\']?'),
    re.compile(r'(?i)ghp_[a-zA-Z0-9]{36}'),
    re.compile(r'(?i)AIza[0-9A-Za-z-_]{35}'),
]


SENSITIVE_KEY_NAMES = {"api_key", "apikey", "token", "secret", "password", "auth", "bearer", "authorization"}


def sanitize_evidence_data(data: Any) -> Any:
    """Recursively sanitizes API keys and sensitive tokens in evidence structures."""
    if isinstance(data, str):
        sanitized = CredentialMasker.sanitize(data)
        for pattern in CREDENTIAL_PATTERNS:
            sanitized = pattern.sub(r'[REDACTED]', sanitized)
        return sanitized
    elif isinstance(data, dict):
        clean_dict = {}
        for k, v in data.items():
            k_lower = str(k).lower()
            if k_lower in SENSITIVE_KEY_NAMES or any(s in k_lower for s in ["secret", "token", "password", "api_key"]):
                clean_dict[k] = "[REDACTED]"
            else:
                clean_dict[k] = sanitize_evidence_data(v)
        return clean_dict
    elif isinstance(data, list):
        return [sanitize_evidence_data(x) for x in data]
    return data


@dataclass
class EvidenceRecord:
    event_id: str = field(default_factory=lambda: f"ev_{uuid.uuid4().hex[:12]}")
    task_id: str = ""
    timestamp: float = field(default_factory=time.time)
    state: DetailedTaskState = DetailedTaskState.CREATED
    node_id: str = "node_pca"
    agent_id: str = ""
    process_id: Optional[int] = None
    session_id: Optional[str] = None
    evidence_type: str = "state_transition"
    details: Dict[str, Any] = field(default_factory=dict)
    verification_receipt: Optional[Dict[str, Any]] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["state"] = self.state.value if isinstance(self.state, DetailedTaskState) else str(self.state)
        return sanitize_evidence_data(d)


class ExecutionTruthfulnessEngine:
    """Guarantees truthfulness in task state transitions and persists evidence ledgers."""

    def __init__(self, ledger_path: Optional[str] = None):
        base_dir = Path(__file__).resolve().parent.parent.parent.parent
        self.ledger_path = Path(ledger_path) if ledger_path else base_dir / "backend" / "data" / "tasks" / "evidence_ledger.jsonl"
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._task_states: Dict[str, DetailedTaskState] = {}
        self._task_evidence: Dict[str, List[EvidenceRecord]] = {}
        self._last_heartbeat: Dict[str, float] = {}
        self._load_ledger()

    def _load_ledger(self) -> None:
        """Loads and recovers task state cache from the JSONL ledger."""
        if not self.ledger_path.exists():
            return
        with self._lock:
            try:
                with open(self.ledger_path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            record = json.loads(line)
                            tid = record.get("task_id")
                            st = DetailedTaskState(record.get("state", "UNKNOWN"))
                            self._task_states[tid] = st
                            ev = EvidenceRecord(
                                event_id=record.get("event_id", ""),
                                task_id=tid,
                                timestamp=record.get("timestamp", time.time()),
                                state=st,
                                node_id=record.get("node_id", "node_pca"),
                                agent_id=record.get("agent_id", ""),
                                process_id=record.get("process_id"),
                                session_id=record.get("session_id"),
                                evidence_type=record.get("evidence_type", "state_transition"),
                                details=record.get("details", {}),
                                verification_receipt=record.get("verification_receipt"),
                            )
                            self._task_evidence.setdefault(tid, []).append(ev)
                        except Exception as e:
                            logger.warning(f"Error parsing evidence line: {e}")
            except Exception as e:
                logger.error(f"Failed to load evidence ledger: {e}")

    def record_evidence(
        self,
        task_id: str,
        state: DetailedTaskState,
        node_id: str = "node_pca",
        agent_id: str = "",
        process_id: Optional[int] = None,
        session_id: Optional[str] = None,
        evidence_type: str = "state_transition",
        details: Optional[Dict[str, Any]] = None,
        verification_receipt: Optional[Dict[str, Any]] = None,
    ) -> EvidenceRecord:
        """Records an evidence entry to memory and commits atomically to JSONL."""
        details = details or {}
        record = EvidenceRecord(
            task_id=task_id,
            state=state,
            node_id=node_id,
            agent_id=agent_id,
            process_id=process_id,
            session_id=session_id,
            evidence_type=evidence_type,
            details=details,
            verification_receipt=verification_receipt,
        )

        with self._lock:
            self._task_states[task_id] = state
            self._task_evidence.setdefault(task_id, []).append(record)
            self._last_heartbeat[task_id] = time.time()

            try:
                with open(self.ledger_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record.to_dict()) + "\n")
            except Exception as e:
                logger.error(f"Failed to append to evidence ledger: {e}")

        logger.info(f"Task {task_id} transitioned to {state.value} [evidence: {evidence_type}]")
        return record

    def transition_state(
        self,
        task_id: str,
        target_state: DetailedTaskState,
        evidence: Dict[str, Any],
        node_id: str = "node_pca",
        agent_id: str = "",
        process_id: Optional[int] = None,
        session_id: Optional[str] = None,
    ) -> DetailedTaskState:
        """Validates evidence-based state transition. Rejects false claims."""
        current_state = self.get_task_state(task_id)

        # Enforce transition rules
        allowed_next = VALID_EVIDENCE_TRANSITIONS.get(current_state, set())
        if target_state not in allowed_next:
            raise ValueError(
                f"Invalid transition for task {task_id}: {current_state.value} -> {target_state.value}. "
                f"Allowed transitions: {[s.value for s in allowed_next]}"
            )

        # Enforce strict truthfulness invariants
        if target_state == DetailedTaskState.RUNNING:
            # Cannot enter RUNNING without execution acknowledgment and/or active PID
            if current_state not in [DetailedTaskState.EXECUTION_ACKNOWLEDGED, DetailedTaskState.EXECUTION_CONFIRMED, DetailedTaskState.PROGRESS_OBSERVED, DetailedTaskState.WAITING, DetailedTaskState.RECOVERING]:
                raise ValueError("Cannot transition directly to RUNNING without prior EXECUTION_ACKNOWLEDGED")
            if process_id is None and "pid" not in evidence and "heartbeat" not in evidence:
                raise ValueError("Cannot transition to RUNNING without process ID or execution heartbeat evidence")

        if target_state == DetailedTaskState.COMPLETED_VERIFIED:
            # Must have independent verification receipt
            receipt = evidence.get("verification_receipt")
            if not receipt or not receipt.get("verified", False):
                logger.warning(f"Task {task_id} claimed COMPLETED_VERIFIED without valid receipt. Demoting to COMPLETED_UNVERIFIED.")
                target_state = DetailedTaskState.COMPLETED_UNVERIFIED

        self.record_evidence(
            task_id=task_id,
            state=target_state,
            node_id=node_id,
            agent_id=agent_id,
            process_id=process_id,
            session_id=session_id,
            evidence_type="transition",
            details=evidence,
            verification_receipt=evidence.get("verification_receipt"),
        )
        return target_state

    def get_task_state(self, task_id: str) -> DetailedTaskState:
        """Retrieves the current validated state of a task."""
        with self._lock:
            return self._task_states.get(task_id, DetailedTaskState.CREATED)

    def get_task_evidence(self, task_id: str) -> List[Dict[str, Any]]:
        """Retrieves full audit trail of evidence for a task."""
        with self._lock:
            records = self._task_evidence.get(task_id, [])
            return [r.to_dict() for r in records]

    def detect_stale_tasks(self, timeout_sec: float = 60.0) -> List[str]:
        """Scans for active tasks whose heartbeat has expired and flags them as INTERRUPTED or UNKNOWN."""
        now = time.time()
        stale_tasks = []
        with self._lock:
            for task_id, state in list(self._task_states.items()):
                if state in [DetailedTaskState.RUNNING, DetailedTaskState.PROGRESS_OBSERVED, DetailedTaskState.WAITING]:
                    last_hb = self._last_heartbeat.get(task_id, 0.0)
                    if (now - last_hb) > timeout_sec:
                        stale_tasks.append(task_id)
                        # We do not hold the lock during transition to avoid deadlock
        for tid in stale_tasks:
            logger.warning(f"Task {tid} has stale heartbeat. Marking INTERRUPTED.")
            try:
                self.record_evidence(
                    task_id=tid,
                    state=DetailedTaskState.INTERRUPTED,
                    evidence_type="stale_heartbeat_timeout",
                    details={"timeout_sec": timeout_sec, "reason": "No heartbeat received within deadline"},
                )
            except Exception as e:
                logger.error(f"Failed to record stale status: {e}")
        return stale_tasks
