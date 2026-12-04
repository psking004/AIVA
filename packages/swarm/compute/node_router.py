"""AIVA Distributed Compute Router.

Routes swarm subtasks to available physical compute nodes (PC-A, PC-B) based on:
- Hardware capabilities (NVIDIA RTX 3050 GPU on PC-A vs Intel Iris Xe on PC-B)
- CPU core count (16 cores on PC-A vs 12 cores on PC-B)
- Node health, heartbeats, and current workload
- Strict explicit-affinity routing with zero silent fallback
- Authenticated dispatch through TaskOrchestrator with independent TaskVerifier verification.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from packages.swarm.nodes.auth import NodeSecurityManager
from packages.swarm.nodes.orchestrator import NodeRegistry, TaskOrchestrator
from packages.swarm.nodes.protocol import NodeIdentity, TaskState
from packages.swarm.orchestrator.task_planner import SubtaskDefinition

logger = logging.getLogger("DistributedComputeRouter")


@dataclass
class NodeHardwareProfile:
    """Hardware profile and accelerator metadata for known cluster nodes."""
    node_id: str
    hostname: str
    cpu_cores: int
    has_nvidia_gpu: bool
    gpu_model: Optional[str] = None
    vram_mb: int = 0
    total_ram_mb: int = 16384
    os_name: str = "windows"


# Hardware specs established in Recovery 07.1.2
CLUSTER_HARDWARE_SPECS = {
    "aiva-node-pc-a": NodeHardwareProfile(
        node_id="aiva-node-pc-a",
        hostname="psking004",
        cpu_cores=16,
        has_nvidia_gpu=True,
        gpu_model="NVIDIA GeForce RTX 3050 Laptop GPU",
        vram_mb=4096,
        total_ram_mb=16384,
    ),
    "aiva-node-pc-b": NodeHardwareProfile(
        node_id="aiva-node-pc-b",
        hostname="Cosmic_004",
        cpu_cores=12,
        has_nvidia_gpu=False,
        gpu_model="Intel Iris Xe Graphics",
        vram_mb=0,
        total_ram_mb=16384,
    ),
    "aiva-node-android": NodeHardwareProfile(
        node_id="aiva-node-android",
        hostname="I2405",
        cpu_cores=8,
        has_nvidia_gpu=False,
        gpu_model="Adreno 750",
        vram_mb=0,
        total_ram_mb=16384,
        os_name="android",
    ),
}


class DistributedComputeRouter:
    """Intelligently routes compute workloads across PC-A and PC-B."""

    def __init__(
        self,
        node_orchestrator: Optional[TaskOrchestrator] = None,
        node_registry: Optional[NodeRegistry] = None,
        security_manager: Optional[NodeSecurityManager] = None,
        task_orchestrator: Optional[TaskOrchestrator] = None,
    ):
        effective_orchestrator = node_orchestrator or task_orchestrator
        self.security = security_manager or NodeSecurityManager()
        self.orchestrator = effective_orchestrator or TaskOrchestrator(
            security_manager=self.security,
        )
        if node_registry is not None:
            self.registry = node_registry
            self.orchestrator.registry = node_registry
        else:
            self.registry = self.orchestrator.registry

    def select_node_for_task(
        self,
        capability: str,
        action: str,
        node_affinity: str = "AUTO",
        requires_gpu: bool = False,
        min_cpu_cores: int = 1,
    ) -> Tuple[Optional[NodeIdentity], Optional[str]]:
        """Selects the best available cluster node for task execution."""
        clean_affinity = (node_affinity or "AUTO").strip().upper()

        # 1. Explicit Affinity: Zero silent fallback
        if clean_affinity not in ("AUTO", "ANY", ""):
            target_id = clean_affinity
            if clean_affinity == "PC-A":
                target_id = "aiva-node-pc-a"
            elif clean_affinity == "PC-B":
                target_id = "aiva-node-pc-b"
            elif clean_affinity in ("ANDROID", "MOBILE", "PHONE"):
                target_id = "aiva-node-android"

            node = self.registry.find_node(target_id)
            if not node:
                return None, f"EXPLICIT_ROUTING_FAILED: Target node '{clean_affinity}' ({target_id}) is not registered."
            if node.status != "online":
                return None, f"EXPLICIT_ROUTING_FAILED: Target node '{clean_affinity}' ({target_id}) is currently OFFLINE."
            return node, None

        # 2. Dynamic Selection (AUTO)
        online_nodes = [n for n in self.registry.list_nodes() if n.status == "online"]
        if not online_nodes:
            return None, "NO_ONLINE_NODES: No compute nodes currently registered and online."

        # Filter by capability if advertised
        capable_nodes = []
        for n in online_nodes:
            if not n.capabilities or capability in n.capabilities:
                capable_nodes.append(n)

        if not capable_nodes:
            capable_nodes = online_nodes

        # 3. GPU requirement check: Route to PC-A if NVIDIA GPU is needed
        if requires_gpu or "gpu" in capability.lower() or "cuda" in capability.lower():
            gpu_candidates = []
            for n in capable_nodes:
                spec = CLUSTER_HARDWARE_SPECS.get(n.node_id)
                if spec and spec.has_nvidia_gpu:
                    gpu_candidates.append(n)
            if gpu_candidates:
                capable_nodes = gpu_candidates
            else:
                return None, "GPU_RESOURCE_UNAVAILABLE: Task requires NVIDIA GPU, but PC-A is offline."

        # 4. CPU core requirement check
        if min_cpu_cores > 1:
            core_candidates = []
            for n in capable_nodes:
                spec = CLUSTER_HARDWARE_SPECS.get(n.node_id)
                if spec and spec.cpu_cores >= min_cpu_cores:
                    core_candidates.append(n)
            if core_candidates:
                capable_nodes = core_candidates

        # 5. Workload balancing: pick node with lowest workload
        capable_nodes.sort(key=lambda n: n.current_workload)
        selected = capable_nodes[0]
        logger.info(
            f"Selected compute node [{selected.node_id}] for capability '{capability}', action '{action}'. "
            f"Workload: {selected.current_workload}"
        )
        return selected, None

    def select_node_for_subtask(self, subtask: SubtaskDefinition) -> NodeIdentity:
        """Helper that resolves a SubtaskDefinition or raises ValueError if routing fails."""
        requires_gpu = "gpu" in subtask.required_capability.lower() or "cuda" in subtask.required_capability.lower()
        node, err = self.select_node_for_task(
            capability=subtask.required_capability,
            action=subtask.action,
            node_affinity=subtask.node_affinity,
            requires_gpu=requires_gpu,
        )
        if not node:
            raise ValueError(f"Routing error: {err}")
        return node

    def get_node_status_summary(self) -> Dict[str, Any]:
        """Provides status and hardware summaries for all registered nodes."""
        nodes = self.registry.list_nodes()
        summary = {}
        for n in nodes:
            spec = CLUSTER_HARDWARE_SPECS.get(n.node_id)
            summary[n.node_id] = {
                "hostname": n.hostname,
                "transport_url": n.transport_url,
                "status": n.status,
                "current_workload": n.current_workload,
                "has_gpu": spec.has_nvidia_gpu if spec else False,
                "gpu_model": spec.gpu_model if spec else None,
                "cpu_cores": spec.cpu_cores if spec else 0,
            }
        return summary

    def dispatch_remote_task(
        self,
        capability: str,
        action: str,
        parameters: Dict[str, Any],
        target_node: str = "AUTO",
        timeout_seconds: int = 20,
        requires_gpu: bool = False,
    ) -> Dict[str, Any]:
        """Dispatches a task through the central orchestrator and verifies physical execution."""
        selected_node, route_err = self.select_node_for_task(
            capability=capability,
            action=action,
            node_affinity=target_node,
            requires_gpu=requires_gpu,
        )
        if not selected_node:
            return {
                "task_id": f"err_{int(time.time()*1000)}",
                "status": "failed",
                "state": TaskState.FAILED.value,
                "error": route_err or "ROUTING_FAILED",
                "receipt": None,
                "verification": None,
            }

        target_id = selected_node.node_id
        result = self.orchestrator.dispatch_task(
            capability=capability,
            action=action,
            parameters=parameters,
            target_node=target_id,
            timeout_seconds=timeout_seconds,
        )
        return result
