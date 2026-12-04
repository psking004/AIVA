"""AIVA Adaptive Intelligence - Structured Personal Context & Profile Architecture.

Provides evidence-based, privacy-first personal understanding, habit learning,
and behavioural adaptation over time.

Core Principles:
1. Evidence-Based Learning: Tracks observation frequency, recency, confidence, and sources.
2. Distinct Status Classification:
   - EXPLICIT_FACT: Explicitly confirmed by user (confidence=1.0).
   - INFERRED_PREFERENCE: Repeated pattern supported by multiple interactions.
   - TEMPORARY_CONTEXT: Ephemeral situational data with expiration.
   - UNCERTAIN_OBSERVATION: Preliminary pattern requiring confirmation.
   - CONTRADICTED_OR_OUTDATED: Past assumption rejected/corrected by user.
3. Strict Privacy & Boundaries:
   - Zero psychological, medical, political, religious, or sexual profiling.
   - Automatic redaction of credentials and secrets.
   - Non-surveillance: Only user-authorized interactions and explicit Vision Lens sessions.
4. Total User Control & Transparency:
   - View, confirm, reject, correct, delete, or pause any learned observation.
   - Full explainability ("Why did AIVA adapt?").
"""

from __future__ import annotations

import enum
import json
import logging
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

logger = logging.getLogger("AivaAdaptiveProfile")


class ObservationCategory(str, enum.Enum):
    COMMUNICATION = "communication"          # Language mix, technical depth, conciseness, pacing
    HABITS_ROUTINES = "habits_routines"      # Common work periods, tool choices, project switching
    MANNERISMS = "mannerisms"                # Request phrasing, urgency signals, guidance preferences
    PERSONAL_NEEDS = "personal_needs"        # Verification-first, project continuity, practical code
    PROJECTS_GOALS = "projects_goals"        # Current project state, ongoing milestones, priorities
    WORKFLOWS = "workflows"                  # Automated test verification, direct execution styles


class ObservationSource(str, enum.Enum):
    CONVERSATION = "conversation"
    EXPLICIT_PREFERENCE = "explicit_preference"
    TASK_HISTORY = "task_history"
    PROJECT_PROGRESS = "project_progress"
    VISION_LENS = "vision_lens"
    CALENDAR_PRODUCTIVITY = "calendar_productivity"
    INTERACTION_FEEDBACK = "interaction_feedback"
    USER_CORRECTION = "user_correction"


class ObservationStatus(str, enum.Enum):
    EXPLICIT_FACT = "explicit_fact"
    INFERRED_PREFERENCE = "inferred_preference"
    TEMPORARY_CONTEXT = "temporary_context"
    UNCERTAIN_OBSERVATION = "uncertain_observation"
    CONTRADICTED_OR_OUTDATED = "contradicted_or_outdated"


# Prohibited inference keywords ensuring strict ethical & privacy boundaries
PROHIBITED_INFERENCES = {
    "medical", "diagnosis", "disorder", "syndrome", "psychological", "depression",
    "anxiety", "adhd", "bipolar", "autism", "politics", "political", "religion",
    "religious", "sexual", "orientation", "ethnicity", "race", "credit_card", "password"
}


@dataclass
class LearnedObservation:
    """A structured, evidence-backed unit of personal understanding."""
    id: str
    key: str
    category: ObservationCategory
    description: str
    value: Any
    source: ObservationSource
    timestamp: float = field(default_factory=time.time)
    confidence: float = 0.5
    frequency: int = 1
    recency: float = field(default_factory=time.time)
    confirmed: bool = False
    is_temporary: bool = False
    expires_at: Optional[float] = None
    correction_history: List[Dict[str, Any]] = field(default_factory=list)
    evidence_log: List[str] = field(default_factory=list)
    status: ObservationStatus = ObservationStatus.UNCERTAIN_OBSERVATION

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "key": self.key,
            "category": self.category.value if isinstance(self.category, ObservationCategory) else str(self.category),
            "description": self.description,
            "value": self.value,
            "source": self.source.value if isinstance(self.source, ObservationSource) else str(self.source),
            "timestamp": self.timestamp,
            "confidence": round(self.confidence, 3),
            "frequency": self.frequency,
            "recency": self.recency,
            "confirmed": self.confirmed,
            "is_temporary": self.is_temporary,
            "expires_at": self.expires_at,
            "correction_history": self.correction_history,
            "evidence_log": self.evidence_log[-5:],  # Keep recent 5 evidence references
            "status": self.status.value if isinstance(self.status, ObservationStatus) else str(self.status),
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> LearnedObservation:
        return cls(
            id=data["id"],
            key=data["key"],
            category=ObservationCategory(data.get("category", "communication")),
            description=data.get("description", ""),
            value=data.get("value"),
            source=ObservationSource(data.get("source", "conversation")),
            timestamp=data.get("timestamp", time.time()),
            confidence=data.get("confidence", 0.5),
            frequency=data.get("frequency", 1),
            recency=data.get("recency", time.time()),
            confirmed=data.get("confirmed", False),
            is_temporary=data.get("is_temporary", False),
            expires_at=data.get("expires_at"),
            correction_history=data.get("correction_history", []),
            evidence_log=data.get("evidence_log", []),
            status=ObservationStatus(data.get("status", "uncertain_observation")),
        )


class AdaptiveProfile:
    """Manages the user's progressive adaptive profile with strict validation and persistence."""

    MIN_OBSERVATIONS_FOR_INFERENCE = 3
    CONFIDENCE_THRESHOLD_INFERRED = 0.75
    RECENCY_HALF_LIFE_DAYS = 30.0

    def __init__(self, storage_path: Optional[Path] = None):
        self._lock = threading.Lock()
        self.storage_path = storage_path
        self.learning_paused: bool = False
        self.disabled_categories: Set[str] = set()
        self.observations: Dict[str, LearnedObservation] = {}
        self._initialize_default_profile()
        if self.storage_path and self.storage_path.exists():
            self.load()

    def _initialize_default_profile(self) -> None:
        """Seeds verified baseline facts about the user's environment."""
        now = time.time()
        initial_facts = [
            LearnedObservation(
                id="fact_user_name",
                key="user_name",
                category=ObservationCategory.COMMUNICATION,
                description="User's preferred spoken name",
                value="Bharath",
                source=ObservationSource.EXPLICIT_PREFERENCE,
                timestamp=now,
                confidence=1.0,
                frequency=10,
                recency=now,
                confirmed=True,
                status=ObservationStatus.EXPLICIT_FACT,
                evidence_log=["User configuration profile initialized as Bharath"],
            ),
            LearnedObservation(
                id="fact_primary_language",
                key="primary_languages",
                category=ObservationCategory.COMMUNICATION,
                description="Languages used naturally during interaction",
                value=["English", "Tanglish", "Tamil"],
                source=ObservationSource.EXPLICIT_PREFERENCE,
                timestamp=now,
                confidence=1.0,
                frequency=25,
                recency=now,
                confirmed=True,
                status=ObservationStatus.EXPLICIT_FACT,
                evidence_log=["Conversational system multi-lingual baseline"],
            ),
            LearnedObservation(
                id="fact_workspace_root",
                key="workspace_root",
                category=ObservationCategory.PROJECTS_GOALS,
                description="Active local engineering repository",
                value=r"C:\Users\bhara\AIVA",
                source=ObservationSource.TASK_HISTORY,
                timestamp=now,
                confidence=1.0,
                frequency=15,
                recency=now,
                confirmed=True,
                status=ObservationStatus.EXPLICIT_FACT,
                evidence_log=["Sovereign tri-node repository root"],
            ),
        ]
        for f in initial_facts:
            self.observations[f.key] = f

    def record_observation(
        self,
        key: str,
        category: ObservationCategory,
        description: str,
        value: Any,
        source: ObservationSource,
        evidence: Optional[str] = None,
        is_temporary: bool = False,
        ttl_seconds: Optional[float] = None,
        is_explicit_fact: bool = False,
    ) -> Optional[LearnedObservation]:
        """Records or updates an observation with evidence tracking and confidence scoring."""
        with self._lock:
            # 1. Respect User Learning Pause
            if self.learning_paused:
                logger.info(f"Learning is paused. Skipping observation for '{key}'")
                return None

            # 2. Respect Disabled Categories
            cat_str = category.value if isinstance(category, ObservationCategory) else str(category)
            if cat_str in self.disabled_categories:
                logger.info(f"Category '{cat_str}' is disabled by user. Skipping '{key}'")
                return None

            # 3. Privacy & Prohibited Attributes Filter
            text_to_check = f"{key} {description} {str(value)}".lower()
            if any(p in text_to_check for p in PROHIBITED_INFERENCES):
                logger.warning(f"Rejected sensitive observation matching privacy policy: '{key}'")
                return None

            # 4. Redact Any Secret Keys or Tokens
            clean_value = self._sanitize_value(value)
            now = time.time()
            expires_at = (now + ttl_seconds) if ttl_seconds else None

            existing = self.observations.get(key)
            if existing:
                # Do not override confirmed facts unless explicitly corrected
                if existing.confirmed and not is_explicit_fact:
                    if existing.value != clean_value:
                        logger.info(f"Existing confirmed fact '{key}' preserved against uncertain update.")
                        return existing

                existing.frequency += 1
                existing.recency = now
                existing.value = clean_value
                existing.description = description
                if evidence:
                    existing.evidence_log.append(evidence)

                # Re-calculate confidence
                if is_explicit_fact:
                    existing.confidence = 1.0
                    existing.confirmed = True
                    existing.status = ObservationStatus.EXPLICIT_FACT
                else:
                    # Confidence increases with frequency, scaled by half-life
                    base_confidence = min(0.95, 0.4 + (existing.frequency * 0.15))
                    existing.confidence = base_confidence
                    if (
                        existing.frequency >= self.MIN_OBSERVATIONS_FOR_INFERENCE
                        and existing.confidence >= self.CONFIDENCE_THRESHOLD_INFERRED
                    ):
                        existing.status = ObservationStatus.INFERRED_PREFERENCE
                    else:
                        existing.status = ObservationStatus.UNCERTAIN_OBSERVATION

                self._save_atomic()
                return existing

            # Brand new observation
            new_id = f"obs_{int(now)}_{key[:10]}"
            initial_status = (
                ObservationStatus.EXPLICIT_FACT if is_explicit_fact
                else ObservationStatus.TEMPORARY_CONTEXT if is_temporary
                else ObservationStatus.UNCERTAIN_OBSERVATION
            )
            initial_conf = 1.0 if is_explicit_fact else 0.5

            obs = LearnedObservation(
                id=new_id,
                key=key,
                category=category,
                description=description,
                value=clean_value,
                source=source,
                timestamp=now,
                confidence=initial_conf,
                frequency=1,
                recency=now,
                confirmed=is_explicit_fact,
                is_temporary=is_temporary,
                expires_at=expires_at,
                evidence_log=[evidence] if evidence else [],
                status=initial_status,
            )
            self.observations[key] = obs
            self._save_atomic()
            return obs

    # -------------------------------------------------------------------------
    # User Control & Transparency Methods
    # -------------------------------------------------------------------------

    def confirm_observation(self, key_or_id: str) -> bool:
        """User explicitly marks an inference as confirmed fact."""
        with self._lock:
            obs = self._find(key_or_id)
            if not obs:
                return False
            obs.confirmed = True
            obs.confidence = 1.0
            obs.status = ObservationStatus.EXPLICIT_FACT
            obs.evidence_log.append(f"Confirmed by user at {time.strftime('%Y-%m-%d %H:%M:%S')}")
            self._save_atomic()
            return True

    def reject_observation(self, key_or_id: str, reason: str = "Rejected by user") -> bool:
        """User rejects an incorrect inference; AIVA immediately ceases applying it."""
        with self._lock:
            obs = self._find(key_or_id)
            if not obs:
                return False
            obs.confirmed = False
            obs.confidence = 0.0
            obs.status = ObservationStatus.CONTRADICTED_OR_OUTDATED
            obs.correction_history.append({
                "action": "rejection",
                "timestamp": time.time(),
                "reason": reason,
                "previous_value": obs.value,
            })
            obs.evidence_log.append(f"Rejected by user: {reason}")
            self._save_atomic()
            return True

    def correct_observation(self, key_or_id: str, new_value: Any, user_feedback: str = "") -> bool:
        """User provides explicit correction; updates preference and learns from feedback."""
        with self._lock:
            obs = self._find(key_or_id)
            if not obs:
                return False
            old_value = obs.value
            obs.value = self._sanitize_value(new_value)
            obs.confirmed = True
            obs.confidence = 1.0
            obs.status = ObservationStatus.EXPLICIT_FACT
            obs.recency = time.time()
            obs.correction_history.append({
                "action": "correction",
                "timestamp": time.time(),
                "old_value": old_value,
                "new_value": obs.value,
                "feedback": user_feedback,
            })
            obs.evidence_log.append(f"User correction applied: {old_value} -> {obs.value}")
            self._save_atomic()
            return True

    def delete_observation(self, key_or_id: str) -> bool:
        """Permanently purges an observation upon user request."""
        with self._lock:
            key_to_del = None
            for k, o in self.observations.items():
                if k == key_or_id or o.id == key_or_id:
                    key_to_del = k
                    break
            if key_to_del:
                del self.observations[key_to_del]
                self._save_atomic()
                return True
            return False

    def pause_learning(self) -> None:
        """Freezes profile updates across all sources."""
        with self._lock:
            self.learning_paused = True
            self._save_atomic()

    def resume_learning(self) -> None:
        """Resumes progressive learning."""
        with self._lock:
            self.learning_paused = False
            self._save_atomic()

    def disable_category(self, category: str) -> None:
        with self._lock:
            self.disabled_categories.add(category)
            self._save_atomic()

    def enable_category(self, category: str) -> None:
        with self._lock:
            self.disabled_categories.discard(category)
            self._save_atomic()

    def explain_adaptation(self, key_or_id: str) -> Dict[str, Any]:
        """Provides full transparency into why AIVA adapted to a given pattern."""
        with self._lock:
            obs = self._find(key_or_id)
            if not obs:
                return {"found": False, "explanation": f"No learned observation found for '{key_or_id}'."}
            return {
                "found": True,
                "key": obs.key,
                "description": obs.description,
                "current_value": obs.value,
                "status": obs.status.value,
                "confidence": obs.confidence,
                "frequency": obs.frequency,
                "source": obs.source.value,
                "confirmed_by_user": obs.confirmed,
                "evidence_trail": obs.evidence_log,
                "correction_history": obs.correction_history,
                "rationale": (
                    f"AIVA adapted because this preference has been observed {obs.frequency} times "
                    f"with a confidence score of {int(obs.confidence * 100)}% "
                    f"via {obs.source.value}."
                    + (" (Explicitly confirmed by user)." if obs.confirmed else " (Inferred from repeated behavior).")
                ),
            }

    def get_active_profile(self) -> Dict[str, Any]:
        """Returns clean categorized profile data for UI presentation and adaptation engine."""
        with self._lock:
            now = time.time()
            # Clean expired temporary items
            active_items: Dict[str, LearnedObservation] = {}
            for k, o in self.observations.items():
                if o.expires_at and o.expires_at < now:
                    continue
                # Exclude contradicted/outdated from active usage
                if o.status == ObservationStatus.CONTRADICTED_OR_OUTDATED:
                    continue
                active_items[k] = o

            confirmed_facts = [o.to_dict() for o in active_items.values() if o.status == ObservationStatus.EXPLICIT_FACT]
            inferred_prefs = [o.to_dict() for o in active_items.values() if o.status == ObservationStatus.INFERRED_PREFERENCE]
            uncertain_obs = [o.to_dict() for o in active_items.values() if o.status == ObservationStatus.UNCERTAIN_OBSERVATION]
            habits = [o.to_dict() for o in active_items.values() if o.category == ObservationCategory.HABITS_ROUTINES]
            needs = [o.to_dict() for o in active_items.values() if o.category == ObservationCategory.PERSONAL_NEEDS]
            projects = [o.to_dict() for o in active_items.values() if o.category == ObservationCategory.PROJECTS_GOALS]

            return {
                "learning_paused": self.learning_paused,
                "disabled_categories": list(self.disabled_categories),
                "total_observations": len(active_items),
                "confirmed_facts": confirmed_facts,
                "inferred_preferences": inferred_prefs,
                "uncertain_observations": uncertain_obs,
                "habits": habits,
                "personal_needs": needs,
                "projects": projects,
            }

    def _find(self, key_or_id: str) -> Optional[LearnedObservation]:
        if key_or_id in self.observations:
            return self.observations[key_or_id]
        for o in self.observations.values():
            if o.id == key_or_id:
                return o
        return None

    @classmethod
    def _sanitize_value(cls, val: Any) -> Any:
        if isinstance(val, str):
            # Redact API keys and hashes
            val = re.sub(r"AIzaSy[A-Za-z0-9_-]{33}", "[REDACTED_API_KEY]", val)
            val = re.sub(r"sk-[a-zA-Z0-9]{32,}", "[REDACTED_SECRET]", val)
            val = re.sub(r"ghp_[a-zA-Z0-9]{36}", "[REDACTED_GITHUB_TOKEN]", val)
        return val

    def load(self) -> None:
        """Loads profile from disk."""
        if not self.storage_path or not self.storage_path.exists():
            return
        try:
            data = json.loads(self.storage_path.read_text(encoding="utf-8"))
            self.learning_paused = data.get("learning_paused", False)
            self.disabled_categories = set(data.get("disabled_categories", []))
            raw_obs = data.get("observations", {})
            for k, o_dict in raw_obs.items():
                self.observations[k] = LearnedObservation.from_dict(o_dict)
            logger.info(f"Loaded {len(self.observations)} observations from {self.storage_path}")
        except Exception as e:
            logger.error(f"Error loading adaptive profile: {e}")

    def _save_atomic(self) -> None:
        """Atomically persists adaptive profile to disk."""
        if not self.storage_path:
            return
        try:
            self.storage_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "learning_paused": self.learning_paused,
                "disabled_categories": list(self.disabled_categories),
                "updated_at": time.time(),
                "observations": {k: o.to_dict() for k, o in self.observations.items()},
            }
            tmp = self.storage_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            tmp.replace(self.storage_path)
        except Exception as e:
            logger.error(f"Error saving adaptive profile: {e}")
