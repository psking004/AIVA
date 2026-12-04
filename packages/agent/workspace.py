"""AIVA - Isolated Task Workspace Manager.

Ensures every substantial task executes inside a dedicated, isolated workspace
directory containing instructions, relevant files, research, audit history,
downloads, and final deliverables. Prevents cross-task contamination.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("aiva.agent.workspace")


@dataclass
class TaskProgressSnapshot:
    task_id: str
    objective: str
    status: str  # QUEUED, RUNNING, PAUSED, INTERRUPTED, COMPLETED, FAILED, CANCELLED
    percent_complete: float
    current_step: int
    total_steps: int
    current_action: str
    artifacts_count: int
    last_heartbeat: float
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class TaskWorkspace:
    """Represents a dedicated filesystem workspace for an active or completed task."""

    def __init__(self, task_id: str, base_dir: Path):
        self.task_id = task_id
        self.root_dir = base_dir / task_id
        self.files_dir = self.root_dir / "files"
        self.research_dir = self.root_dir / "research"
        self.artifacts_dir = self.root_dir / "artifacts"
        self.downloads_dir = self.root_dir / "downloads"
        self.instructions_file = self.root_dir / "instructions.md"
        self.history_file = self.root_dir / "history.jsonl"
        self.progress_file = self.root_dir / "progress.json"
        self.manifest_file = self.root_dir / "manifest.json"

        self._ensure_directories()

    def _ensure_directories(self) -> None:
        """Creates the required isolated subdirectories."""
        for d in (self.root_dir, self.files_dir, self.research_dir, self.artifacts_dir, self.downloads_dir):
            d.mkdir(parents=True, exist_ok=True)

    def initialize(self, objective: str, instructions: Optional[str] = None, metadata: Optional[Dict[str, Any]] = None) -> None:
        """Writes initial task instructions and creates progress snapshot."""
        inst_content = (
            f"# Task Objective: {self.task_id}\n\n"
            f"**Objective:** {objective}\n"
            f"**Created At:** {time.strftime('%Y-%m-%d %H:%M:%S')}\n\n"
            f"## Instructions\n{instructions or objective}\n\n"
            f"## Initial Metadata\n```json\n{json.dumps(metadata or {}, indent=2)}\n```\n"
        )
        self.instructions_file.write_text(inst_content, encoding="utf-8")

        initial_progress = TaskProgressSnapshot(
            task_id=self.task_id,
            objective=objective,
            status="QUEUED",
            percent_complete=0.0,
            current_step=0,
            total_steps=1,
            current_action="Initialized workspace",
            artifacts_count=0,
            last_heartbeat=time.time(),
        )
        self.update_progress(initial_progress)
        self.log_history_entry("WORKSPACE_INITIALIZED", {"objective": objective, "path": str(self.root_dir)})

    def update_progress(self, progress: TaskProgressSnapshot) -> None:
        """Atomically updates progress.json for UI inspection and polling."""
        progress.last_heartbeat = time.time()
        tmp_file = self.root_dir / "progress.tmp"
        try:
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(progress.to_dict(), f, indent=2)
            if tmp_file.exists():
                tmp_file.replace(self.progress_file)
        except Exception as e:
            logger.warning(f"Failed to update progress for {self.task_id}: {e}")

    def get_progress(self) -> Optional[TaskProgressSnapshot]:
        """Reads the latest progress snapshot from disk."""
        if not self.progress_file.exists():
            return None
        try:
            with open(self.progress_file, "r", encoding="utf-8") as f:
                data = json.load(f)
                return TaskProgressSnapshot(**data)
        except Exception as e:
            logger.warning(f"Failed to read progress for {self.task_id}: {e}")
            return None

    def log_history_entry(self, event_type: str, details: Dict[str, Any]) -> None:
        """Appends an event entry to the task audit history log."""
        record = {
            "timestamp": time.time(),
            "iso_time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "event": event_type,
            "details": details,
        }
        with open(self.history_file, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")

    def save_file(self, filename: str, content: str, subdir: str = "files") -> Path:
        """Safely saves a file inside the task workspace."""
        target_dir = {
            "files": self.files_dir,
            "research": self.research_dir,
            "artifacts": self.artifacts_dir,
            "downloads": self.downloads_dir,
        }.get(subdir, self.files_dir)

        dest = target_dir / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")
        self.log_history_entry("FILE_SAVED", {"path": str(dest), "bytes": len(content.encode('utf-8'))})
        return dest

    def save_artifact(self, filename: str, content: str, artifact_type: str = "document") -> Path:
        """Saves a final or intermediate deliverable to artifacts/ and updates manifest."""
        dest = self.artifacts_dir / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8")

        manifest = self.get_manifest()
        manifest["artifacts"].append({
            "name": filename,
            "type": artifact_type,
            "path": str(dest),
            "size_bytes": dest.stat().st_size,
            "created_at": time.time(),
        })
        self._save_manifest(manifest)
        self.log_history_entry("ARTIFACT_PRODUCED", {"artifact": filename, "type": artifact_type})
        return dest

    def list_artifacts(self) -> List[Dict[str, Any]]:
        """Returns list of artifacts from manifest."""
        return self.get_manifest().get("artifacts", [])

    def get_manifest(self) -> Dict[str, Any]:
        """Reads or creates task manifest."""
        if self.manifest_file.exists():
            try:
                with open(self.manifest_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {"task_id": self.task_id, "created_at": time.time(), "artifacts": []}

    def _save_manifest(self, manifest: Dict[str, Any]) -> None:
        try:
            with open(self.manifest_file, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)
        except Exception as e:
            logger.warning(f"Failed to write manifest: {e}")

    def is_path_contained(self, path: Path | str) -> bool:
        """Verifies if the specified path resides strictly within this task's workspace."""
        try:
            resolved_target = Path(path).resolve()
            resolved_root = self.root_dir.resolve()
            return resolved_target == resolved_root or resolved_root in resolved_target.parents
        except Exception:
            return False


class WorkspaceManager:
    """Oversees all isolated task workspaces across the system."""

    def __init__(self, base_dir: Optional[str | Path] = None):
        if base_dir:
            self.base_dir = Path(base_dir).resolve()
        else:
            self.base_dir = Path("backend/data/workspaces").resolve()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def get_or_create_workspace(self, task_id: str, objective: str = "") -> TaskWorkspace:
        """Retrieves an existing workspace or initializes a new isolated workspace."""
        ws = TaskWorkspace(task_id, self.base_dir)
        if not ws.instructions_file.exists():
            ws.initialize(objective=objective)
        return ws

    def get_workspace(self, task_id: str) -> Optional[TaskWorkspace]:
        """Gets workspace if exists."""
        target = self.base_dir / task_id
        if target.exists() and target.is_dir():
            return TaskWorkspace(task_id, self.base_dir)
        return None

    def list_workspaces(self) -> List[Dict[str, Any]]:
        """Lists metadata for all active and completed task workspaces."""
        results = []
        for d in self.base_dir.iterdir():
            if d.is_dir():
                ws = TaskWorkspace(d.name, self.base_dir)
                prog = ws.get_progress()
                results.append({
                    "task_id": d.name,
                    "path": str(d),
                    "objective": prog.objective if prog else "",
                    "status": prog.status if prog else "UNKNOWN",
                    "percent_complete": prog.percent_complete if prog else 0.0,
                    "artifacts_count": len(ws.list_artifacts()),
                    "last_heartbeat": prog.last_heartbeat if prog else 0.0,
                })
        results.sort(key=lambda x: x["last_heartbeat"], reverse=True)
        return results
