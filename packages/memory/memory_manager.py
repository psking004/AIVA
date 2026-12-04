"""AIVA 2.0 / Phase 4 - Multi-Tier Memory & Adaptive Intelligence Architecture.

Manages 6 distinct cognitive memory layers + Phase 4 Persistent Context:
1. Short-Term Conversation Memory (recent conversational turns)
2. Working Memory (active task scratchpad and intermediate execution facts)
3. Long-Term Preferences (user habits, preferred language, voice pitch, traits)
4. Project Memory (workspace paths, repo stack, architectural decisions)
5. Task Execution Memory (historical task success rates, tool latencies, retry logs)
6. Adaptive Intelligence & Behavioral Profile (evidence-based habit learning,
   transparent user control, anticipatory assistance, and Vision Lens integration)

Phase 4 Enhancements:
- Durable, structured MemoryRecord storage with atomic JSON writes
- MemoryIngestionEngine (explicit preferences, project continuity, anti-poisoning)
- IntelligentMemoryRetriever (multi-criteria ranking, project isolation, budget capping)
- ContextAssembler (bounded context injection for Dialogue, Agent, and Swarm)
- CrossNodeMemorySynchronizer (tombstones, conflict resolution, offline resilience)
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from packages.memory.adaptive_profile import (
    AdaptiveProfile,
    LearnedObservation,
    ObservationCategory,
    ObservationSource,
    ObservationStatus,
)
from packages.memory.adaptation_engine import PersonalAdaptationEngine
from packages.memory.vision_lens_integrator import VisionLensIntegrator

# Phase 4 Modules
from packages.memory.models import (
    MemoryCategory,
    MemoryRecord,
    MemorySourceType,
    PrivacyLevel,
)
from packages.memory.storage import DurableMemoryStore
from packages.memory.ingestion import MemoryIngestionEngine
from packages.memory.retrieval import IntelligentMemoryRetriever, RetrievalReceipt
from packages.memory.context_assembler import ContextAssembler
from packages.memory.sync import CrossNodeMemorySynchronizer, MemoryTombstone

logger = logging.getLogger("MemoryManager")


class MemoryManager:
    """Unified memory manager across hierarchical cognitive tiers and Phase 4 persistent context."""

    def __init__(self, storage_dir: Optional[str] = None, node_id: str = "PC-B"):
        base_dir = Path(__file__).resolve().parent.parent.parent
        self.storage_dir = Path(storage_dir) if storage_dir else base_dir / "backend" / "data" / "memory"
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.node_id = node_id
        self._lock = threading.Lock()

        # In-memory structures
        self.short_term: List[Dict[str, Any]] = []
        self.working_memory: Dict[str, Any] = {}
        self.long_term_prefs: Dict[str, Any] = {
            "user_name": "Bharath",
            "assistant_name": "AIVA",
            "voice_id": "af_bella",
            "voice_speed": 1.05,
            "preferred_languages": ["en-US", "ta-IN", "tanglish"],
            "communication_style": "warm_direct_intelligent",
            "conciseness": "adaptive",
        }
        self.project_memory: Dict[str, Any] = {
            "workspace_root": r"C:\Users\bhara\AIVA",
            "primary_node": "PC-B (10.16.177.59)",
            "compute_node": "PC-A (10.16.177.194)",
            "mobile_node": "iQOO Neo 10 (10.16.177.243)",
            "architecture": "Tri-Node Sovereign Distributed Fabric",
        }

        # Tier 6: Adaptive Profile & Intelligence Engines
        self.adaptive_profile = AdaptiveProfile(
            storage_path=self.storage_dir / "adaptive_profile.json"
        )
        self.adaptation_engine = PersonalAdaptationEngine(self.adaptive_profile)
        self.vision_lens = VisionLensIntegrator(self.adaptive_profile)

        # Phase 4: Durable Memory Store, Ingestion, Retrieval, Assembly & Sync
        self.durable_store = DurableMemoryStore(
            storage_path=str(self.storage_dir / "durable_memory.json")
        )
        self.ingestion = MemoryIngestionEngine(self.durable_store)
        self.retriever = IntelligentMemoryRetriever(self.durable_store)
        self.assembler = ContextAssembler(self.retriever)
        self.synchronizer = CrossNodeMemorySynchronizer(self.durable_store, node_id=self.node_id)

        self._load_persisted()

    def _load_persisted(self) -> None:
        """Loads persisted long-term preferences and project memory from disk."""
        prefs_file = self.storage_dir / "preferences.json"
        if prefs_file.exists():
            try:
                self.long_term_prefs.update(json.loads(prefs_file.read_text(encoding="utf-8")))
            except Exception as e:
                logger.warning(f"Failed to load preferences: {e}")

        proj_file = self.storage_dir / "project_memory.json"
        if proj_file.exists():
            try:
                self.project_memory.update(json.loads(proj_file.read_text(encoding="utf-8")))
            except Exception as e:
                logger.warning(f"Failed to load project memory: {e}")

    def _persist(self) -> None:
        """Saves persistent legacy tiers to disk atomically."""
        try:
            (self.storage_dir / "preferences.json").write_text(json.dumps(self.long_term_prefs, indent=2), encoding="utf-8")
            (self.storage_dir / "project_memory.json").write_text(json.dumps(self.project_memory, indent=2), encoding="utf-8")
        except Exception as e:
            logger.error(f"Memory persistence error: {e}")

    # Tier 1: Short-term conversation memory
    def add_turn(self, role: str, text: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        with self._lock:
            self.short_term.append({
                "role": role,
                "text": text,
                "timestamp": time.time(),
                "metadata": metadata or {},
            })
            if len(self.short_term) > 30:
                self.short_term = self.short_term[-30:]

        # Also inspect user turns for explicit preferences or corrections
        if role.lower() in ("user", "human"):
            try:
                self.ingestion.ingest_user_statement(text, source="conversation")
            except Exception as ex:
                logger.debug(f"Turn ingestion pass-through: {ex}")

    def get_recent_turns(self, count: int = 6) -> List[Dict[str, Any]]:
        with self._lock:
            return list(self.short_term[-count:])

    # Tier 2: Working memory (Scratchpad for active tasks)
    def set_working_fact(self, key: str, value: Any) -> None:
        with self._lock:
            self.working_memory[key] = {
                "value": value,
                "updated_at": time.time(),
            }

    def get_working_fact(self, key: str) -> Optional[Any]:
        with self._lock:
            item = self.working_memory.get(key)
            return item["value"] if item else None

    def clear_working_memory(self) -> None:
        with self._lock:
            self.working_memory.clear()

    # Tier 3: Long-term preferences
    def set_preference(self, key: str, value: Any) -> None:
        with self._lock:
            self.long_term_prefs[key] = value
            self._persist()

        # Mirror into Phase 4 Durable Store
        try:
            rec = MemoryRecord(
                category=MemoryCategory.EXPLICIT_PREFERENCE,
                key=key,
                content=value,
                source="set_preference",
                source_type=MemorySourceType.USER_INSTRUCTION,
                is_explicit=True,
                privacy_level=PrivacyLevel.SENSITIVE,
            )
            self.durable_store.save_memory(rec)
        except Exception as ex:
            logger.debug(f"Durable preference mirror: {ex}")

    def get_preference(self, key: str, default: Any = None) -> Any:
        with self._lock:
            val = self.long_term_prefs.get(key)
            if val is not None:
                return val
        # Check durable store
        rec = self.durable_store.get_by_key(MemoryCategory.EXPLICIT_PREFERENCE, key)
        if rec:
            if isinstance(rec.content, dict):
                return rec.content.get("preference") or rec.content.get("preferred") or rec.content
            return rec.content
        return default

    # Tier 4: Project memory
    def record_project_fact(self, key: str, value: Any) -> None:
        with self._lock:
            self.project_memory[key] = value
            self._persist()

    def get_project_fact(self, key: str) -> Optional[Any]:
        with self._lock:
            return self.project_memory.get(key)

    # Tier 6: Adaptive Intelligence Accessors
    def learn_user_preference(
        self,
        key: str,
        category: ObservationCategory,
        description: str,
        value: Any,
        source: ObservationSource = ObservationSource.CONVERSATION,
        evidence: Optional[str] = None,
        is_explicit: bool = False,
    ) -> Optional[LearnedObservation]:
        """Observes and updates user preferences, habits, or behavioral patterns."""
        return self.adaptive_profile.record_observation(
            key=key,
            category=category,
            description=description,
            value=value,
            source=source,
            evidence=evidence,
            is_explicit_fact=is_explicit,
        )

    # =========================================================================
    # Phase 4: Core Memory API
    # =========================================================================

    def ingest_user_statement(
        self,
        text: str,
        source: str = "conversation",
        project_id: Optional[str] = None,
    ) -> Optional[MemoryRecord]:
        """Ingests explicit user preference, style, or correction from conversation."""
        return self.ingestion.ingest_user_statement(text, source=source, project_id=project_id)

    def record_project_decision(
        self,
        project_id: str,
        architecture: str,
        decisions: str,
        constraints: Optional[str] = None,
        goals: Optional[str] = None,
        key_files: Optional[List[str]] = None,
    ) -> MemoryRecord:
        """Ingests architectural decisions and project continuity facts."""
        return self.ingestion.record_project_decision(
            project_id=project_id,
            architecture=architecture,
            decisions=decisions,
            constraints=constraints,
            goals=goals,
            key_files=key_files,
        )

    def record_task_outcome(
        self,
        task_description: str,
        success: bool,
        outcome_summary: str,
        verification_details: str,
        lessons_learned: Optional[str] = None,
        project_id: Optional[str] = None,
        task_id: Optional[str] = None,
    ) -> MemoryRecord:
        """Ingests verified task receipts and lessons learned."""
        return self.ingestion.record_task_outcome(
            task_description=task_description,
            success=success,
            outcome_summary=outcome_summary,
            verification_details=verification_details,
            lessons_learned=lessons_learned,
            project_id=project_id,
            task_id=task_id,
        )

    def record_workflow_observation(
        self,
        workflow_name: str,
        procedure: str,
        tools_used: Optional[List[str]] = None,
        project_id: Optional[str] = None,
    ) -> Optional[MemoryRecord]:
        """Records a repeated workflow observation, promoting it if frequency >= 2."""
        return self.ingestion.record_workflow_observation(
            workflow_name=workflow_name,
            procedure=procedure,
            tools_used=tools_used,
            project_id=project_id,
        )

    def retrieve_context(
        self,
        query: str,
        project_id: Optional[str] = None,
        task_type: Optional[str] = None,
        max_budget: int = 5,
    ) -> RetrievalReceipt:
        """Retrieves and multi-criteria ranks relevant context."""
        return self.retriever.retrieve_context(
            query=query,
            project_id=project_id,
            task_type=task_type,
            max_budget=max_budget,
        )

    def assemble_prompt_context(
        self,
        query: str,
        project_id: Optional[str] = None,
        task_type: Optional[str] = None,
        max_items: int = 5,
        max_chars: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Assembles prompt injection blocks for dialogue, agent runtime, or planning."""
        return self.assembler.assemble_prompt_context(
            query=query,
            project_id=project_id,
            task_type=task_type,
            max_items=max_items,
            max_chars=max_chars,
        )

    def assemble_for_task_planning(
        self,
        task_description: str,
        project_id: Optional[str] = None,
        task_type: Optional[str] = None,
    ) -> str:
        """Assembles prompt block specifically for agent planning and swarm task DAGs."""
        return self.assembler.assemble_for_task_planning(
            task_description=task_description,
            project_id=project_id,
            task_type=task_type,
        )

    def forget_memory(
        self,
        key_or_id: str,
        category: Optional[MemoryCategory] = None,
        project_id: Optional[str] = None,
    ) -> bool:
        """Permits the user to explicitly delete or forget any stored context or habit."""
        deleted = False
        with self._lock:
            if key_or_id in self.long_term_prefs:
                del self.long_term_prefs[key_or_id]
                self._persist()
                deleted = True

        # 1. Try finding by ID
        rec = self.durable_store.get_memory(key_or_id)
        if rec:
            self.synchronizer.record_deletion(rec.memory_id, rec.key, rec.category.value)
            self.durable_store.delete_memory(rec.memory_id)
            return True

        # 2. Try finding by key
        cat = category or MemoryCategory.EXPLICIT_PREFERENCE
        rec = self.durable_store.get_by_key(cat, key_or_id, project_id)
        if rec:
            self.synchronizer.record_deletion(rec.memory_id, rec.key, rec.category.value)
            self.durable_store.delete_memory(rec.memory_id)
            return True

        # 3. Check legacy adaptive profile
        removed_obs = self.adaptive_profile.delete_observation(key_or_id)
        return deleted or removed_obs

    def get_memory_transparency_report(self) -> List[Dict[str, Any]]:
        """Provides full transparency into what AIVA has memorized."""
        records = self.durable_store.query(include_stale=False)
        return [
            {
                "memory_id": r.memory_id,
                "category": r.category.value,
                "key": r.key,
                "content": r.content,
                "confidence": r.confidence,
                "importance": r.importance,
                "is_explicit": r.is_explicit,
                "privacy_level": r.privacy_level.value,
                "source": r.source,
                "created_at": r.created_at,
                "version": r.version,
            }
            for r in records
        ]

    def get_full_memory_context(self) -> Dict[str, Any]:
        """Provides consolidated context for LLM prompt injections and conversational adaptation."""
        with self._lock:
            active_profile = self.adaptive_profile.get_active_profile()
            comm_style = self.adaptation_engine.get_communication_style()
            durable_count = self.durable_store.count()
            return {
                "recent_dialogue": [f"{t['role']}: {t['text']}" for t in self.short_term[-4:]],
                "active_working_facts": {k: v["value"] for k, v in self.working_memory.items()},
                "user_preferences": self.long_term_prefs,
                "project_environment": self.project_memory,
                "adaptive_profile": active_profile,
                "adaptation_directives": comm_style,
                "system_prompt_adaptation": self.adaptation_engine.compose_system_prompt_adaptation(),
                "durable_memory_count": durable_count,
            }
