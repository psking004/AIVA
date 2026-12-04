"""AIVA Swarm Specialist Agent Registry.

Centralized thread-safe registry maintaining full specifications and live availability
for the 14 specialist swarm agents:
1.  Strategic Planner (agent_strategic_planner)
2.  Researcher (agent_researcher)
3.  Architect (agent_architect)
4.  Coder (agent_coder)
5.  Debugger (agent_debugger)
6.  Tester (agent_tester)
7.  Security Auditor (agent_security)
8.  Desktop Specialist (agent_desktop)
9.  Voice Specialist (agent_voice)
10. Android Specialist (agent_android)
11. Infrastructure Supervisor (agent_infra)
12. Deployment Specialist (agent_deployment)
13. Code Reviewer (agent_reviewer)
14. Adaptive Memory Specialist (agent_memory)

Tracks runtime availability (IDLE, BUSY, DRAINING, OFFLINE), execution status,
concurrency limits, health metrics, and default-deny permission boundaries.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.swarm.registry.agent_definitions import (
    AgentDefinition,
    get_specialist_agent_catalog,
)

logger = logging.getLogger("SwarmAgentRegistry")


class AgentAvailability(str, Enum):
    IDLE = "IDLE"
    BUSY = "BUSY"
    DRAINING = "DRAINING"
    OFFLINE = "OFFLINE"


class AgentExecutionStatus(str, Enum):
    READY = "READY"
    EXECUTING = "EXECUTING"
    COOLING_DOWN = "COOLING_DOWN"
    ERROR = "ERROR"


@dataclass
class AgentHealthInfo:
    """Live health and performance telemetry for a specialist agent."""
    successful_invocations: int = 0
    failed_invocations: int = 0
    average_latency_seconds: float = 0.0
    last_error: Optional[str] = None
    last_seen: float = field(default_factory=time.time)

    @property
    def total_invocations(self) -> int:
        return self.successful_invocations + self.failed_invocations

    @property
    def success_rate(self) -> float:
        if self.total_invocations == 0:
            return 1.0
        return self.successful_invocations / self.total_invocations

    def record_success(self, duration_seconds: float) -> None:
        self.successful_invocations += 1
        self.last_seen = time.time()
        # Exponential moving average for latency
        if self.average_latency_seconds == 0.0:
            self.average_latency_seconds = duration_seconds
        else:
            self.average_latency_seconds = (0.8 * self.average_latency_seconds) + (0.2 * duration_seconds)

    def record_failure(self, error: str, duration_seconds: float = 0.0) -> None:
        self.failed_invocations += 1
        self.last_error = error
        self.last_seen = time.time()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "successful_invocations": self.successful_invocations,
            "failed_invocations": self.failed_invocations,
            "total_invocations": self.total_invocations,
            "average_latency_seconds": round(self.average_latency_seconds, 3),
            "success_rate": round(self.success_rate, 3),
            "last_error": self.last_error,
            "last_seen": self.last_seen,
        }


@dataclass
class SwarmAgentProfile:
    """Complete specification and live runtime state for a swarm agent."""
    agent_id: str
    name: str
    description: str = ""
    responsibilities: List[str] = field(default_factory=list)
    supported_capabilities: List[str] = field(default_factory=list)
    required_tools: List[str] = field(default_factory=list)
    model_requirements: Dict[str, Any] = field(default_factory=dict)
    resource_requirements: Dict[str, Any] = field(default_factory=dict)
    permissions: List[str] = field(default_factory=list)
    availability: AgentAvailability = AgentAvailability.IDLE
    execution_status: AgentExecutionStatus = AgentExecutionStatus.READY
    current_workload: int = 0
    max_concurrency: int = 2
    health: AgentHealthInfo = field(default_factory=AgentHealthInfo)
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def active_workloads(self) -> int:
        return self.current_workload

    @property
    def tools(self) -> List[str]:
        return self.required_tools

    @property
    def capabilities(self) -> List[str]:
        return self.supported_capabilities

    @property
    def role(self) -> str:
        return self.name

    @property
    def assigned_node_id(self) -> str:
        return self.metadata.get("assigned_node_id", "AUTO")

    def can_accept_workload(self) -> bool:
        if self.availability not in (AgentAvailability.IDLE, AgentAvailability.BUSY):
            return False
        if self.execution_status == AgentExecutionStatus.ERROR:
            return False
        return self.current_workload < self.max_concurrency

    def has_capability(self, capability: str) -> bool:
        return capability.lower() in [c.lower() for c in self.supported_capabilities]

    def has_tool(self, tool_name: str) -> bool:
        return tool_name.lower() in [t.lower() for t in self.required_tools]

    def has_permission(self, permission: str) -> bool:
        return permission.lower() in [p.lower() for p in self.permissions]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "name": self.name,
            "description": self.description,
            "responsibilities": self.responsibilities,
            "supported_capabilities": self.supported_capabilities,
            "required_tools": self.required_tools,
            "model_requirements": self.model_requirements,
            "resource_requirements": self.resource_requirements,
            "permissions": self.permissions,
            "availability": self.availability.value,
            "execution_status": self.execution_status.value,
            "current_workload": self.current_workload,
            "max_concurrency": self.max_concurrency,
            "health": self.health.to_dict(),
            "metadata": self.metadata,
        }


# Capability mapping dictionary mapping functional areas to specialist agents
DEFAULT_CAPABILITY_MAPPINGS = {
    "planning": ["agent_strategic_planner"],
    "strategic_planning": ["agent_strategic_planner"],
    "research": ["agent_researcher"],
    "architecture": ["agent_architect"],
    "architecture_design": ["agent_architect"],
    "coding": ["agent_coder", "agent_debugger"],
    "code_generation": ["agent_coder"],
    "debugging": ["agent_debugger"],
    "testing": ["agent_tester"],
    "test_engineering": ["agent_tester"],
    "security": ["agent_security"],
    "security_audit": ["agent_security"],
    "desktop": ["agent_desktop"],
    "voice": ["agent_voice"],
    "android": ["agent_android"],
    "infrastructure": ["agent_infra"],
    "process_supervision": ["agent_infra"],
    "deployment": ["agent_deployment"],
    "review": ["agent_reviewer"],
    "code_review": ["agent_reviewer"],
    "memory": ["agent_memory"],
    # Distributed node capabilities
    "application_launch": ["agent_desktop", "agent_infra"],
    "system_info": ["agent_infra", "agent_security"],
    "file_operations": ["agent_coder", "agent_researcher", "agent_infra"],
    "gpu_compute": ["agent_coder", "agent_researcher"],
    "cuda_acceleration": ["agent_coder", "agent_researcher"],
}


class SwarmAgentRegistry:
    """Thread-safe centralized registry for swarm specialist agents."""

    def __init__(self, auto_seed: bool = True):
        self._agents: Dict[str, SwarmAgentProfile] = {}
        self._lock = threading.RLock()
        if auto_seed:
            self._seed_default_agents()

    def _seed_default_agents(self) -> None:
        """Seeds the registry from the 14 specialist agent definitions."""
        catalog = get_specialist_agent_catalog()
        for agent_id, defn in catalog.items():
            caps = []
            for cap_name, agent_list in DEFAULT_CAPABILITY_MAPPINGS.items():
                if agent_id in agent_list:
                    caps.append(cap_name)

            responsibilities = [defn.description]
            model_reqs = {
                "preferred_models": defn.model_preference,
                "timeout_seconds": defn.timeout_seconds,
            }

            profile = SwarmAgentProfile(
                agent_id=defn.agent_id,
                name=defn.role,
                description=defn.description,
                responsibilities=responsibilities,
                supported_capabilities=caps,
                required_tools=list(defn.available_tools),
                model_requirements=model_reqs,
                resource_requirements=dict(defn.resource_requirements),
                permissions=list(defn.permissions),
                availability=AgentAvailability.IDLE,
                execution_status=AgentExecutionStatus.READY,
                max_concurrency=3 if defn.agent_id == "agent_coder" else 2,
            )
            self._agents[agent_id] = profile
        logger.info(f"SwarmAgentRegistry seeded with {len(self._agents)} specialist agents.")

    def register_agent(self, profile: SwarmAgentProfile) -> bool:
        with self._lock:
            self._agents[profile.agent_id] = profile
            logger.info(f"Registered agent [{profile.agent_id}] ({profile.name})")
            return True

    def unregister_agent(self, agent_id: str) -> bool:
        with self._lock:
            if agent_id in self._agents:
                del self._agents[agent_id]
                return True
            return False

    def get_agent(self, agent_id: str) -> Optional[SwarmAgentProfile]:
        with self._lock:
            return self._agents.get(agent_id)

    def get_agent_profile(self, agent_id: str) -> Optional[SwarmAgentProfile]:
        """Convenience alias for get_agent."""
        return self.get_agent(agent_id)

    def get_all_agents(self) -> Dict[str, SwarmAgentProfile]:
        """Returns snapshot dictionary of all registered agents."""
        with self._lock:
            return dict(self._agents)

    def list_agents(self, availability: Optional[AgentAvailability] = None) -> List[SwarmAgentProfile]:
        with self._lock:
            if availability:
                return [a for a in self._agents.values() if a.availability == availability]
            return list(self._agents.values())

    def find_agents_for_capability(self, capability: str) -> List[SwarmAgentProfile]:
        """Returns all agents supporting the requested capability, sorted by availability and workload."""
        clean_cap = capability.strip().lower()
        with self._lock:
            candidates = [
                a for a in self._agents.values()
                if a.has_capability(clean_cap) and a.can_accept_workload()
            ]
            if not candidates:
                candidates = [
                    a for a in self._agents.values()
                    if (clean_cap in [t.lower() for t in a.required_tools] or clean_cap in a.description.lower())
                    and a.can_accept_workload()
                ]
            candidates.sort(key=lambda a: (a.current_workload, -a.health.success_rate))
            return candidates

    def find_agents_by_capability(self, capability: str) -> List[SwarmAgentProfile]:
        """Convenience alias for find_agents_for_capability."""
        return self.find_agents_for_capability(capability)

    def get_best_agent_for_capability(self, capability: str) -> Optional[SwarmAgentProfile]:
        """Returns the single best available agent supporting the capability, or None."""
        matches = self.find_agents_for_capability(capability)
        return matches[0] if matches else None

    def set_availability(self, agent_id: str, availability: AgentAvailability) -> bool:
        with self._lock:
            agent = self._agents.get(agent_id)
            if agent:
                agent.availability = availability
                agent.health.last_seen = time.time()
                return True
            return False

    def set_agent_availability(self, agent_id: str, availability: AgentAvailability) -> bool:
        return self.set_availability(agent_id, availability)

    def set_execution_status(self, agent_id: str, status: AgentExecutionStatus) -> bool:
        with self._lock:
            agent = self._agents.get(agent_id)
            if agent:
                agent.execution_status = status
                agent.health.last_seen = time.time()
                return True
            return False

    def acquire_workload(self, agent_id: str) -> bool:
        """Atomically increments workload if agent has capacity."""
        with self._lock:
            agent = self._agents.get(agent_id)
            if not agent or not agent.can_accept_workload():
                return False
            agent.current_workload += 1
            agent.availability = AgentAvailability.BUSY
            agent.execution_status = AgentExecutionStatus.EXECUTING
            return True

    def release_workload(
        self,
        agent_id: str,
        success: bool = True,
        duration_seconds: float = 0.0,
        error: Optional[str] = None,
    ) -> None:
        """Atomically releases workload and records telemetry."""
        with self._lock:
            agent = self._agents.get(agent_id)
            if not agent:
                return
            agent.current_workload = max(0, agent.current_workload - 1)
            if agent.current_workload == 0:
                agent.availability = AgentAvailability.IDLE
                agent.execution_status = AgentExecutionStatus.READY

            if success:
                agent.health.record_success(duration_seconds)
            else:
                agent.health.record_failure(error or "Execution failed", duration_seconds)
                if agent.health.failed_invocations >= 5 and agent.health.success_rate < 0.2:
                    agent.execution_status = AgentExecutionStatus.ERROR

    def check_authorization(self, agent_id: str, requested_tool: str, requested_permission: str) -> Tuple[bool, Optional[str]]:
        """Enforces default-deny authorization: agents cannot independently bypass permissions."""
        with self._lock:
            agent = self._agents.get(agent_id)
            if not agent:
                return False, f"AGENT_NOT_REGISTERED: {agent_id}"

            if requested_tool and not agent.has_tool(requested_tool):
                return False, f"TOOL_UNAUTHORIZED: Agent '{agent_id}' does not possess tool '{requested_tool}'"

            if requested_permission and not agent.has_permission(requested_permission):
                return False, f"PERMISSION_DENIED: Agent '{agent_id}' lacks permission '{requested_permission}'"

            return True, None
