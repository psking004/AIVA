"""AIVA Multi-Agent Swarm Engine Package.

Provides 14 specialist agents, SSE strategic planning coordination,
inter-agent communication bus, execution schedulers, model router,
checkpoints, independent verification, and visual telemetry.
"""

from packages.swarm.adapters.model_provider_router import (
    GeminiSwarmProvider,
    ModelInferenceResult,
    ModelPromptMessage,
    OllamaSwarmProvider,
    OpenRouterSwarmProvider,
    SwarmModelProviderRouter,
)
from packages.swarm.checkpoints.swarm_checkpoint_manager import (
    SwarmCheckpointManager,
    SwarmDurableSnapshot,
)
from packages.swarm.consensus.consensus_engine import (
    AgentClaim,
    AgentConsensusEngine,
    ConsensusReport,
    ConsensusVerdict,
    EvidenceItem,
    IndependentReview,
    ReviewStatus,
)
from packages.swarm.coordinator import SwarmCoordinator
from packages.swarm.core.contracts import (
    ExecutionResult,
    ExecutionStrategy,
    MessageType,
    SwarmMessage,
    SwarmTask,
    TaskPriority,
    TaskStatus,
)
from packages.swarm.events.swarm_event_stream import (
    SwarmEventStream,
    SwarmEventType,
    SwarmLifecycleEvent,
)
from packages.swarm.orchestrator.delegator import (
    AgentDelegator,
    SubtaskExecutionOutcome,
    SubtaskTicket,
)
from packages.swarm.orchestrator.swarm_engine import SwarmOrchestrator
from packages.swarm.orchestrator.task_planner import (
    PlanStatus,
    SubtaskDefinition,
    SwarmExecutionPlan,
    SwarmTaskPlanner,
)
from packages.swarm.registry.agent_definitions import (
    AgentDefinition,
    get_specialist_agent_catalog,
)
from packages.swarm.registry.swarm_agent_registry import (
    AgentAvailability,
    AgentExecutionStatus,
    SwarmAgentProfile,
    SwarmAgentRegistry,
)
from packages.swarm.scheduler.dag_scheduler import (
    CancellationToken,
    SubtaskState,
    SwarmDAGScheduler,
    SwarmExecutionResult,
)
from packages.swarm.security.swarm_security import (
    SecurityAuditEvent,
    SwarmSecurityManager,
    SwarmSecurityToken,
)

__all__ = [
    "AgentAvailability",
    "AgentClaim",
    "AgentConsensusEngine",
    "AgentDefinition",
    "AgentDelegator",
    "AgentExecutionStatus",
    "CancellationToken",
    "ConsensusReport",
    "ConsensusVerdict",
    "EvidenceItem",
    "ExecutionResult",
    "ExecutionStrategy",
    "GeminiSwarmProvider",
    "IndependentReview",
    "MessageType",
    "ModelInferenceResult",
    "ModelPromptMessage",
    "OllamaSwarmProvider",
    "OpenRouterSwarmProvider",
    "PlanStatus",
    "ReviewStatus",
    "SecurityAuditEvent",
    "SubtaskDefinition",
    "SubtaskExecutionOutcome",
    "SubtaskState",
    "SubtaskTicket",
    "SwarmAgentProfile",
    "SwarmAgentRegistry",
    "SwarmCheckpointManager",
    "SwarmCoordinator",
    "SwarmDAGScheduler",
    "SwarmDurableSnapshot",
    "SwarmEventStream",
    "SwarmEventType",
    "SwarmExecutionPlan",
    "SwarmExecutionResult",
    "SwarmLifecycleEvent",
    "SwarmMessage",
    "SwarmModelProviderRouter",
    "SwarmOrchestrator",
    "SwarmSecurityManager",
    "SwarmSecurityToken",
    "SwarmTask",
    "SwarmTaskPlanner",
    "TaskPriority",
    "TaskStatus",
    "get_specialist_agent_catalog",
]
