"""AIVA Phase 4 - Cross-Node Memory Synchronization Engine.

Enables secure, delta-based synchronization of durable memory records across
PC-A, PC-B, and Android nodes while strictly enforcing privacy boundaries
(RESTRICTED memories never leave local node), tombstone-based deletion propagation,
and deterministic conflict resolution (explicit user preference always wins).
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Set

from packages.memory.models import MemoryCategory, MemoryRecord, PrivacyLevel
from packages.memory.storage import DurableMemoryStore

logger = logging.getLogger("CrossNodeMemorySync")


@dataclass
class MemoryTombstone:
    """Record of a deleted memory to prevent resurrection across nodes."""
    memory_id: str
    key: str
    category: str
    deleted_at: float = field(default_factory=time.time)
    origin_node: str = "local"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> MemoryTombstone:
        return cls(**data)


class CrossNodeMemorySynchronizer:
    """Synchronizes memory deltas across distributed nodes in the sovereign fabric."""

    def __init__(self, store: DurableMemoryStore, node_id: str = "PC-B"):
        self.store = store
        self.node_id = node_id
        self._lock = threading.Lock()
        self._tombstones: Dict[str, MemoryTombstone] = {}  # memory_id -> Tombstone
        self._node_sync_timestamps: Dict[str, float] = {}  # remote_node_id -> last_sync_time

    def record_deletion(self, memory_id: str, key: str, category: str = "explicit_preference") -> None:
        """Records a tombstone when a memory is forgotten or explicitly deleted."""
        with self._lock:
            ts = MemoryTombstone(
                memory_id=memory_id,
                key=key,
                category=category,
                deleted_at=time.time(),
                origin_node=self.node_id,
            )
            self._tombstones[memory_id] = ts
            logger.info(f"Recorded deletion tombstone for {memory_id} ({key})")

    def generate_delta_payload(
        self,
        target_node_id: str,
        since_timestamp: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Generates an outbound sync packet containing updated records and tombstones."""
        with self._lock:
            since = since_timestamp if since_timestamp is not None else self._node_sync_timestamps.get(target_node_id, 0.0)

            # 1. Collect updated memories
            records = self.store.query(include_stale=True)
            eligible_records = []
            for r in records:
                # Privacy rule: RESTRICTED memories NEVER leave the node!
                if r.privacy_level == PrivacyLevel.RESTRICTED:
                    continue
                # Delta filter
                if r.updated_at >= since:
                    eligible_records.append(r.to_dict())

            # 2. Collect tombstones
            eligible_tombstones = [
                ts.to_dict()
                for ts in self._tombstones.values()
                if ts.deleted_at >= since
            ]

            payload = {
                "source_node": self.node_id,
                "target_node": target_node_id,
                "sync_timestamp": time.time(),
                "records": eligible_records,
                "tombstones": eligible_tombstones,
            }
            return payload

    def apply_delta_payload(self, payload: Dict[str, Any]) -> Dict[str, int]:
        """Applies incoming memory records and tombstones from a remote node."""
        source_node = payload.get("source_node", "remote")
        records_data = payload.get("records", [])
        tombstones_data = payload.get("tombstones", [])
        sync_ts = payload.get("sync_timestamp", time.time())

        applied_count = 0
        ignored_count = 0
        deleted_count = 0

        with self._lock:
            # 1. Apply tombstones first
            for ts_dict in tombstones_data:
                try:
                    ts = MemoryTombstone.from_dict(ts_dict)
                    self._tombstones[ts.memory_id] = ts
                    if self.store.delete_memory(ts.memory_id):
                        deleted_count += 1
                        logger.info(f"Applied remote tombstone for {ts.memory_id}")
                except Exception as ex:
                    logger.warning(f"Failed to apply tombstone: {ex}")

            # 2. Apply records with conflict resolution
            for r_dict in records_data:
                try:
                    remote_record = MemoryRecord.from_dict(r_dict)

                    # Privacy safety check: remote node must not send us RESTRICTED
                    if remote_record.privacy_level == PrivacyLevel.RESTRICTED:
                        ignored_count += 1
                        continue

                    # Check tombstone
                    if remote_record.memory_id in self._tombstones:
                        ts = self._tombstones[remote_record.memory_id]
                        if ts.deleted_at >= remote_record.updated_at:
                            logger.info(f"Rejected resurrected memory {remote_record.memory_id} due to tombstone")
                            ignored_count += 1
                            continue

                    # Check existing local record
                    existing = self.store.get_memory(remote_record.memory_id)
                    if not existing:
                        existing = self.store.get_by_key(
                            remote_record.category,
                            remote_record.key,
                            remote_record.project_id,
                        )

                    if existing:
                        # Conflict Resolution Rules:
                        # A. Explicit user instruction beats inferred pattern
                        if existing.is_explicit and not remote_record.is_explicit:
                            logger.info(f"Ignored remote inferred memory: local explicit memory takes precedence")
                            ignored_count += 1
                            continue
                        if remote_record.is_explicit and not existing.is_explicit:
                            self.store.save_memory(remote_record)
                            applied_count += 1
                            continue

                        # B. Higher version wins
                        if remote_record.version > existing.version:
                            self.store.save_memory(remote_record)
                            applied_count += 1
                            continue
                        elif remote_record.version < existing.version:
                            ignored_count += 1
                            continue

                        # C. Timestamp tie-break (Last-Write-Wins)
                        if remote_record.updated_at > existing.updated_at:
                            self.store.save_memory(remote_record)
                            applied_count += 1
                        else:
                            ignored_count += 1
                    else:
                        self.store.save_memory(remote_record)
                        applied_count += 1

                except Exception as ex:
                    logger.error(f"Error applying sync record: {ex}")
                    ignored_count += 1

            self._node_sync_timestamps[source_node] = sync_ts

        return {
            "applied": applied_count,
            "deleted": deleted_count,
            "ignored": ignored_count,
        }

    def get_tombstones(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [ts.to_dict() for ts in self._tombstones.values()]
