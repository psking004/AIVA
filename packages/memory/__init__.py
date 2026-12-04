"""AIVA Memory & Adaptive Intelligence Architecture Package."""

from packages.memory.memory_manager import MemoryManager
from packages.memory.adaptive_profile import (
    AdaptiveProfile,
    LearnedObservation,
    ObservationCategory,
    ObservationSource,
    ObservationStatus,
)
from packages.memory.adaptation_engine import PersonalAdaptationEngine
from packages.memory.vision_lens_integrator import VisionLensIntegrator

# Phase 4 Structured Memory
from packages.memory.models import (
    MemoryCategory,
    MemoryRecord,
    MemorySourceType,
    PrivacyLevel,
    PROHIBITED_PROFILE_PATTERNS,
)
from packages.memory.storage import DurableMemoryStore
from packages.memory.ingestion import MemoryIngestionEngine
from packages.memory.retrieval import (
    IntelligentMemoryRetriever,
    RetrievalReceipt,
    ScoredMemory,
)
from packages.memory.context_assembler import ContextAssembler
from packages.memory.sync import (
    CrossNodeMemorySynchronizer,
    MemoryTombstone,
)

__all__ = [
    "MemoryManager",
    "AdaptiveProfile",
    "LearnedObservation",
    "ObservationCategory",
    "ObservationSource",
    "ObservationStatus",
    "PersonalAdaptationEngine",
    "VisionLensIntegrator",
    "MemoryCategory",
    "MemoryRecord",
    "MemorySourceType",
    "PrivacyLevel",
    "PROHIBITED_PROFILE_PATTERNS",
    "DurableMemoryStore",
    "MemoryIngestionEngine",
    "IntelligentMemoryRetriever",
    "RetrievalReceipt",
    "ScoredMemory",
    "ContextAssembler",
    "CrossNodeMemorySynchronizer",
    "MemoryTombstone",
]
