"""AIVA - Long-Running Task Supervisor & Background Worker.

Provides daemonized background task execution, thread-safe cancellation,
live progress tracking (persisted to workspace/progress.json), failure recovery,
and artifact delivery across application restarts.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from packages.agent.durable_task_manager import DurableTask, DurableTaskManager
from packages.agent.runtime import AgentExecutionSummary, AgentProgressUpdate, UnifiedAgentRuntime
from packages.agent.tool_registry import CancellationToken
from packages.agent.workspace import TaskProgressSnapshot, TaskWorkspace, WorkspaceManager

logger = logging.getLogger("aiva.agent.long_running")


class BackgroundTaskSupervisor:
    """Manages asynchronous long-running task threads, checkpointing, and live progress."""

    def __init__(
        self,
        runtime: UnifiedAgentRuntime,
        workspace_manager: Optional[WorkspaceManager] = None,
        task_manager: Optional[DurableTaskManager] = None,
    ):
        self.runtime = runtime
        self.workspace_manager = workspace_manager or WorkspaceManager()
        self.task_manager = task_manager or runtime.task_manager

        self._lock = threading.RLock()
        self._threads: Dict[str, threading.Thread] = {}
        self._cancel_tokens: Dict[str, CancellationToken] = {}
        self._summaries: Dict[str, AgentExecutionSummary] = {}
        self._progress_listeners: Dict[str, List[Callable[[AgentProgressUpdate], None]]] = {}

    def submit_task(
        self,
        objective: str,
        on_progress: Optional[Callable[[AgentProgressUpdate], None]] = None,
        on_completed: Optional[Callable[[AgentExecutionSummary], None]] = None,
        approval_callback: Optional[Callable[[str, Dict[str, Any]], bool]] = None,
    ) -> str:
        """Launches a task in a dedicated background worker thread."""
        # 1. Create durable task
        task = self.task_manager.create_task(user_objective=objective)
        task_id = task.task_id

        # 2. Initialize workspace
        ws = self.workspace_manager.get_or_create_workspace(task_id=task_id, objective=objective)

        cancel_token = CancellationToken()
        with self._lock:
            self._cancel_tokens[task_id] = cancel_token
            if on_progress:
                self._progress_listeners.setdefault(task_id, []).append(on_progress)

        # 3. Spawn background thread
        thread = threading.Thread(
            target=self._worker_run,
            args=(task_id, objective, ws, cancel_token, on_completed, approval_callback),
            daemon=True,
            name=f"Worker-{task_id}",
        )
        with self._lock:
            self._threads[task_id] = thread
        thread.start()

        logger.info(f"[SUPERVISOR] Spawned background thread for task {task_id}: '{objective[:60]}'")
        return task_id

    def resume_task_background(
        self,
        task_id: str,
        on_progress: Optional[Callable[[AgentProgressUpdate], None]] = None,
        on_completed: Optional[Callable[[AgentExecutionSummary], None]] = None,
        approval_callback: Optional[Callable[[str, Dict[str, Any]], bool]] = None,
    ) -> bool:
        """Resumes an existing interrupted task in the background."""
        task = self.task_manager.get_task(task_id)
        if not task:
            return False

        ws = self.workspace_manager.get_or_create_workspace(task_id=task_id, objective=task.user_objective)
        cancel_token = CancellationToken()

        with self._lock:
            if task_id in self._threads and self._threads[task_id].is_alive():
                logger.warning(f"Task {task_id} is already actively running.")
                return False

            self._cancel_tokens[task_id] = cancel_token
            if on_progress:
                self._progress_listeners.setdefault(task_id, []).append(on_progress)

        thread = threading.Thread(
            target=self._worker_resume,
            args=(task_id, ws, cancel_token, on_completed, approval_callback),
            daemon=True,
            name=f"WorkerResume-{task_id}",
        )
        with self._lock:
            self._threads[task_id] = thread
        thread.start()

        logger.info(f"[SUPERVISOR] Resumed background thread for task {task_id}")
        return True

    def cancel_task(self, task_id: str) -> bool:
        """Cooperatively signals cancellation to a running task."""
        with self._lock:
            token = self._cancel_tokens.get(task_id)
            if token:
                token.cancel()
                ws = self.workspace_manager.get_workspace(task_id)
                if ws:
                    prog = ws.get_progress()
                    if prog:
                        prog.status = "CANCELLED"
                        prog.current_action = "Cancelled by user"
                        ws.update_progress(prog)
                self.runtime.cancel_task(task_id)
                logger.info(f"[SUPERVISOR] Cancelled task {task_id}")
                return True
        return False

    def get_task_status(self, task_id: str) -> Dict[str, Any]:
        """Queries live task status from workspace progress and execution memory."""
        ws = self.workspace_manager.get_workspace(task_id)
        prog = ws.get_progress() if ws else None
        with self._lock:
            is_active = task_id in self._threads and self._threads[task_id].is_alive()
            summary = self._summaries.get(task_id)

        return {
            "task_id": task_id,
            "is_active_thread": is_active,
            "status": prog.status if prog else ("COMPLETED" if summary else "UNKNOWN"),
            "percent_complete": prog.percent_complete if prog else (100.0 if summary and summary.success else 0.0),
            "current_step": prog.current_step if prog else 0,
            "total_steps": prog.total_steps if prog else 0,
            "current_action": prog.current_action if prog else "",
            "artifacts_count": prog.artifacts_count if prog else (len(summary.artifacts) if summary else 0),
            "error": prog.error if prog else (summary.error if summary else None),
            "has_summary": summary is not None,
        }

    def get_summary(self, task_id: str) -> Optional[AgentExecutionSummary]:
        with self._lock:
            return self._summaries.get(task_id)

    # =========================================================================
    # INTERNAL WORKER THREADS
    # =========================================================================

    def _worker_run(
        self,
        task_id: str,
        objective: str,
        ws: TaskWorkspace,
        cancel_token: CancellationToken,
        on_completed: Optional[Callable[[AgentExecutionSummary], None]],
        approval_callback: Optional[Callable[[str, Dict[str, Any]], bool]],
    ) -> None:
        def _prog_hook(upd: AgentProgressUpdate):
            pct = round((upd.step_index / max(1, upd.total_steps)) * 100, 1)
            prog_snap = TaskProgressSnapshot(
                task_id=task_id,
                objective=objective,
                status="RUNNING",
                percent_complete=pct,
                current_step=upd.step_index,
                total_steps=upd.total_steps,
                current_action=upd.message,
                artifacts_count=len(ws.list_artifacts()),
                last_heartbeat=time.time(),
            )
            ws.update_progress(prog_snap)
            ws.log_history_entry("PROGRESS_UPDATE", {"phase": upd.phase, "step": upd.step_index, "msg": upd.message})

            # Notify external listeners
            with self._lock:
                listeners = list(self._progress_listeners.get(task_id, []))
            for cb in listeners:
                try:
                    cb(upd)
                except Exception:
                    pass

        try:
            summary = self.runtime.run_objective(
                natural_language_objective=objective,
                on_progress=_prog_hook,
                approval_callback=approval_callback,
            )
        except Exception as exc:
            summary = AgentExecutionSummary(
                task_id=task_id,
                objective=objective,
                success=False,
                status="FAILED",
                steps_total=0,
                steps_completed=0,
                artifacts=[],
                spoken_summary=f"Task failed unexpectedly: {exc}",
                detailed_report=str(exc),
                duration_ms=0.0,
                trace=[],
                error=str(exc),
            )

        with self._lock:
            self._summaries[task_id] = summary

        # Final progress update
        final_snap = TaskProgressSnapshot(
            task_id=task_id,
            objective=objective,
            status=summary.status,
            percent_complete=100.0 if summary.success else 50.0,
            current_step=summary.steps_completed,
            total_steps=summary.steps_total,
            current_action="Finished execution",
            artifacts_count=len(summary.artifacts),
            last_heartbeat=time.time(),
            error=summary.error,
        )
        ws.update_progress(final_snap)
        ws.log_history_entry("TASK_COMPLETED", {"status": summary.status, "success": summary.success})

        if on_completed:
            try:
                on_completed(summary)
            except Exception as e:
                logger.warning(f"Error in on_completed callback: {e}")

    def _worker_resume(
        self,
        task_id: str,
        ws: TaskWorkspace,
        cancel_token: CancellationToken,
        on_completed: Optional[Callable[[AgentExecutionSummary], None]],
        approval_callback: Optional[Callable[[str, Dict[str, Any]], bool]],
    ) -> None:
        def _prog_hook(upd: AgentProgressUpdate):
            pct = round((upd.step_index / max(1, upd.total_steps)) * 100, 1)
            prog_snap = TaskProgressSnapshot(
                task_id=task_id,
                objective=ws.get_progress().objective if ws.get_progress() else "Resumed task",
                status="RUNNING",
                percent_complete=pct,
                current_step=upd.step_index,
                total_steps=upd.total_steps,
                current_action=upd.message,
                artifacts_count=len(ws.list_artifacts()),
                last_heartbeat=time.time(),
            )
            ws.update_progress(prog_snap)

        try:
            summary = self.runtime.resume_task(
                task_id=task_id,
                on_progress=_prog_hook,
                approval_callback=approval_callback,
            )
        except Exception as exc:
            summary = AgentExecutionSummary(
                task_id=task_id,
                objective="Resumed task",
                success=False,
                status="FAILED",
                steps_total=0,
                steps_completed=0,
                artifacts=[],
                spoken_summary=f"Resume failed: {exc}",
                detailed_report=str(exc),
                duration_ms=0.0,
                trace=[],
                error=str(exc),
            )

        with self._lock:
            self._summaries[task_id] = summary

        if on_completed:
            try:
                on_completed(summary)
            except Exception:
                pass
