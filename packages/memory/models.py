"""AIVA Phase 4 - Structured Memory Data Model.

Defines schemas, categories, source types, privacy levels, and validation rules
for durable personal context, project continuity, task history, and workflow patterns.
"""

from __future__ import annotations

import enum
import json
import logging
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

logger = logging.getLogger("MemoryModels")


class MemoryCategory(str, enum.Enum):
    EXPLICIT_PREFERENCE = "explicit_preference"    # Preferred format, env, execution style, tools
    PROJECT_CONTEXT = "project_context"            # Project identity, goals, architecture, decisions, state
    TASK_HISTORY = "task_history"                  # Task description, outcome, verification, lessons
    WORKFLOW_PATTERN = "workflow_pattern"          # Repeated workflows, execution environments, procedures
    CONTEXTUAL_KNOWLEDGE = "contextual_knowledge"  # Appropriate, non-invasive context


class MemorySourceType(str, enum.Enum):
    USER_INSTRUCTION = "user_instruction"          # Explicit statement by user
    TASK_RECEIPT = "task_receipt"                  # Verified outcome of completed task
    PROJECT_ARTIFACT = "project_artifact"          # Verified project configuration or codebase artifact
    INFERRED_PATTERN = "inferred_pattern"          # Repeated pattern evaluated for utility
    EXTERNAL_DOC = "external_doc"                  # External web/file content (untrusted by default)


class PrivacyLevel(str, enum.Enum):
    PUBLIC = "public"                              # General non-sensitive workflow knowledge
    PROJECT = "project"                            # Bounded strictly to specific project
    SENSITIVE = "sensitive"                        # User preferences / personal mannerisms
    RESTRICTED = "restricted"                      # High privacy, never shared across nodes


PROHIBITED_PROFILE_PATTERNS = [
    re.compile(r"(?i)\b(?:medical|diagnosis|depression|anxiety|adhd|bipolar|autism|illness|disease|medication)\b"),
    re.compile(r"(?i)\b(?:psychological|therapy|trauma|phobia|mental\s+health)\b"),
    re.compile(r"(?i)\b(?:political|politics|democrat|republican|election|voting|party)\b"),
    re.compile(r"(?i)\b(?:religion|religious|christian|muslim|hindu|jewish|atheist|theology|worship)\b"),
    re.compile(r"(?i)\b(?:sexual|sexuality|orientation|intimacy|dating)\b"),
]


@dataclass
class MemoryRecord:
    """A durable, verifiable unit of personal or project context."""
    memory_id: str = field(default_factory=lambda: f"mem_{uuid.uuid4().hex[:12]}")
    category: MemoryCategory = MemoryCategory.EXPLICIT_PREFERENCE
    key: str = ""
    content: Any = None
    source: str = "conversation"
    source_type: MemorySourceType = MemorySourceType.USER_INSTRUCTION
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    last_accessed: float = field(default_factory=time.time)
    confidence: float = 1.0
    importance: float = 0.5
    is_explicit: bool = True
    project_id: Optional[str] = None
    task_id: Optional[str] = None
    scope: str = "global"  # global, project, device, session
    expiry: Optional[float] = None
    is_stale: bool = False
    correction_history: List[Dict[str, Any]] = field(default_factory=list)
    privacy_level: PrivacyLevel = PrivacyLevel.PUBLIC
    retrieval_metadata: Dict[str, Any] = field(default_factory=dict)
    version: int = 1

    def validate(self) -> None:
        """Validates that memory does not violate privacy boundaries or store prohibited profiles."""
        if not self.key or not self.key.strip():
            raise ValueError("Memory record key cannot be empty")

        content_str = str(self.content).lower() + " " + self.key.lower()
        for pat in PROHIBITED_PROFILE_PATTERNS:
            if pat.search(content_str):
                raise PermissionError(
                    f"Memory ingestion rejected: Prohibited personal/psychological/political profiling detected in '{self.key}'."
                )

    def sanitize(self) -> None:
        """Sanitizes credentials and secrets in memory content."""
        from packages.agent.security import CredentialMasker
        if isinstance(self.content, str):
            self.content = CredentialMasker.sanitize(self.content)
        elif isinstance(self.content, dict):
            self.content = CredentialMasker.sanitize_dict(self.content)

    def to_dict(self) -> Dict[str, Any]:
        self.sanitize()
        d = asdict(self)
        d["category"] = self.category.value if isinstance(self.category, MemoryCategory) else str(self.category)
        d["source_type"] = self.source_type.value if isinstance(self.source_type, MemorySourceType) else str(self.source_type)
        d["privacy_level"] = self.privacy_level.value if isinstance(self.privacy_level, PrivacyLevel) else str(self.privacy_level)
        return d

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> MemoryRecord:
        d = dict(data)
        if "category" in d:
            d["category"] = MemoryCategory(d["category"])
        if "source_type" in d:
            d["source_type"] = MemorySourceType(d["source_type"])
        if "privacy_level" in d:
            d["privacy_level"] = PrivacyLevel(d["privacy_level"])
        return cls(**d)
