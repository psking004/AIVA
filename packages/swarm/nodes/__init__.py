"""AIVA Distributed Node Fabric & Distributed Execution Core."""

from packages.swarm.nodes.node_manager import (
    ComputeNode,
    DistributedNodeManager,
    NodeAgentServiceState,
    NodeCapabilities,
    NodeConnectivityState,
    NodeHealthStatus,
    NodePowerState,
)
from packages.swarm.nodes.wake_coordinator import WakeAttemptResult, WakeCoordinator

# Recovery 07 Distributed Execution Core
from packages.swarm.nodes.protocol import (
    TaskState,
    NodeCapability,
    TaskAction,
    NodeIdentity,
    TaskRequest,
    ExecutionReceipt,
    VerificationVerdict,
    TaskLifecycleEvent,
)
from packages.swarm.nodes.auth import NodeSecurityManager
from packages.swarm.nodes.adapters import ExecutionAdapterRegistry
from packages.swarm.nodes.verifier import TaskVerifier
from packages.swarm.nodes.event_bus import TaskEventBus
from packages.swarm.nodes.node_agent import NodeAgent
from packages.swarm.nodes.orchestrator import TaskOrchestrator, NodeRegistry
from packages.swarm.nodes.gateway import TaskGateway

__all__ = [
    # Legacy fabric
    "ComputeNode",
    "DistributedNodeManager",
    "NodeAgentServiceState",
    "NodeCapabilities",
    "NodeConnectivityState",
    "NodeHealthStatus",
    "NodePowerState",
    "WakeAttemptResult",
    "WakeCoordinator",
    # Recovery 07 Core
    "TaskState",
    "NodeCapability",
    "TaskAction",
    "NodeIdentity",
    "TaskRequest",
    "ExecutionReceipt",
    "VerificationVerdict",
    "TaskLifecycleEvent",
    "NodeSecurityManager",
    "ExecutionAdapterRegistry",
    "TaskVerifier",
    "TaskEventBus",
    "NodeAgent",
    "TaskOrchestrator",
    "NodeRegistry",
    "TaskGateway",
]
