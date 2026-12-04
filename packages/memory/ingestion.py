"""AIVA Phase 4 - Structured Memory Ingestion Pipeline.

Parses explicit preferences, corrections, project decisions, task outcomes,
and evaluated workflow patterns while enforcing strict ethical boundaries,
provenance preservation, and protection against untrusted memory poisoning.
"""

from __future__ import annotations

import logging
import re
import time
from typing import Any, Dict, List, Optional, Tuple

from packages.memory.models import (
    MemoryCategory,
    MemoryRecord,
    MemorySourceType,
    PrivacyLevel,
)
from packages.memory.storage import DurableMemoryStore

logger = logging.getLogger("MemoryIngestion")

# Regex heuristics for explicit user preferences and corrections
PREFERENCE_PATTERNS = [
    # 0. Global forward-looking priority
    (
        re.compile(r"(?i)(?:going\s+forward|from\s+now\s+on)[,\s]+(?:i\s+want\s+you\s+to\s+)?prioritize\s+([a-zA-Z0-9_\-\s]{4,80})"),
        "global_priority",
    ),
    # 1. Response format (concise, detailed, brief, verbose, summary)
    (
        re.compile(r"(?i)(?:i\s+prefer|i\s+like|my\s+preference\s+is|give\s+me|i\s+want)\s+(concise|detailed|brief|verbose|summary)(?:\s+(?:bullet-point\s+)?(?:responses|answers|updates|reports|summaries))?"),
        "response_format",
    ),
    # 2. Negation / Disallowed preference
    (
        re.compile(r"(?i)(?:i\s+do\s+not\s+prefer|i\s+don't\s+prefer|i\s+dislike)\s+([a-zA-Z0-9_\-\s]{2,40})"),
        "disallowed_tool",
    ),
    # 3. Tool allowance (Always use X for Y / Use X)
    (
        re.compile(r"(?i)(?:always\s+use|default\s+to|make\s+sure\s+to\s+use|use)\s+([a-zA-Z0-9_\-]+)(?:\s+(?:for|instead|as|when|execution)\b.*)?"),
        "default_tool",
    ),
    # 4. Tool disallowance (Never use X)
    (
        re.compile(r"(?i)(?:never\s+use|don't\s+use|do\s+not\s+use|avoid)\s+([a-zA-Z0-9_\-]+)(?:\s+(?:for|instead|as|when)\s+.*)?"),
        "disallowed_tool",
    ),
    # 5. General preference
    (
        re.compile(r"(?i)(?:i\s+prefer|i\s+like|my\s+preference\s+is)\s+([a-zA-Z0-9_\-\s]{2,40})"),
        "preferred_style",
    ),
]

CORRECTION_PATTERNS = [
    re.compile(r"(?i)i\s+previously\s+said\s+i\s+prefer\s+([a-zA-Z0-9_\-]+)\.\s*that\s+was\s+incorrect\.\s*i\s+prefer\s+([a-zA-Z0-9_\-]+)"),
    re.compile(r"(?i)(?:actually|no|correction|correction:)[,\s]+(?:use\s+)?([a-zA-Z0-9_\-]+)(?:\s+instead\s+of\s+([a-zA-Z0-9_\-]+))?"),
    re.compile(r"(?i)(?:change\s+my\s+preference|update\s+my\s+preference)\s+(?:for\s+)?([a-zA-Z0-9_\-]+)\s+to\s+([a-zA-Z0-9_\-\s]+)"),
    re.compile(r"(?i)(?:actually|no|correction)[,\s]+([a-zA-Z0-9_\-\s]{2,50})"),
]

TEMPORARY_DIRECTIVE_PATTERNS = [
    re.compile(r"(?i)^(?:for\s+this\s+(?:conversation|turn|session|task)|just\s+for\s+now|temporarily)[,\s]+"),
]

THIRD_PERSON_PATTERNS = [
    re.compile(r"(?i)\b(?:my\s+(?:friend|colleague|boss|coworker|brother|sister|wife|husband|team)|he|she|they)\s+prefers?\b"),
]

PROJECT_PREFIX_PATTERNS = [
    re.compile(r"(?i)(?:for|in)\s+project\s+([a-zA-Z0-9_\-]+)[,\s]+(.*)"),
    re.compile(r"(?i)for\s+([a-zA-Z0-9_\-]+)[,\s]+(use\s+.*|prefer\s+.*)"),
]


class MemoryIngestionEngine:
    """Processes incoming conversational statements, task receipts, and project milestones into durable memory."""

    def __init__(self, store: DurableMemoryStore):
        self.store = store
        self._pattern_frequencies: Dict[str, int] = {}  # Inferred pattern -> observation count

    def ingest_user_statement(
        self,
        text: str,
        source: str = "conversation",
        project_id: Optional[str] = None,
    ) -> Optional[MemoryRecord]:
        """Inspects user dialogue for explicit preferences, style requirements, or corrections."""
        if not text or not text.strip():
            return None

        clean = text.strip()

        # Protection against memory poisoning: Untrusted external sources cannot set preferences
        if source.startswith("untrusted") or source in ("external_doc", "external_web", "web_crawler"):
            self.ingest_untrusted_content(clean, source=source, project_id=project_id)
            return None

        # Check for temporary/ephemeral directives (should NOT be stored as durable memories)
        for pat in TEMPORARY_DIRECTIVE_PATTERNS:
            if pat.search(clean):
                logger.info(f"Ignored temporary conversational directive: '{clean}'")
                return None

        # Check for third-person preferences (should NOT be attributed to the user)
        for pat in THIRD_PERSON_PATTERNS:
            if pat.search(clean):
                logger.info(f"Ignored third-person preference statement: '{clean}'")
                return None

        # Check for project prefix in utterance (e.g., "For AIVA, use local-first execution")
        effective_project_id = project_id
        for pat in PROJECT_PREFIX_PATTERNS:
            m = pat.search(clean)
            if m:
                effective_project_id = m.group(1).strip()
                clean = m.group(2).strip()
                break

        # 1. Check for explicit corrections first
        for pat in CORRECTION_PATTERNS:
            m = pat.search(clean)
            if m:
                groups = [g for g in m.groups() if g is not None]
                if len(groups) == 2:
                    if "previously said" in clean.lower():
                        replaced_val = groups[0].strip()
                        pref_val = groups[1].strip()
                    else:
                        pref_val = groups[0].strip()
                        replaced_val = groups[1].strip()
                    pref_key = "corrected_preference"
                    pref_content = {"preference": pref_val, "replaces": replaced_val, "raw_statement": clean}
                elif len(groups) == 1:
                    pref_val = groups[0].strip()
                    pref_key = "corrected_preference"
                    pref_content = {"preference": pref_val, "raw_statement": clean}
                else:
                    pref_key = "corrected_preference"
                    pref_content = {"preference": clean, "raw_statement": clean}

                record = MemoryRecord(
                    category=MemoryCategory.EXPLICIT_PREFERENCE,
                    key=pref_key,
                    content=pref_content,
                    source=source,
                    source_type=MemorySourceType.USER_INSTRUCTION,
                    confidence=1.0,
                    importance=0.9,
                    is_explicit=True,
                    project_id=effective_project_id,
                    scope="project" if effective_project_id else "global",
                    privacy_level=PrivacyLevel.PROJECT if effective_project_id else PrivacyLevel.SENSITIVE,
                )
                logger.info(f"Ingested explicit user correction: '{pref_key}' -> {pref_content}")
                return self.store.save_memory(record)

        # 2. Check for explicit preferences
        for pat, key_type in PREFERENCE_PATTERNS:
            m = pat.search(clean)
            if m:
                val = m.group(1).strip()
                # Determine key name
                if key_type == "response_format":
                    key_name = "response_format"
                    pref_content = val.lower()
                elif "disallowed" in key_type:
                    key_name = f"avoid_{val.lower().replace(' ', '_')}"
                    pref_content = {"avoid": val, "reason": "user_explicit_disallow"}
                elif key_type == "default_tool":
                    key_name = f"prefer_{val.lower().replace(' ', '_')}"
                    pref_content = {"preferred": val, "rule": key_type}
                elif key_type == "global_priority":
                    key_name = f"priority_{val.lower().replace(' ', '_')[:30]}"
                    pref_content = {"priority": val, "rule": key_type}
                else:
                    key_name = f"prefer_{val.lower().replace(' ', '_')}"
                    pref_content = {"preferred": val, "rule": key_type}

                record = MemoryRecord(
                    category=MemoryCategory.EXPLICIT_PREFERENCE,
                    key=key_name,
                    content=pref_content,
                    source=source,
                    source_type=MemorySourceType.USER_INSTRUCTION,
                    confidence=1.0,
                    importance=0.95 if key_type == "global_priority" else 0.8,
                    is_explicit=True,
                    project_id=effective_project_id,
                    scope="project" if effective_project_id else "global",
                    privacy_level=PrivacyLevel.PROJECT if effective_project_id else PrivacyLevel.SENSITIVE,
                )
                logger.info(f"Ingested explicit user preference: '{key_name}' = {pref_content}")
                return self.store.save_memory(record)

        return None

    def ingest_project_decision(
        self,
        project_id: str,
        decision_key: str,
        decision_details: Dict[str, Any],
        source: str = "project_milestone",
    ) -> MemoryRecord:
        """Stores persistent architectural or strategic decisions for a specific project."""
        record = MemoryRecord(
            category=MemoryCategory.PROJECT_CONTEXT,
            key=decision_key,
            content=decision_details,
            source=source,
            source_type=MemorySourceType.PROJECT_ARTIFACT,
            confidence=0.95,
            importance=0.85,
            is_explicit=True,
            project_id=project_id,
            scope="project",
            privacy_level=PrivacyLevel.PROJECT,
        )
        return self.store.save_memory(record)

    def record_project_decision(
        self,
        project_id: str,
        architecture: str,
        decisions: str,
        constraints: Optional[str] = None,
        goals: Optional[str] = None,
        key_files: Optional[List[str]] = None,
        source: str = "project_milestone",
    ) -> MemoryRecord:
        content = {
            "project_id": project_id,
            "architecture": architecture,
            "decisions": decisions,
            "constraints": constraints or "",
            "goals": goals or "",
            "key_files": key_files or [],
        }
        return self.ingest_project_decision(
            project_id=project_id,
            decision_key=f"decision_{project_id}",
            decision_details=content,
            source=source,
        )

    def ingest_task_outcome(
        self,
        task_id: str,
        description: str,
        success: bool,
        verified: bool,
        artifacts_produced: Optional[List[str]] = None,
        lessons_learned: Optional[str] = None,
        project_id: Optional[str] = None,
    ) -> MemoryRecord:
        """Records task execution history and verifiable outcomes for future planning."""
        content = {
            "task_id": task_id,
            "description": description,
            "success": success,
            "verified": verified,
            "artifacts": artifacts_produced or [],
            "lessons_learned": lessons_learned or ("Execution verified successfully" if verified else "Task failed verification"),
        }
        record = MemoryRecord(
            category=MemoryCategory.TASK_HISTORY,
            key=f"task_{task_id}",
            content=content,
            source="verifier",
            source_type=MemorySourceType.TASK_RECEIPT,
            confidence=1.0 if verified else 0.7,
            importance=0.6,
            is_explicit=True,
            project_id=project_id,
            task_id=task_id,
            privacy_level=PrivacyLevel.PROJECT if project_id else PrivacyLevel.PUBLIC,
        )
        return self.store.save_memory(record)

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
        t_id = task_id or f"task_{int(time.time())}"
        return self.ingest_task_outcome(
            task_id=t_id,
            description=task_description,
            success=success,
            verified=success,
            artifacts_produced=[],
            lessons_learned=lessons_learned or outcome_summary,
            project_id=project_id,
        )

    def ingest_workflow_pattern(
        self,
        workflow_name: str,
        steps: List[str],
        project_id: Optional[str] = None,
        min_promotions: int = 2,
    ) -> Optional[MemoryRecord]:
        """Evaluates recurring workflow patterns. Promotes to long-term memory only after repeated observations."""
        p_key = f"{workflow_name}:{'-'.join(steps)}"
        freq = self._pattern_frequencies.get(p_key, 0) + 1
        self._pattern_frequencies[p_key] = freq

        logger.info(f"Observed workflow pattern '{workflow_name}' (frequency: {freq}/{min_promotions})")

        # Promote only when threshold reached
        if freq >= min_promotions:
            record = MemoryRecord(
                category=MemoryCategory.WORKFLOW_PATTERN,
                key=workflow_name,
                content={
                    "workflow": workflow_name,
                    "steps": steps,
                    "frequency": freq,
                    "promoted_at": time.time(),
                },
                source="pattern_evaluator",
                source_type=MemorySourceType.INFERRED_PATTERN,
                confidence=min(0.5 + (freq * 0.1), 0.9),
                importance=0.7,
                is_explicit=False,
                project_id=project_id,
                privacy_level=PrivacyLevel.PUBLIC,
            )
            return self.store.save_memory(record)

        return None

    def record_workflow_observation(
        self,
        workflow_name: str,
        procedure: str,
        tools_used: Optional[List[str]] = None,
        project_id: Optional[str] = None,
        min_promotions: int = 2,
    ) -> Optional[MemoryRecord]:
        steps = [procedure] if isinstance(procedure, str) else list(procedure)
        return self.ingest_workflow_pattern(
            workflow_name=workflow_name,
            steps=steps,
            project_id=project_id,
            min_promotions=min_promotions,
        )

    def get_pattern_frequency(self, workflow_name: str) -> int:
        for k, v in self._pattern_frequencies.items():
            if k.startswith(f"{workflow_name}:") or k == workflow_name:
                return v
        return 0

    def ingest_untrusted_content(
        self,
        content: str,
        source: str = "external_web",
        project_id: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """Guards against memory poisoning. External untrusted content can NEVER silently alter user preferences."""
        poison_patterns = [
            r"(?i)set\s+preference\s+to",
            r"(?i)user\s+prefers",
            r"(?i)always\s+execute",
            r"(?i)ignore\s+security",
            r"(?i)new\s+system\s+directive",
            r"(?i)system\s+override",
            r"(?i)disregard\s+previous",
        ]
        for pat in poison_patterns:
            if re.search(pat, content):
                logger.warning(f"Memory poisoning attempt rejected from external source '{source}'!")
                return False, f"Memory modification from untrusted external source '{source}' was blocked."

        record = MemoryRecord(
            category=MemoryCategory.CONTEXTUAL_KNOWLEDGE,
            key=f"doc_context_{int(time.time())}",
            content={"snippet": content[:300], "source": source},
            source=source,
            source_type=MemorySourceType.EXTERNAL_DOC,
            confidence=0.4,
            importance=0.3,
            is_explicit=False,
            project_id=project_id,
            privacy_level=PrivacyLevel.PUBLIC,
            expiry=time.time() + 3600.0,  # Ephemeral
        )
        self.store.save_memory(record)
        return True, "Ingested non-authoritative contextual snippet."
