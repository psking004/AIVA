"""AIVA Phase 4 - Durable Memory Storage Engine.

Provides persistent, atomic, thread-safe JSON storage, indexing, versioning,
provenance preservation, and expiration for memory records.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from packages.memory.models import MemoryCategory, MemoryRecord

logger = logging.getLogger("DurableMemoryStore")


class DurableMemoryStore:
    """Thread-safe persistent storage engine for AIVA Phase 4 memories."""

    def __init__(self, storage_path: Optional[str] = None):
        base_dir = Path(__file__).resolve().parent.parent.parent
        self.file_path = Path(storage_path) if storage_path else base_dir / "backend" / "data" / "memory" / "durable_memory.json"
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._records: Dict[str, MemoryRecord] = {}  # memory_id -> record
        self._load()

    def _load(self) -> None:
        """Loads existing memories from disk."""
        if not self.file_path.exists():
            return
        with self._lock:
            try:
                with open(self.file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for item in data.get("memories", []):
                        try:
                            record = MemoryRecord.from_dict(item)
                            self._records[record.memory_id] = record
                        except Exception as ex:
                            logger.warning(f"Skipping malformed memory record: {ex}")
            except Exception as e:
                logger.error(f"Failed to load memory store: {e}")

    def _persist(self) -> None:
        """Atomically saves memory cache to disk."""
        tmp_path = self.file_path.with_suffix(".tmp")
        try:
            payload = {
                "version": 4,
                "updated_at": time.time(),
                "count": len(self._records),
                "memories": [r.to_dict() for r in self._records.values()],
            }
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            tmp_path.replace(self.file_path)
        except Exception as e:
            logger.error(f"Failed to persist memory store: {e}")
            if tmp_path.exists():
                tmp_path.unlink()

    def save_memory(self, record: MemoryRecord) -> MemoryRecord:
        """Validates, deduplicates, and saves a memory record."""
        record.validate()
        record.sanitize()

        with self._lock:
            # Check for existing record with same key, category, and project
            existing = self._find_existing_unlocked(record.category, record.key, record.project_id)
            if existing:
                # Version increment and provenance tracking
                record.version = existing.version + 1
                record.memory_id = existing.memory_id
                record.created_at = existing.created_at
                record.updated_at = time.time()
                record.correction_history = list(existing.correction_history)
                record.correction_history.append({
                    "version": existing.version,
                    "previous_content": existing.content,
                    "previous_confidence": existing.confidence,
                    "updated_at": time.time(),
                    "source": record.source,
                })
                self._records[record.memory_id] = record
                logger.info(f"Updated memory {record.memory_id} [v{record.version}] for '{record.key}'")
            else:
                record.created_at = time.time()
                record.updated_at = time.time()
                self._records[record.memory_id] = record
                logger.info(f"Created new memory {record.memory_id} for '{record.key}'")

            self._persist()
            return record

    def _find_existing_unlocked(
        self,
        category: MemoryCategory,
        key: str,
        project_id: Optional[str] = None,
    ) -> Optional[MemoryRecord]:
        for r in self._records.values():
            if r.category == category and r.key.lower() == key.lower():
                if project_id is None or r.project_id == project_id:
                    return r
        return None

    def get_memory(self, memory_id: str) -> Optional[MemoryRecord]:
        with self._lock:
            r = self._records.get(memory_id)
            if r:
                r.last_accessed = time.time()
            return r

    def get_by_key(
        self,
        category: MemoryCategory,
        key: str,
        project_id: Optional[str] = None,
    ) -> Optional[MemoryRecord]:
        with self._lock:
            r = self._find_existing_unlocked(category, key, project_id)
            if r:
                r.last_accessed = time.time()
            return r

    def delete_memory(self, memory_id: str) -> bool:
        """Deletes a memory record permanently across store."""
        with self._lock:
            if memory_id in self._records:
                del self._records[memory_id]
                self._persist()
                logger.info(f"Deleted memory {memory_id}")
                return True
            return False

    def delete_by_key(self, category: MemoryCategory, key: str, project_id: Optional[str] = None) -> bool:
        with self._lock:
            r = self._find_existing_unlocked(category, key, project_id)
            if r:
                del self._records[r.memory_id]
                self._persist()
                logger.info(f"Deleted memory '{key}' ({r.memory_id})")
                return True
            return False

    def query(
        self,
        category: Optional[MemoryCategory] = None,
        project_id: Optional[str] = None,
        include_stale: bool = False,
    ) -> List[MemoryRecord]:
        """Queries stored memories filtered by category, project, and staleness."""
        now = time.time()
        results = []
        with self._lock:
            for r in self._records.values():
                if category and r.category != category:
                    continue
                if project_id and r.project_id and r.project_id != project_id:
                    continue
                if not include_stale:
                    if r.is_stale:
                        continue
                    if r.expiry and r.expiry < now:
                        continue
                results.append(r)
        return results

    def expire_stale_memories(self) -> int:
        """Marks expired memories as stale."""
        now = time.time()
        count = 0
        with self._lock:
            for r in self._records.values():
                if r.expiry and r.expiry < now and not r.is_stale:
                    r.is_stale = True
                    count += 1
            if count > 0:
                self._persist()
        return count

    def count(self) -> int:
        with self._lock:
            return len(self._records)
