"""AIVA Swarm DAG Scheduler.

Executes decomposed SwarmExecutionPlans respecting topological dependencies,
bounded worker concurrency, resource contention locking, per-subtask timeouts,
failure isolation (skipping downstream dependents without killing independent branches),
cooperative cancellation tokens, and structured execution aggregation.
"""

from __future__ import annotations

import concurrent.futures
import logging
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set

from packages.swarm.orchestrator.delegator import (
    AgentDelegator,
    SubtaskExecutionOutcome,
    SubtaskTicket,
)
from packages.swarm.orchestrator.task_planner import (
    PlanStatus,
    SubtaskDefinition,
    SwarmExecutionPlan,
)

logger = logging.getLogger("SwarmDAGScheduler")


class SubtaskState(str, Enum):
    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"
    CANCELLED = "CANCELLED"


@dataclass
class SwarmExecutionResult:
    """Consolidated outcome of executing a complete SwarmExecutionPlan."""
    plan_id: str
    objective: str
    success: bool
    total_duration_seconds: float
    completed_subtasks: List[str] = field(default_factory=list)
    failed_subtasks: List[str] = field(default_factory=list)
    skipped_subtasks: List[str] = field(default_factory=list)
    subtask_outcomes: Dict[str, SubtaskExecutionOutcome] = field(default_factory=dict)
    error_summary: Optional[str] = None
    aggregated_outputs: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "objective": self.objective,
            "success": self.success,
            "total_duration_seconds": round(self.total_duration_seconds, 3),
            "completed_subtasks": self.completed_subtasks,
            "failed_subtasks": self.failed_subtasks,
            "skipped_subtasks": self.skipped_subtasks,
            "subtask_outcomes": {k: v.to_dict() for k, v in self.subtask_outcomes.items()},
            "error_summary": self.error_summary,
            "aggregated_outputs": self.aggregated_outputs,
        }


class CancellationToken:
    """Thread-safe cooperative cancellation token for execution runs."""

    def __init__(self) -> None:
        self._cancelled = threading.Event()
        self._reason: Optional[str] = None

    def cancel(self, reason: str = "Execution cancelled by user or coordinator") -> None:
        self._reason = reason
        self._cancelled.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled.is_set()

    @property
    def reason(self) -> Optional[str]:
        return self._reason


class SwarmDAGScheduler:
    """Schedules and executes SwarmExecutionPlan DAGs with concurrency bounds and safety locks."""

    def __init__(
        self,
        delegator: AgentDelegator,
        max_concurrency: int = 4,
        event_callback: Optional[Callable[[str, str, Dict[str, Any]], None]] = None,
    ) -> None:
        self.delegator = delegator
        self.max_concurrency = max(1, max_concurrency)
        self.event_callback = event_callback
        self._lock = threading.RLock()

    def _emit_event(self, event_type: str, subtask_id: str, data: Dict[str, Any]) -> None:
        if self.event_callback:
            try:
                self.event_callback(event_type, subtask_id, data)
            except Exception as e:
                logger.error(f"Event callback failed for {event_type}:{subtask_id}: {e}")

    def execute_plan(
        self,
        plan: SwarmExecutionPlan,
        cancellation_token: Optional[CancellationToken] = None,
        timeout_seconds: Optional[float] = None,
    ) -> SwarmExecutionResult:
        """Executes a SwarmExecutionPlan DAG respecting dependencies and concurrency limits."""
        start_time = time.time()
        overall_deadline = (start_time + timeout_seconds) if timeout_seconds else None
        token = cancellation_token or CancellationToken()

        if plan.status != PlanStatus.APPROVED:
            logger.warning(f"Plan {plan.plan_id} is not APPROVED (status={plan.status}). Execution aborted.")
            return SwarmExecutionResult(
                plan_id=plan.plan_id,
                objective=plan.objective,
                success=False,
                total_duration_seconds=0.0,
                error_summary=f"Plan is not APPROVED (current status: {plan.status.value})",
            )

        # Build subtask lookup and dependency tracking
        subtasks: Dict[str, SubtaskDefinition] = {s.subtask_id: s for s in plan.subtasks}
        states: Dict[str, SubtaskState] = {s_id: SubtaskState.PENDING for s_id in subtasks}
        outcomes: Dict[str, SubtaskExecutionOutcome] = {}
        active_locks: Set[str] = set()
        executed_subtasks: Set[str] = set()

        # Build dependents index (which subtasks depend on task X)
        dependents: Dict[str, List[str]] = {s_id: [] for s_id in subtasks}
        for s_id, s_def in subtasks.items():
            for dep in s_def.dependencies:
                if dep in dependents:
                    dependents[dep].append(s_id)

        # Thread pool for worker execution
        executor = concurrent.futures.ThreadPoolExecutor(
            max_workers=self.max_concurrency,
            thread_name_prefix=f"DAGWorker-{plan.plan_id[:8]}"
        )
        futures: Dict[concurrent.futures.Future, str] = {}

        try:
            while True:
                # 1. Check Cancellation & Overall Timeout
                if token.is_cancelled:
                    logger.warning(f"Plan {plan.plan_id} execution cancelled: {token.reason}")
                    with self._lock:
                        for s_id, st in states.items():
                            if st in (SubtaskState.PENDING, SubtaskState.READY):
                                states[s_id] = SubtaskState.CANCELLED
                                self._emit_event("SUBTASK_CANCELLED", s_id, {"reason": token.reason})
                    break

                if overall_deadline and time.time() > overall_deadline:
                    logger.warning(f"Plan {plan.plan_id} timed out ({timeout_seconds}s)")
                    token.cancel(f"Overall plan timeout exceeded ({timeout_seconds}s)")
                    with self._lock:
                        for s_id, st in states.items():
                            if st in (SubtaskState.PENDING, SubtaskState.READY):
                                states[s_id] = SubtaskState.CANCELLED
                                self._emit_event("SUBTASK_TIMED_OUT", s_id, {"timeout": timeout_seconds})
                    break

                # 2. Check for completed futures
                done_futures = [f for f in futures.keys() if f.done()]
                for f in done_futures:
                    subtask_id = futures.pop(f)
                    try:
                        outcome: SubtaskExecutionOutcome = f.result()
                    except Exception as e:
                        logger.error(f"Worker exception for subtask {subtask_id}: {e}")
                        outcome = SubtaskExecutionOutcome(
                            ticket_id=f"ticket-err-{subtask_id}",
                            subtask_id=subtask_id,
                            agent_id=subtasks[subtask_id].required_capability,
                            node_id="LOCAL",
                            success=False,
                            output=None,
                            error=f"Worker unexpected failure: {str(e)}",
                        )

                    outcomes[subtask_id] = outcome
                    # Release resource locks
                    with self._lock:
                        for lock_name in subtasks[subtask_id].resource_locks:
                            active_locks.discard(lock_name)

                        if outcome.success:
                            states[subtask_id] = SubtaskState.COMPLETED
                            self._emit_event("SUBTASK_COMPLETED", subtask_id, {"outcome": outcome.to_dict()})
                        else:
                            states[subtask_id] = SubtaskState.FAILED
                            self._emit_event("SUBTASK_FAILED", subtask_id, {"error": outcome.error})
                            # Isolate failure: mark downstream dependents as SKIPPED
                            self._skip_downstream(subtask_id, dependents, states, outcomes)

                # 3. Check if all tasks have reached a terminal state
                terminal_states = {
                    SubtaskState.COMPLETED,
                    SubtaskState.FAILED,
                    SubtaskState.SKIPPED,
                    SubtaskState.CANCELLED,
                }
                all_terminal = all(states[s_id] in terminal_states for s_id in subtasks)
                if all_terminal and len(futures) == 0:
                    break

                # 4. Find ready tasks that can be dispatched
                with self._lock:
                    ready_to_launch: List[str] = []
                    for s_id, st in states.items():
                        if st != SubtaskState.PENDING:
                            continue
                        s_def = subtasks[s_id]
                        # All dependencies must be COMPLETED
                        deps_satisfied = all(states.get(d) == SubtaskState.COMPLETED for d in s_def.dependencies)
                        if not deps_satisfied:
                            continue

                        # Check resource locks
                        has_lock_conflict = any(l in active_locks for l in s_def.resource_locks)
                        if has_lock_conflict:
                            continue

                        # Check concurrency capacity
                        if len(futures) + len(ready_to_launch) < self.max_concurrency:
                            ready_to_launch.append(s_id)
                            # Pre-claim locks
                            for l in s_def.resource_locks:
                                active_locks.add(l)

                    # Launch ready tasks
                    for s_id in ready_to_launch:
                        states[s_id] = SubtaskState.RUNNING
                        executed_subtasks.add(s_id)
                        s_def = subtasks[s_id]
                        self._emit_event("SUBTASK_STARTED", s_id, {"capability": s_def.required_capability})

                        # Collect parent outputs for context
                        parent_outputs = {
                            dep: outcomes[dep].output
                            for dep in s_def.dependencies
                            if dep in outcomes and outcomes[dep].success
                        }

                        future = executor.submit(self._run_subtask, plan.plan_id, s_def, parent_outputs)
                        futures[future] = s_id

                # Sleep briefly to avoid busy spinning
                time.sleep(0.02)

        finally:
            executor.shutdown(wait=True)

        total_duration = time.time() - start_time
        completed = [s_id for s_id, st in states.items() if st == SubtaskState.COMPLETED]
        failed = [s_id for s_id, st in states.items() if st == SubtaskState.FAILED]
        skipped = [s_id for s_id, st in states.items() if st in (SubtaskState.SKIPPED, SubtaskState.CANCELLED)]

        aggregated_outputs = {
            s_id: outcome.output for s_id, outcome in outcomes.items() if outcome.success
        }

        success = len(failed) == 0 and len(completed) > 0 and not token.is_cancelled
        error_summary = None
        if not success:
            errors = [f"{s_id}: {outcomes[s_id].error}" for s_id in failed if s_id in outcomes]
            if token.is_cancelled:
                errors.append(f"Cancellation: {token.reason}")
            error_summary = "; ".join(errors) if errors else "Plan failed or incomplete"

        logger.info(
            f"Plan {plan.plan_id} execution finished in {total_duration:.2f}s. "
            f"Success={success}. Completed={len(completed)}, Failed={len(failed)}, Skipped={len(skipped)}"
        )

        return SwarmExecutionResult(
            plan_id=plan.plan_id,
            objective=plan.objective,
            success=success,
            total_duration_seconds=total_duration,
            completed_subtasks=completed,
            failed_subtasks=failed,
            skipped_subtasks=skipped,
            subtask_outcomes=outcomes,
            error_summary=error_summary,
            aggregated_outputs=aggregated_outputs,
        )

    def _run_subtask(
        self,
        plan_id: str,
        subtask: SubtaskDefinition,
        context: Dict[str, Any],
    ) -> SubtaskExecutionOutcome:
        """Worker thread entry point for delegating and executing a subtask."""
        params = dict(subtask.parameters)
        if context:
            params["_dependency_context"] = context

        outcome = self.delegator.delegate_subtask(
            plan_id=plan_id,
            subtask=subtask,
            parameters=params,
        )
        return outcome

    def _skip_downstream(
        self,
        failed_subtask_id: str,
        dependents: Dict[str, List[str]],
        states: Dict[str, SubtaskState],
        outcomes: Dict[str, SubtaskExecutionOutcome],
    ) -> None:
        """Recursively marks all transitive dependents of a failed subtask as SKIPPED."""
        queue = list(dependents.get(failed_subtask_id, []))
        while queue:
            curr = queue.pop(0)
            if states.get(curr) in (SubtaskState.PENDING, SubtaskState.READY):
                states[curr] = SubtaskState.SKIPPED
                outcomes[curr] = SubtaskExecutionOutcome(
                    ticket_id=f"skipped-{curr}",
                    subtask_id=curr,
                    agent_id="SYSTEM",
                    node_id="NONE",
                    success=False,
                    output=None,
                    error=f"Dependency failed: upstream subtask '{failed_subtask_id}' failed",
                )
                self._emit_event(
                    "SUBTASK_SKIPPED",
                    curr,
                    {"reason": f"Upstream dependency '{failed_subtask_id}' failed"}
                )
                # Enqueue its dependents as well
                queue.extend(dependents.get(curr, []))
