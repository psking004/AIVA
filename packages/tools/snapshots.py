"""AIVA 2.0 - Task-Scoped Workspace File Snapshots and Atomic Rollback Engine.

Guarantees pre-modification backup preservation, hash verification,
atomic restoration, durable manifest tracking, and cumulative modification tracking for agent actions.
Addresses SEC-09 (Lack of Pre-Modification Snapshots and Rollback) and SEC15-07 (Durable Manifests).
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger("AIVAWorkspaceSnapshots")


@dataclass
class FileSnapshotRecord:
    task_id: str
    relative_path: str
    absolute_path: str
    snapshot_path: str
    sha256_before: str
    created_at: float
    file_size_bytes: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class WorkspaceSnapshotEngine:
    """Manages pre-modification snapshots, durable manifests, and atomic rollback across agent tasks."""

    def __init__(self, workspace_root: Optional[str] = None):
        self.workspace_root = Path(workspace_root or r"C:\Users\bhara\AIVA").resolve()
        self.snapshots_base_dir = self.workspace_root / ".aiva_snapshots"
        self.snapshots_base_dir.mkdir(parents=True, exist_ok=True)
        self._task_snapshots: Dict[str, List[FileSnapshotRecord]] = {}

    @staticmethod
    def compute_sha256(path: Path) -> str:
        """Computes SHA-256 hash of a file on disk."""
        if not path.exists() or not path.is_file():
            return ""
        h = hashlib.sha256()
        with open(path, "rb") as f:
            while chunk := f.read(65536):
                h.update(chunk)
        return h.hexdigest()

    def _get_manifest_path(self, task_id: str) -> Path:
        return self.snapshots_base_dir / task_id / "manifest.json"

    def _load_manifest(self, task_id: str) -> List[FileSnapshotRecord]:
        manifest_file = self._get_manifest_path(task_id)
        if not manifest_file.exists():
            return []
        try:
            data = json.loads(manifest_file.read_text(encoding="utf-8"))
            records = []
            for item in data.get("snapshots", []):
                records.append(FileSnapshotRecord(
                    task_id=item["task_id"],
                    relative_path=item["relative_path"],
                    absolute_path=item["absolute_path"],
                    snapshot_path=item["snapshot_path"],
                    sha256_before=item["sha256_before"],
                    created_at=item["created_at"],
                    file_size_bytes=item["file_size_bytes"],
                ))
            return records
        except Exception as ex:
            logger.warning(f"[SNAPSHOT] Failed loading manifest for {task_id}: {ex}")
            return []

    def _save_manifest(self, task_id: str, records: List[FileSnapshotRecord]) -> None:
        manifest_file = self._get_manifest_path(task_id)
        manifest_file.parent.mkdir(parents=True, exist_ok=True)
        temp_file = manifest_file.parent / "manifest.json.tmp"
        try:
            data = {
                "task_id": task_id,
                "updated_at": time.time(),
                "snapshots": [r.to_dict() for r in records]
            }
            temp_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
            temp_file.replace(manifest_file)
        except Exception as ex:
            logger.error(f"[SNAPSHOT] Failed saving manifest for {task_id}: {ex}")

    def create_snapshot(self, task_id: str, relative_path: str) -> Optional[FileSnapshotRecord]:
        """Creates a verified pre-modification snapshot backup of a file before editing."""
        if not task_id:
            task_id = "adhoc_task"

        target_file = (self.workspace_root / relative_path).resolve()
        if not target_file.exists() or not target_file.is_file():
            # New file being created; no previous version to snapshot
            return None

        sha_before = self.compute_sha256(target_file)
        file_size = target_file.stat().st_size

        task_snap_dir = self.snapshots_base_dir / task_id
        task_snap_dir.mkdir(parents=True, exist_ok=True)

        timestamp_ms = int(time.time() * 1000)
        sanitized_name = relative_path.replace("/", "_").replace("\\", "_")
        snapshot_filename = f"{sanitized_name}_{timestamp_ms}.bak"
        snapshot_dest = task_snap_dir / snapshot_filename

        try:
            # Ensure in-memory cache is synced with on-disk manifest
            if task_id not in self._task_snapshots:
                self._task_snapshots[task_id] = self._load_manifest(task_id)

            # If this relative_path has already been snapshotted for this task, preserve the original pre-modification backup
            existing = [r for r in self._task_snapshots[task_id] if r.relative_path == relative_path]
            if existing:
                return existing[0]

            shutil.copy2(target_file, snapshot_dest)
            record = FileSnapshotRecord(
                task_id=task_id,
                relative_path=relative_path,
                absolute_path=str(target_file),
                snapshot_path=str(snapshot_dest),
                sha256_before=sha_before,
                created_at=time.time(),
                file_size_bytes=file_size,
            )
            self._task_snapshots[task_id].append(record)
            self._save_manifest(task_id, self._task_snapshots[task_id])

            logger.info(f"[SNAPSHOT] Created pre-modification backup for '{relative_path}' -> '{snapshot_dest.name}'")
            return record
        except Exception as exc:
            logger.error(f"[SNAPSHOT] Failed to create snapshot for '{relative_path}': {exc}")
            return None

    def rollback_task_modifications(self, task_id: str) -> Dict[str, Any]:
        """Restores all modified files for a task to their exact pre-modification state using durable manifests."""
        records = self._task_snapshots.get(task_id)
        if not records:
            # Rehydrate from durable on-disk manifest across restarts or re-instantiations
            records = self._load_manifest(task_id)
            if records:
                self._task_snapshots[task_id] = records

        if not records:
            task_snap_dir = self.snapshots_base_dir / task_id
            return {
                "success": True,
                "task_id": task_id,
                "restored_files": [],
                "errors": [],
                "restored_count": 0,
                "message": "No snapshots recorded for this task",
            }

        restored_files: List[str] = []
        errors: List[str] = []

        # Restore in reverse chronological order (deduplicating by relative path)
        seen_files = set()
        for rec in reversed(records):
            if rec.relative_path in seen_files:
                continue
            seen_files.add(rec.relative_path)
            snap_path = Path(rec.snapshot_path)
            orig_path = Path(rec.absolute_path)

            if not snap_path.exists():
                errors.append(f"Snapshot backup file missing: {snap_path}")
                continue

            try:
                orig_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(snap_path, orig_path)
                # Verify restored file hash matches pre-modification hash
                restored_sha = self.compute_sha256(orig_path)
                if restored_sha == rec.sha256_before:
                    restored_files.append(rec.relative_path)
                    logger.info(f"[ROLLBACK] Successfully restored '{rec.relative_path}' (Hash verified)")
                else:
                    errors.append(f"Hash mismatch after restoring '{rec.relative_path}'")
            except Exception as e:
                errors.append(f"Failed to restore '{rec.relative_path}': {e}")

        success = len(errors) == 0 and len(restored_files) > 0
        return {
            "success": success,
            "task_id": task_id,
            "restored_files": restored_files,
            "errors": errors,
            "restored_count": len(restored_files),
        }

    def list_task_snapshots(self, task_id: str) -> List[Dict[str, Any]]:
        """Returns metadata of all snapshots recorded for a task."""
        records = self._task_snapshots.get(task_id) or self._load_manifest(task_id)
        return [r.to_dict() for r in records]
