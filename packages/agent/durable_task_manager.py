"""AIVA Durable Task Manager.

Provides persistent, restart-safe task tracking with granular step-level checkpointing,
enabling tasks to survive application restarts and resume without repeating completed work.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("DurableTaskManager")


@dataclass
class TaskStep:
    step_id: str
    description: str
    tool_id: str
    tool_args: Dict[str, Any] = field(default_factory=dict)
    status: str = "PENDING"  # PENDING, RUNNING, COMPLETED, FAILED, SKIPPED
    result: Optional[Any] = None
    observation: Optional[str] = None
    error: Optional[str] = None
    started_at: Optional[float] = None
    completed_at: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> TaskStep:
        return cls(**data)


@dataclass
class DurableTask:
    task_id: str
    user_objective: str
    status: str = "RECEIVED"  # RECEIVED, PLANNING, EXECUTING, VERIFYING, COMPLETED, FAILED, INTERRUPTED
    steps: List[TaskStep] = field(default_factory=list)
    current_step_index: int = 0
    artifacts: List[str] = field(default_factory=list)
    recovery_state: Dict[str, Any] = field(default_factory=dict)
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    error: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def completed_steps(self) -> List[TaskStep]:
        return [s for s in self.steps if s.status == "COMPLETED"]

    @property
    def pending_steps(self) -> List[TaskStep]:
        return [s for s in self.steps if s.status in ("PENDING", "RUNNING", "FAILED")]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "user_objective": self.user_objective,
            "status": self.status,
            "steps": [s.to_dict() for s in self.steps],
            "current_step_index": self.current_step_index,
            "artifacts": self.artifacts,
            "recovery_state": self.recovery_state,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "error": self.error,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> DurableTask:
        d = dict(data)
        raw_steps = d.pop("steps", [])
        steps = [TaskStep.from_dict(s) if isinstance(s, dict) else s for s in raw_steps]
        return cls(steps=steps, **d)


class DurableTaskManager:
    """Manages persistent task state and recovery across restarts."""

    def __init__(self, storage_dir: Optional[str] = None):
        base_dir = Path(__file__).resolve().parent.parent.parent
        self.storage_dir = Path(storage_dir) if storage_dir else base_dir / "backend" / "data" / "tasks"
        self.checkpoints_dir = self.storage_dir / "checkpoints"
        self.ledger_file = self.storage_dir / "durable_tasks.jsonl"

        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.checkpoints_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._tasks: Dict[str, DurableTask] = {}
        self._load_all()

    def _load_all(self) -> None:
        """Loads all existing tasks from checkpoint snapshots and ledger."""
        with self._lock:
            # 1. Load from checkpoint files first (most recent state snapshots)
            if self.checkpoints_dir.exists():
                for cp in self.checkpoints_dir.glob("*.json"):
                    try:
                        with open(cp, "r", encoding="utf-8") as f:
                            data = json.load(f)
                            task = DurableTask.from_dict(data)
                            self._tasks[task.task_id] = task
                    except Exception as e:
                        logger.warning(f"Failed to load checkpoint {cp}: {e}")

            # 2. Replay ledger if not in checkpoints
            if self.ledger_file.exists():
                try:
                    with open(self.ledger_file, "r", encoding="utf-8") as f:
                        for line in f:
                            line = line.strip()
                            if not line:
                                continue
                            try:
                                data = json.loads(line)
                                task_id = data.get("task_id")
                                if task_id and task_id not in self._tasks:
                                    self._tasks[task_id] = DurableTask.from_dict(data)
                            except Exception:
                                pass
                except Exception as e:
                    logger.warning(f"Failed to read durable ledger: {e}")

    def create_task(self, user_objective: str, metadata: Optional[Dict[str, Any]] = None) -> DurableTask:
        """Creates and persists a new durable task."""
        task_id = f"task_{uuid.uuid4().hex[:12]}"
        now = time.time()
        task = DurableTask(
            task_id=task_id,
            user_objective=user_objective,
            status="RECEIVED",
            created_at=now,
            updated_at=now,
            metadata=metadata or {},
        )
        self.save_task(task)
        logger.info(f"Created durable task {task_id}: {user_objective[:60]}")
        return task

    def save_task(self, task: DurableTask) -> None:
        """Persists task snapshot to checkpoint file and appends to ledger."""
        task.updated_at = time.time()
        data = task.to_dict()

        with self._lock:
            self._tasks[task.task_id] = task

            # 1. Write atomic checkpoint snapshot
            cp_file = self.checkpoints_dir / f"{task.task_id}.json"
            tmp_file = self.checkpoints_dir / f"{task.task_id}.tmp"
            try:
                with open(tmp_file, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                if tmp_file.exists():
                    tmp_file.replace(cp_file)
            except Exception as e:
                logger.error(f"Failed to write task checkpoint: {e}")

            # 2. Append state to JSONL ledger
            try:
                with open(self.ledger_file, "a", encoding="utf-8") as f:
                    f.write(json.dumps(data) + "\n")
            except Exception as e:
                logger.error(f"Failed to append to task ledger: {e}")

    def get_task(self, task_id: str) -> Optional[DurableTask]:
        with self._lock:
            return self._tasks.get(task_id)

    def list_tasks(self, limit: int = 50) -> List[DurableTask]:
        with self._lock:
            tasks = list(self._tasks.values())
            tasks.sort(key=lambda t: t.created_at, reverse=True)
            return tasks[:limit]

    def checkpoint_step_start(self, task_id: str, step_index: int) -> Optional[DurableTask]:
        """Records that a specific step is now running."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or step_index >= len(task.steps):
                return None
            step = task.steps[step_index]
            step.status = "RUNNING"
            step.started_at = time.time()
            task.current_step_index = step_index
            task.status = "EXECUTING"

        self.save_task(task)
        return task

    def checkpoint_step_result(
        self,
        task_id: str,
        step_index: int,
        success: bool,
        result: Any = None,
        observation: str = "",
        error: Optional[str] = None,
        artifacts: Optional[List[str]] = None,
    ) -> Optional[DurableTask]:
        """Records completed execution of a step with verified output."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task or step_index >= len(task.steps):
                return None
            step = task.steps[step_index]
            step.status = "COMPLETED" if success else "FAILED"
            step.result = result
            step.observation = observation
            step.error = error
            step.completed_at = time.time()

            if artifacts:
                for art in artifacts:
                    if art not in task.artifacts:
                        task.artifacts.append(art)

        self.save_task(task)
        return task

    def resume_task(self, task_id: str) -> Optional[DurableTask]:
        """Resumes an interrupted or incomplete task from the first unfinished step."""
        with self._lock:
            task = self._tasks.get(task_id)
            if not task:
                return None

            # Find the first step that is not COMPLETED
            resume_idx = 0
            for idx, s in enumerate(task.steps):
                if s.status != "COMPLETED":
                    resume_idx = idx
                    break
            else:
                resume_idx = len(task.steps)

            task.current_step_index = resume_idx
            task.status = "EXECUTING" if resume_idx < len(task.steps) else "COMPLETED"
            task.recovery_state["resumed_at"] = time.time()
            task.recovery_state["resumed_from_step"] = resume_idx

        self.save_task(task)
        logger.info(f"Resumed task {task_id} from step index {resume_idx} ({len(task.completed_steps)} already completed)")
        return task

