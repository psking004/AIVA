"""AIVA Swarm Durable Checkpoint & Process Recovery Manager.

Implements Phase 5 specifications:
- Persists plan definition, subtask states, agent assignments, execution attempts,
  intermediate results, verification verdicts, and approval state to durable storage.
- Process restart and crash recovery.
- Idempotent resume without duplicate execution of completed subtasks.
- Sanitizes credentials and sensitive data before writing to disk (CredentialMasker).
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.agent.security import CredentialMasker
from packages.swarm.orchestrator.delegator import SubtaskExecutionOutcome
from packages.swarm.orchestrator.task_planner import (
    PlanStatus,
    SubtaskDefinition,
    SwarmExecutionPlan,
)
from packages.swarm.scheduler.dag_scheduler import (
    CancellationToken,
    SubtaskState,
    SwarmDAGScheduler,
    SwarmExecutionResult,
)

logger = logging.getLogger("SwarmCheckpointManager")


@dataclass
class SwarmDurableSnapshot:
    """Complete persistent state snapshot for a swarm execution plan."""
    plan_id: str
    objective: str
    plan_status: str
    requires_authorization: bool
    approval_token: Optional[str]
    created_at: float
    updated_at: float
    subtasks: List[Dict[str, Any]]
    subtask_states: Dict[str, str]  # subtask_id -> SubtaskState
    completed_subtask_ids: List[str]
    failed_subtask_ids: List[str]
    skipped_subtask_ids: List[str]
    subtask_outcomes: Dict[str, Dict[str, Any]]
    aggregated_outputs: Dict[str, Any]
    recovery_metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "objective": self.objective,
            "plan_status": self.plan_status,
            "requires_authorization": self.requires_authorization,
            "approval_token": self.approval_token,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "subtasks": self.subtasks,
            "subtask_states": self.subtask_states,
            "completed_subtask_ids": self.completed_subtask_ids,
            "failed_subtask_ids": self.failed_subtask_ids,
            "skipped_subtask_ids": self.skipped_subtask_ids,
            "subtask_outcomes": self.subtask_outcomes,
            "aggregated_outputs": self.aggregated_outputs,
            "recovery_metadata": self.recovery_metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> SwarmDurableSnapshot:
        return cls(**data)


class SwarmCheckpointManager:
    """Manages durable, crash-resilient disk persistence and idempotent resumption for swarm plans."""

    def __init__(self, storage_dir: Optional[str] = None):
        if storage_dir:
            self.storage_dir = Path(storage_dir)
        else:
            base_dir = Path(__file__).resolve().parent.parent.parent.parent
            self.storage_dir = base_dir / "backend" / "data" / "swarm_checkpoints"
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._in_memory_snapshots: Dict[str, SwarmDurableSnapshot] = {}

    def _get_checkpoint_path(self, plan_id: str) -> Path:
        # Sanitize plan_id to prevent directory traversal
        safe_id = "".join(c for c in plan_id if c.isalnum() or c in ("-", "_"))
        return self.storage_dir / f"{safe_id}.json"

    def _sanitize_data(self, data: Any) -> Any:
        """Recursively sanitizes credentials and raw secrets using CredentialMasker."""
        if isinstance(data, str):
            return CredentialMasker.sanitize(data)
        elif isinstance(data, dict):
            clean_dict = {}
            for k, v in data.items():
                if any(secret_term in k.lower() for secret_term in ("token", "secret", "password", "key", "auth")):
                    clean_dict[k] = "[MASKED_CREDENTIAL]"
                else:
                    clean_dict[k] = self._sanitize_data(v)
            return clean_dict
        elif isinstance(data, list):
            return [self._sanitize_data(item) for item in data]
        return data

    def save_checkpoint(
        self,
        plan: SwarmExecutionPlan,
        subtask_states: Dict[str, SubtaskState],
        outcomes: Dict[str, SubtaskExecutionOutcome],
        recovery_metadata: Optional[Dict[str, Any]] = None,
    ) -> SwarmDurableSnapshot:
        """Persists current swarm plan execution state atomically to disk."""
        now = time.time()
        states_str = {k: (v.value if hasattr(v, "value") else str(v)) for k, v in subtask_states.items()}

        completed = [s_id for s_id, st in states_str.items() if st == "COMPLETED"]
        failed = [s_id for s_id, st in states_str.items() if st == "FAILED"]
        skipped = [s_id for s_id, st in states_str.items() if st in ("SKIPPED", "CANCELLED")]

        serialized_outcomes = {k: self._sanitize_data(v.to_dict()) for k, v in outcomes.items()}
        aggregated = {k: self._sanitize_data(v.output) for k, v in outcomes.items() if v.success}

        snapshot = SwarmDurableSnapshot(
            plan_id=plan.plan_id,
            objective=plan.objective,
            plan_status=plan.status.value,
            requires_authorization=plan.requires_authorization,
            approval_token=plan.approval_token,
            created_at=plan.created_at,
            updated_at=now,
            subtasks=[self._sanitize_data(s.to_dict()) for s in plan.subtasks],
            subtask_states=states_str,
            completed_subtask_ids=completed,
            failed_subtask_ids=failed,
            skipped_subtask_ids=skipped,
            subtask_outcomes=serialized_outcomes,
            aggregated_outputs=aggregated,
            recovery_metadata=recovery_metadata or {},
        )

        with self._lock:
            self._in_memory_snapshots[plan.plan_id] = snapshot
            filepath = self._get_checkpoint_path(plan.plan_id)
            try:
                temp_path = filepath.with_suffix(".tmp")
                with open(temp_path, "w", encoding="utf-8") as f:
                    json.dump(snapshot.to_dict(), f, indent=2)
                # Atomic replace on Windows/Linux
                temp_path.replace(filepath)
                logger.info(f"Persisted durable checkpoint for plan [{plan.plan_id}] ({len(completed)} completed)")
            except Exception as e:
                logger.error(f"Failed to persist checkpoint for plan [{plan.plan_id}]: {e}")

        return snapshot

    def load_checkpoint(self, plan_id: str) -> Optional[SwarmDurableSnapshot]:
        """Loads a durable checkpoint from disk or memory."""
        with self._lock:
            if plan_id in self._in_memory_snapshots:
                return self._in_memory_snapshots[plan_id]

            filepath = self._get_checkpoint_path(plan_id)
            if not filepath.exists():
                return None

            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    data = json.load(f)
                snapshot = SwarmDurableSnapshot.from_dict(data)
                self._in_memory_snapshots[plan_id] = snapshot
                return snapshot
            except Exception as e:
                logger.error(f"Failed to load checkpoint file {filepath}: {e}")
                return None

    def list_checkpoints(self) -> List[Dict[str, Any]]:
        """Returns summary metadata for all available checkpoints on disk."""
        summaries = []
        with self._lock:
            for p in self.storage_dir.glob("*.json"):
                try:
                    with open(p, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    summaries.append({
                        "plan_id": data.get("plan_id"),
                        "objective": data.get("objective"),
                        "updated_at": data.get("updated_at"),
                        "completed_subtasks": len(data.get("completed_subtask_ids", [])),
                        "total_subtasks": len(data.get("subtasks", [])),
                        "plan_status": data.get("plan_status"),
                    })
                except Exception:
                    continue
        return summaries

    def resume_plan(
        self,
        plan_id: str,
        scheduler: SwarmDAGScheduler,
        retry_failed: bool = True,
        cancellation_token: Optional[CancellationToken] = None,
    ) -> SwarmExecutionResult:
        """Idempotently resumes an interrupted plan, skipping already completed subtasks."""
        snapshot = self.load_checkpoint(plan_id)
        if not snapshot:
            return SwarmExecutionResult(
                plan_id=plan_id,
                objective="Unknown",
                success=False,
                total_duration_seconds=0.0,
                error_summary=f"RESUME_FAILED: Checkpoint for plan '{plan_id}' not found.",
            )

        logger.info(
            f"Resuming plan [{plan_id}]: {len(snapshot.completed_subtask_ids)} already COMPLETED. "
            f"Retry failed={retry_failed}"
        )

        # Reconstruct SubtaskDefinitions
        subtasks: List[SubtaskDefinition] = []
        for st_data in snapshot.subtasks:
            st = SubtaskDefinition(
                subtask_id=st_data["subtask_id"],
                name=st_data.get("name", st_data["subtask_id"]),
                objective=st_data.get("objective", ""),
                required_capability=st_data.get("required_capability", "system_info"),
                action=st_data.get("action", "execute"),
                parameters=st_data.get("parameters", {}),
                dependencies=st_data.get("dependencies", []),
                priority=st_data.get("priority", 1),
                timeout_seconds=st_data.get("timeout_seconds", 30),
                node_affinity=st_data.get("node_affinity", "AUTO"),
                resource_locks=st_data.get("resource_locks", []),
            )
            subtasks.append(st)

        # Build reconstructed plan
        plan = SwarmExecutionPlan(
            plan_id=snapshot.plan_id,
            objective=snapshot.objective,
            subtasks=subtasks,
            status=PlanStatus.APPROVED,  # Rehydrated plans resume in APPROVED state
            approval_token=snapshot.approval_token,
            metadata={"resumed_from_checkpoint": True, "resumed_at": time.time()},
        )

        # Restore existing outcomes
        reconstructed_outcomes: Dict[str, SubtaskExecutionOutcome] = {}
        for s_id, o_data in snapshot.subtask_outcomes.items():
            reconstructed_outcomes[s_id] = SubtaskExecutionOutcome(
                ticket_id=o_data.get("ticket_id", f"rehydrated_{s_id}"),
                subtask_id=s_id,
                agent_id=o_data.get("agent_id", "REHYDRATED"),
                node_id=o_data.get("node_id", "REHYDRATED"),
                success=o_data.get("success", False),
                output=o_data.get("output"),
                evidence=o_data.get("evidence", {}),
                execution_time_seconds=o_data.get("execution_time_seconds", 0.0),
                attempts=o_data.get("attempts", 1),
                error=o_data.get("error"),
                verified=o_data.get("verified", False),
            )

        # Custom delegator execution filter that skips completed tasks (Idempotent Resume)
        original_delegator = scheduler.delegator
        old_override = original_delegator.executor_override
        executed_in_this_run: Set[str] = set()

        def resumption_executor(ticket) -> SubtaskExecutionOutcome:
            if ticket.subtask_id in snapshot.completed_subtask_ids:
                logger.info(f"Skipping already completed subtask [{ticket.subtask_id}] (Idempotent Resume)")
                return reconstructed_outcomes[ticket.subtask_id]

            # Execute fresh task
            executed_in_this_run.add(ticket.subtask_id)
            if old_override:
                return old_override(ticket)
            return original_delegator._execute_ticket(ticket)

        # Temporarily wire resumption executor
        original_delegator.executor_override = resumption_executor

        try:
            result = scheduler.execute_plan(
                plan=plan,
                cancellation_token=cancellation_token,
            )
            # Update and persist final checkpoint
            current_states = {
                s_id: (SubtaskState.COMPLETED if s_id in result.completed_subtasks else SubtaskState.FAILED)
                for s_id in [s.subtask_id for s in subtasks]
            }
            self.save_checkpoint(
                plan=plan,
                subtask_states=current_states,
                outcomes=result.subtask_outcomes,
                recovery_metadata={"resumption_successful": result.success, "freshly_executed": list(executed_in_this_run)},
            )
            return result
        finally:
            original_delegator.executor_override = old_override
