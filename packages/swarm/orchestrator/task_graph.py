"""AIVA Swarm Task Graph Architecture.

Implements a DAG-based, dependency-aware execution graph for multi-agent tasks,
concurrency management, resource contention checks, and contradiction detection.
"""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger("TaskDependencyGraph")


class GraphNodeStatus(str, Enum):
    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    SKIPPED = "SKIPPED"


@dataclass
class TaskGraphNode:
    task_id: str = field(default_factory=lambda: f"node_{uuid.uuid4().hex[:10]}")
    name: str = ""
    objective: str = ""
    assigned_agent: str = "agent_strategic_planner"
    assigned_node: str = "node_pca"
    required_tools: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    status: GraphNodeStatus = GraphNodeStatus.PENDING
    priority: int = 1  # higher = more urgent
    resource_locks: List[str] = field(default_factory=list)  # e.g., file paths being modified
    output: Any = None
    evidence: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    started_at: Optional[float] = None
    completed_at: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "name": self.name,
            "objective": self.objective,
            "assigned_agent": self.assigned_agent,
            "assigned_node": self.assigned_node,
            "required_tools": self.required_tools,
            "dependencies": self.dependencies,
            "status": self.status.value,
            "priority": self.priority,
            "resource_locks": self.resource_locks,
            "output": self.output,
            "evidence": self.evidence,
            "error": self.error,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }


class TaskDependencyGraph:
    """Directed Acyclic Graph (DAG) for managing multi-agent subtask execution."""

    def __init__(self, root_task_id: str):
        self.root_task_id = root_task_id
        self._nodes: Dict[str, TaskGraphNode] = {}

    def add_node(self, node: TaskGraphNode) -> None:
        """Adds a task node into the dependency graph."""
        self._nodes[node.task_id] = node

    def get_node(self, task_id: str) -> Optional[TaskGraphNode]:
        return self._nodes.get(task_id)

    def get_ready_nodes(self) -> List[TaskGraphNode]:
        """Returns nodes whose dependencies have all COMPLETED and which are ready to execute."""
        ready = []
        for node in self._nodes.values():
            if node.status == GraphNodeStatus.PENDING:
                deps_met = True
                for dep_id in node.dependencies:
                    dep = self._nodes.get(dep_id)
                    if not dep or dep.status != GraphNodeStatus.COMPLETED:
                        deps_met = False
                        break
                if deps_met:
                    ready.append(node)
        # Sort by priority descending
        ready.sort(key=lambda n: n.priority, reverse=True)
        return ready

    def has_resource_conflict(self, candidate: TaskGraphNode, currently_running: List[TaskGraphNode]) -> bool:
        """Detects if candidate task tries to write to resource locks currently held by active tasks."""
        cand_locks = set(candidate.resource_locks)
        for running in currently_running:
            run_locks = set(running.resource_locks)
            if cand_locks.intersection(run_locks):
                logger.warning(
                    f"Resource conflict detected between candidate {candidate.task_id} and running {running.task_id} on {cand_locks.intersection(run_locks)}"
                )
                return True
        return False

    def mark_running(self, task_id: str) -> None:
        node = self._nodes.get(task_id)
        if node:
            node.status = GraphNodeStatus.RUNNING
            node.started_at = time.time()

    def mark_completed(self, task_id: str, output: Any, evidence: Optional[Dict[str, Any]] = None) -> None:
        node = self._nodes.get(task_id)
        if node:
            node.status = GraphNodeStatus.COMPLETED
            node.output = output
            node.evidence = evidence or {}
            node.completed_at = time.time()

    def mark_failed(self, task_id: str, error: str) -> None:
        node = self._nodes.get(task_id)
        if node:
            node.status = GraphNodeStatus.FAILED
            node.error = error
            node.completed_at = time.time()
            # Cascade skip dependents
            self._skip_dependents(task_id)

    def _skip_dependents(self, failed_task_id: str) -> None:
        for node in self._nodes.values():
            if failed_task_id in node.dependencies and node.status == GraphNodeStatus.PENDING:
                node.status = GraphNodeStatus.SKIPPED
                node.error = f"Dependency {failed_task_id} failed"
                self._skip_dependents(node.task_id)

    def detect_contradictions(self) -> List[Dict[str, Any]]:
        """Analyzes outputs of completed nodes to detect contradictory findings."""
        contradictions = []
        completed = [n for n in self._nodes.values() if n.status == GraphNodeStatus.COMPLETED]

        for i in range(len(completed)):
            for j in range(i + 1, len(completed)):
                n1, n2 = completed[i], completed[j]
                out1 = str(n1.output).lower()
                out2 = str(n2.output).lower()

                # Contradiction pattern: one reports passed/success, another reports failed/failure on same subject
                if ("passed" in out1 or "success" in out1) and ("failed" in out2 or "failure" in out2):
                    contradictions.append({
                        "node_1": n1.task_id,
                        "agent_1": n1.assigned_agent,
                        "node_2": n2.task_id,
                        "agent_2": n2.assigned_agent,
                        "nature": "Status polarity discrepancy (Success vs Failure)",
                        "snippet_1": str(n1.output)[:120],
                        "snippet_2": str(n2.output)[:120],
                    })
        return contradictions

    def is_finished(self) -> bool:
        """Returns True if all nodes are in terminal state (COMPLETED, FAILED, SKIPPED)."""
        return all(n.status in [GraphNodeStatus.COMPLETED, GraphNodeStatus.FAILED, GraphNodeStatus.SKIPPED] for n in self._nodes.values())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "root_task_id": self.root_task_id,
            "total_nodes": len(self._nodes),
            "completed": sum(1 for n in self._nodes.values() if n.status == GraphNodeStatus.COMPLETED),
            "failed": sum(1 for n in self._nodes.values() if n.status == GraphNodeStatus.FAILED),
            "skipped": sum(1 for n in self._nodes.values() if n.status == GraphNodeStatus.SKIPPED),
            "nodes": [n.to_dict() for n in self._nodes.values()],
        }
