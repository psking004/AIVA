"""AIVA Phase 4 - Intelligent Contextual Memory Retrieval Engine.

Implements multi-criteria ranking (relevance, recency, confidence, importance),
strict project boundary isolation, context budget capping, generic query filtering,
and full transparency explainability receipts.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from packages.memory.models import MemoryCategory, MemoryRecord
from packages.memory.storage import DurableMemoryStore

logger = logging.getLogger("MemoryRetrieval")

GENERIC_QUERY_PATTERNS = [
    re.compile(r"^(?:hi|hello|hey|good\s+morning|good\s+evening|greetings)(?:\s+(?:there|aiva|everyone|team))?[\.\!\?]?$"),
    re.compile(r"^what\s+(?:is|time\s+is\s+it|can\s+you\s+do)[\.\?\!]?$"),
    re.compile(r"^(?:who\s+are\s+you|test|ping|status)[\.\?\!]?$"),
]


@dataclass
class ScoredMemory:
    record: MemoryRecord
    score: float
    relevance_score: float
    recency_score: float
    confidence_score: float
    importance_score: float
    is_explicit: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "memory_id": self.record.memory_id,
            "category": self.record.category.value,
            "key": self.record.key,
            "content": self.record.content,
            "composite_score": round(self.score, 4),
            "relevance": round(self.relevance_score, 3),
            "recency": round(self.recency_score, 3),
            "confidence": round(self.confidence_score, 3),
            "importance": round(self.importance_score, 3),
            "is_explicit": self.is_explicit,
            "project_id": self.record.project_id,
        }


@dataclass
class RetrievalReceipt:
    query: str
    project_id: Optional[str]
    retrieved_count: int
    total_candidates: int
    is_generic_query: bool
    budget_limit: int
    memories: List[Dict[str, Any]] = field(default_factory=list)
    explanation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "query": self.query,
            "project_id": self.project_id,
            "retrieved_count": self.retrieved_count,
            "total_candidates": self.total_candidates,
            "is_generic_query": self.is_generic_query,
            "budget_limit": self.budget_limit,
            "memories": self.memories,
            "explanation": self.explanation,
        }


class IntelligentMemoryRetriever:
    """Ranks and bounds memory context for injection into LLM prompts and task planning."""

    def __init__(self, store: DurableMemoryStore):
        self.store = store

    def retrieve_context(
        self,
        query: str,
        project_id: Optional[str] = None,
        task_type: Optional[str] = None,
        max_budget: int = 5,
    ) -> RetrievalReceipt:
        """Retrieves and ranks the most relevant memories within strict context budget and project boundary."""
        now = time.time()
        clean_q = query.strip().lower()

        # 1. Generic query check: Avoid polluting unrelated general interactions
        for pat in GENERIC_QUERY_PATTERNS:
            if pat.match(clean_q):
                return RetrievalReceipt(
                    query=query,
                    project_id=project_id,
                    retrieved_count=0,
                    total_candidates=0,
                    is_generic_query=True,
                    budget_limit=max_budget,
                    memories=[],
                    explanation="Generic or greeting query detected; memory retrieval skipped to prevent context pollution.",
                )

        # 2. Query candidates from store
        candidates = self.store.query(include_stale=False)
        scored_list: List[ScoredMemory] = []
        q_tokens = set(re.findall(r"[a-z0-9_]{3,}", clean_q))

        for rec in candidates:
            # Enforce strict project boundary isolation
            if rec.project_id:
                # If memory is bound to a project, it MUST match the requested project_id
                if project_id is None or rec.project_id != project_id:
                    continue

            # Calculate relevance: token overlap in key + content
            text_corpus = (rec.key.lower() + " " + str(rec.content).lower())
            overlap = sum(1 for tok in q_tokens if tok in text_corpus)
            
            # Base relevance
            if q_tokens:
                relevance = min(overlap / len(q_tokens), 1.0)
            else:
                relevance = 0.5

            # If user explicitly asks about preferences or project, boost category matches
            if rec.category == MemoryCategory.EXPLICIT_PREFERENCE:
                relevance = max(relevance, 0.4)  # Explicit preferences always hold baseline affinity
                if any(w in clean_q for w in ["format", "style", "prefer", "like", "how"]):
                    relevance += 0.3
            elif rec.category == MemoryCategory.PROJECT_CONTEXT and project_id:
                relevance = max(relevance, 0.6)  # High affinity for active project memories

            # Cap relevance at 1.0
            relevance = min(relevance, 1.0)

            # Recency score (decays over days)
            age_days = (now - rec.updated_at) / 86400.0
            recency = 1.0 / (1.0 + (age_days * 0.1))

            # Confidence & Importance
            confidence = rec.confidence
            importance = rec.importance

            # Multi-criteria composite score
            # Score = (Rel * 0.40) + (Rec * 0.20) + (Conf * 0.20) + (Imp * 0.20)
            composite = (relevance * 0.40) + (recency * 0.20) + (confidence * 0.20) + (importance * 0.20)

            # Explicit multiplier (explicit instructions given preference over inferred patterns)
            if rec.is_explicit:
                composite *= 1.3

            scored_list.append(ScoredMemory(
                record=rec,
                score=composite,
                relevance_score=relevance,
                recency_score=recency,
                confidence_score=confidence,
                importance_score=importance,
                is_explicit=rec.is_explicit,
            ))

        # 3. Sort by composite score descending
        scored_list.sort(key=lambda x: x.score, reverse=True)

        # 4. Enforce context budget
        top_k = scored_list[:max_budget]

        # 5. Build explanation receipt
        proj_str = f" for project '{project_id}'" if project_id else ""
        if top_k:
            explanation = f"Retrieved {len(top_k)} memories out of {len(candidates)} candidates{proj_str} based on multi-factor ranking."
        else:
            explanation = f"No memories met relevance thresholds{proj_str} for the active query and project boundary."

        return RetrievalReceipt(
            query=query,
            project_id=project_id,
            retrieved_count=len(top_k),
            total_candidates=len(candidates),
            is_generic_query=False,
            budget_limit=max_budget,
            memories=[m.to_dict() for m in top_k],
            explanation=explanation,
        )
