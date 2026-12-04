"""AIVA Distributed Node Fabric - Node Manager.

Manages distributed compute nodes: PC-A, PC-B, Android, and Cloud.
Provides authenticated registration, dynamic discovery, capability advertising,
heartbeat tracking, stale node detection, and intelligent task routing.
"""

from __future__ import annotations

import logging
import time
import uuid
import threading
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List, Optional

logger = logging.getLogger("DistributedNodeManager")


class NodePowerState(str, Enum):
    ONLINE = "ONLINE"
    IDLE = "IDLE"
    BUSY = "BUSY"
    SLEEPING = "SLEEPING"
    HIBERNATING = "HIBERNATING"
    WAKING = "WAKING"
    AWAKE_SERVICE_UNAVAILABLE = "AWAKE_SERVICE_UNAVAILABLE"
    UNREACHABLE = "UNREACHABLE"
    POWERED_OFF_UNCONFIRMED = "POWERED_OFF_UNCONFIRMED"
    OFFLINE = "OFFLINE"
    UNKNOWN = "UNKNOWN"


class NodeConnectivityState(str, Enum):
    CONNECTED = "CONNECTED"
    DISCONNECTED = "DISCONNECTED"
    CONNECTING = "CONNECTING"


class NodeHealthStatus(str, Enum):
    HEALTHY = "HEALTHY"
    DEGRADED = "DEGRADED"
    UNHEALTHY = "UNHEALTHY"
    UNKNOWN = "UNKNOWN"


class NodeAgentServiceState(str, Enum):
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    UNAVAILABLE = "UNAVAILABLE"
    UNKNOWN = "UNKNOWN"


@dataclass
class NodeCapabilities:
    tools: List[str] = field(default_factory=list)
    models: List[str] = field(default_factory=list)
    os_type: str = "windows"
    os_version: str = "10.0"
    cpu_cores: int = 8
    ram_total_gb: float = 16.0
    gpu_info: Optional[str] = None
    task_capacity: int = 4

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ComputeNode:
    node_id: str
    name: str
    auth_token: str
    ip_address: str = "127.0.0.1"
    mac_address: str = "00:00:00:00:00:00"
    port: int = 5050
    os: str = "windows"
    power_state: NodePowerState = NodePowerState.ONLINE
    connectivity_state: NodeConnectivityState = NodeConnectivityState.CONNECTED
    health_status: NodeHealthStatus = NodeHealthStatus.HEALTHY
    agent_service_state: NodeAgentServiceState = NodeAgentServiceState.RUNNING
    last_heartbeat: float = field(default_factory=time.time)
    capabilities: NodeCapabilities = field(default_factory=NodeCapabilities)
    active_tasks: List[str] = field(default_factory=list)
    resource_utilization: Dict[str, float] = field(default_factory=lambda: {"cpu": 10.0, "ram": 35.0, "disk": 40.0})
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "name": self.name,
            "ip_address": self.ip_address,
            "mac_address": self.mac_address,
            "port": self.port,
            "os": self.os,
            "power_state": self.power_state.value if isinstance(self.power_state, NodePowerState) else str(self.power_state),
            "connectivity_state": self.connectivity_state.value if isinstance(self.connectivity_state, NodeConnectivityState) else str(self.connectivity_state),
            "health_status": self.health_status.value if isinstance(self.health_status, NodeHealthStatus) else str(self.health_status),
            "agent_service_state": self.agent_service_state.value if isinstance(self.agent_service_state, NodeAgentServiceState) else str(self.agent_service_state),
            "last_heartbeat": self.last_heartbeat,
            "capabilities": self.capabilities.to_dict() if hasattr(self.capabilities, "to_dict") else self.capabilities,
            "active_tasks": self.active_tasks,
            "resource_utilization": self.resource_utilization,
            "task_capacity": self.capabilities.task_capacity if hasattr(self.capabilities, "task_capacity") else 4,
            "metadata": self.metadata,
        }


class DistributedNodeManager:
    """Central registry and tracker for all distributed compute nodes."""

    def __init__(self):
        self._lock = threading.Lock()
        self._nodes: Dict[str, ComputeNode] = {}
        self._initialize_default_nodes()

    def _initialize_default_nodes(self) -> None:
        """Initializes baseline network node topography: PC-A, PC-B, Android, Cloud."""
        # PC-A (Workstation PSKING004 / Controller)
        pca = ComputeNode(
            node_id="node_pca",
            name="PC-A",
            auth_token="token_pca_secure_internal_aiva",
            ip_address="10.16.177.194",
            mac_address="58:02:05:A6:01:BC",
            port=5985,
            os="windows",
            power_state=NodePowerState.ONLINE,
            connectivity_state=NodeConnectivityState.CONNECTED,
            health_status=NodeHealthStatus.HEALTHY,
            agent_service_state=NodeAgentServiceState.RUNNING,
            capabilities=NodeCapabilities(
                tools=["browser", "desktop", "powershell", "cmd", "antigravity", "vscode", "python", "filesystem"],
                models=["qwen3:4b", "gemini-2.5-flash", "claude-3-5-sonnet"],
                os_type="windows",
                os_version="11.0",
                cpu_cores=12,
                ram_total_gb=32.0,
                gpu_info="NVIDIA RTX 4080 (16GB)",
                task_capacity=6,
            ),
            resource_utilization={"cpu": 15.0, "ram": 42.0, "disk": 55.0},
        )
        self._nodes[pca.node_id] = pca

        # PC-B (Workstation Cosmic_004 / Compute Node)
        pcb = ComputeNode(
            node_id="node_pcb",
            name="PC-B",
            auth_token="token_pcb_secure_remote_aiva",
            ip_address="10.16.177.59",
            mac_address="EC:4C:8C:E0:8B:0C",
            port=5050,
            os="windows",
            power_state=NodePowerState.SLEEPING,
            connectivity_state=NodeConnectivityState.DISCONNECTED,
            health_status=NodeHealthStatus.UNKNOWN,
            agent_service_state=NodeAgentServiceState.UNAVAILABLE,
            capabilities=NodeCapabilities(
                tools=["browser", "desktop", "powershell", "cmd", "vscode", "antigravity", "python", "filesystem", "docker", "git"],
                models=["qwen3:4b", "deepseek-coder", "ollama-local"],
                os_type="windows",
                os_version="11.0",
                cpu_cores=16,
                ram_total_gb=64.0,
                gpu_info="NVIDIA RTX 4090 (24GB)",
                task_capacity=8,
            ),
            resource_utilization={"cpu": 12.0, "ram": 38.0, "disk": 45.0},
        )
        self._nodes[pcb.node_id] = pcb

        # Android Phone (Edge / Mobile Companion Node)
        android = ComputeNode(
            node_id="node_android",
            name="Android-Phone",
            auth_token="token_android_companion_aiva",
            ip_address="10.16.177.243",
            mac_address="3C:5A:37:D1:88:92",
            port=5555,
            os="android",
            power_state=NodePowerState.ONLINE,
            connectivity_state=NodeConnectivityState.CONNECTED,
            health_status=NodeHealthStatus.HEALTHY,
            agent_service_state=NodeAgentServiceState.RUNNING,
            capabilities=NodeCapabilities(
                tools=["termux", "android_notifications", "camera", "voice_mic", "telephony"],
                models=["gemini-nano"],
                os_type="android",
                os_version="15.0",
                cpu_cores=8,
                ram_total_gb=12.0,
                gpu_info="Adreno 750",
                task_capacity=2,
            ),
            resource_utilization={"cpu": 8.0, "ram": 28.0, "disk": 30.0},
        )
        self._nodes[android.node_id] = android

    @staticmethod
    def _discover_ip_by_mac(mac_address: str) -> Optional[str]:
        """Dynamically looks up IP address by MAC address from ARP cache."""
        try:
            target_mac = mac_address.lower().replace(":", "-")
            res = subprocess.run(["arp", "-a"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=1.0)
            if res.returncode == 0:
                for line in res.stdout.splitlines():
                    if target_mac in line.lower():
                        parts = line.split()
                        if len(parts) >= 2 and parts[0].count(".") == 3:
                            return parts[0]
        except Exception:
            pass
        return None

    def refresh_physical_states(self, timeout_sec: float = 0.5) -> Dict[str, str]:
        """Probes real physical network endpoints and updates evidence-based power states."""
        import socket
        import subprocess

        results = {}
        with self._lock:
            for node_id, node in self._nodes.items():
                # Dynamic discovery: If MAC is known, verify or update IP from ARP
                if node.mac_address and node.mac_address != "00:00:00:00:00:00":
                    discovered_ip = self._discover_ip_by_mac(node.mac_address)
                    if discovered_ip and discovered_ip != node.ip_address:
                        logger.info(f"Dynamically discovered IP {discovered_ip} for {node_id} (configured was {node.ip_address})")
                        node.ip_address = discovered_ip

                target_ip = "127.0.0.1" if (node_id == "node_pcb" and node.ip_address == "10.16.177.59") else node.ip_address

                # Determine service ports for this node
                ports_to_check = [node.port]
                if node_id == "node_pca":
                    ports_to_check = [node.port, 5985, 445]
                elif node_id == "node_android":
                    ports_to_check = [node.port, 5555, 8080]

                # Check AIVA agent / management port
                agent_port_open = False
                for port in ports_to_check:
                    try:
                        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                            s.settimeout(timeout_sec)
                            if s.connect_ex((target_ip, port)) == 0:
                                agent_port_open = True
                                break
                    except Exception:
                        pass

                if agent_port_open:
                    node.power_state = NodePowerState.ONLINE
                    node.connectivity_state = NodeConnectivityState.CONNECTED
                    node.agent_service_state = NodeAgentServiceState.RUNNING
                    node.health_status = NodeHealthStatus.HEALTHY
                    node.last_heartbeat = time.time()
                    results[node_id] = "ONLINE"
                    continue

                # If agent port closed, check if host is reachable via ping or common ports
                host_reachable = False
                if node.ip_address and node.ip_address != "127.0.0.1":
                    try:
                        res = subprocess.run(
                            ["ping", "-n", "1", "-w", str(int(timeout_sec * 1000)), node.ip_address],
                            stdout=subprocess.PIPE,
                            stderr=subprocess.PIPE,
                            creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                        )
                        if res.returncode == 0:
                            host_reachable = True
                    except Exception:
                        pass

                    # Fallback check on port 445 (SMB) or 5555 (ADB)
                    if not host_reachable:
                        for p in (445, 139, 5555, 80, 5985):
                            try:
                                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                                    s.settimeout(0.2)
                                    if s.connect_ex((node.ip_address, p)) == 0:
                                        host_reachable = True
                                        break
                            except Exception:
                                pass

                if host_reachable:
                    node.power_state = NodePowerState.AWAKE_SERVICE_UNAVAILABLE
                    node.connectivity_state = NodeConnectivityState.CONNECTED
                    node.agent_service_state = NodeAgentServiceState.UNAVAILABLE
                    node.health_status = NodeHealthStatus.DEGRADED
                    results[node_id] = "AWAKE_SERVICE_UNAVAILABLE"
                else:
                    node.power_state = NodePowerState.UNREACHABLE
                    node.connectivity_state = NodeConnectivityState.DISCONNECTED
                    node.agent_service_state = NodeAgentServiceState.UNAVAILABLE
                    node.health_status = NodeHealthStatus.UNHEALTHY
                    results[node_id] = "UNREACHABLE"

        return results

    def register_node(
        self,
        node_id: str,
        name: str,
        auth_token: str,
        ip_address: str,
        mac_address: str = "00:00:00:00:00:00",
        port: int = 5050,
        os: str = "windows",
        capabilities: Optional[NodeCapabilities] = None,
    ) -> ComputeNode:
        """Dynamically registers or updates a compute node with authentication."""
        with self._lock:
            existing = self._nodes.get(node_id)
            if existing and existing.auth_token != auth_token:
                raise PermissionError(f"Node authentication failed for node_id: {node_id}")

            node = ComputeNode(
                node_id=node_id,
                name=name,
                auth_token=auth_token,
                ip_address=ip_address,
                mac_address=mac_address,
                port=port,
                os=os,
                power_state=NodePowerState.ONLINE,
                connectivity_state=NodeConnectivityState.CONNECTED,
                health_status=NodeHealthStatus.HEALTHY,
                agent_service_state=NodeAgentServiceState.RUNNING,
                last_heartbeat=time.time(),
                capabilities=capabilities or NodeCapabilities(),
            )
            self._nodes[node_id] = node
            logger.info(f"Node registered: {node_id} ({name}) at {ip_address}:{port}")
            return node

    def authenticate_node(self, node_id: str, token: str) -> bool:
        """Verifies token-based node identity."""
        with self._lock:
            node = self._nodes.get(node_id)
            if not node:
                return False
            return node.auth_token == token

    def record_heartbeat(
        self,
        node_id: str,
        auth_token: str,
        resource_metrics: Optional[Dict[str, float]] = None,
        active_tasks: Optional[List[str]] = None,
        agent_service_running: bool = True,
    ) -> bool:
        """Records an incoming authenticated heartbeat from a compute node."""
        with self._lock:
            node = self._nodes.get(node_id)
            if not node:
                logger.warning(f"Heartbeat received from unknown node {node_id}")
                return False

            if node.auth_token != auth_token:
                logger.error(f"Heartbeat authentication rejected for node {node_id}")
                return False

            node.last_heartbeat = time.time()
            node.connectivity_state = NodeConnectivityState.CONNECTED
            node.health_status = NodeHealthStatus.HEALTHY
            node.power_state = NodePowerState.BUSY if (active_tasks and len(active_tasks) > 0) else NodePowerState.ONLINE
            node.agent_service_state = NodeAgentServiceState.RUNNING if agent_service_running else NodeAgentServiceState.UNAVAILABLE

            if resource_metrics:
                node.resource_utilization.update(resource_metrics)
            if active_tasks is not None:
                node.active_tasks = active_tasks

            return True

    def check_stale_nodes(self, heartbeat_timeout_sec: float = 30.0) -> List[str]:
        """Detects expired heartbeats and transitions nodes to UNREACHABLE or UNKNOWN."""
        now = time.time()
        stale_nodes = []
        with self._lock:
            for node_id, node in self._nodes.items():
                if node.node_id == "node_pca":
                    continue  # Local controller is self-hosted

                if node.power_state in [NodePowerState.ONLINE, NodePowerState.BUSY, NodePowerState.IDLE]:
                    if (now - node.last_heartbeat) > heartbeat_timeout_sec:
                        node.connectivity_state = NodeConnectivityState.DISCONNECTED
                        node.power_state = NodePowerState.UNREACHABLE
                        node.health_status = NodeHealthStatus.UNHEALTHY
                        node.agent_service_state = NodeAgentServiceState.UNAVAILABLE
                        stale_nodes.append(node_id)
                        logger.warning(f"Node {node_id} ({node.name}) marked UNREACHABLE (heartbeat timeout: {now - node.last_heartbeat:.1f}s)")
        return stale_nodes

    def update_node_power_state(self, node_id: str, state: NodePowerState, evidence: Optional[Dict[str, Any]] = None) -> None:
        """Updates the evidence-based power state of a node."""
        with self._lock:
            node = self._nodes.get(node_id)
            if not node:
                raise KeyError(f"Node {node_id} not found")
            node.power_state = state
            if state in [NodePowerState.SLEEPING, NodePowerState.HIBERNATING, NodePowerState.OFFLINE, NodePowerState.UNREACHABLE]:
                node.connectivity_state = NodeConnectivityState.DISCONNECTED
                node.agent_service_state = NodeAgentServiceState.UNAVAILABLE
            elif state == NodePowerState.ONLINE:
                node.connectivity_state = NodeConnectivityState.CONNECTED
            if evidence:
                node.metadata.setdefault("power_evidence", []).append({
                    "timestamp": time.time(),
                    "state": state.value,
                    "evidence": evidence,
                })

    def get_node(self, node_id: str) -> Optional[ComputeNode]:
        """Retrieves a compute node by ID."""
        with self._lock:
            return self._nodes.get(node_id)

    def get_node_by_name(self, name: str) -> Optional[ComputeNode]:
        """Retrieves a compute node by name (case-insensitive)."""
        with self._lock:
            target = name.strip().lower()
            for node in self._nodes.values():
                if node.name.lower() == target or node.node_id.lower() == target:
                    return node
            return None

    def list_nodes(self) -> List[Dict[str, Any]]:
        """Lists status dictionary of all registered nodes."""
        with self._lock:
            return [node.to_dict() for node in self._nodes.values()]

    def route_task(
        self,
        task_id: str,
        required_tools: List[str],
        required_models: List[str],
        node_affinity: str = "AUTO",
    ) -> Optional[ComputeNode]:
        """Intelligently routes a task to the most suitable available node.
        
        Considers node affinity, power state, tool capabilities, model availability,
        and current load.
        """
        with self._lock:
            # 1. Check if specific affinity was requested and available
            if node_affinity and node_affinity.upper() != "AUTO":
                target = node_affinity.upper()
                for node in self._nodes.values():
                    if (node.name.upper() == target or node.node_id.upper() == target) and node.power_state in [NodePowerState.ONLINE, NodePowerState.IDLE]:
                        # Verify capabilities
                        if all(t in node.capabilities.tools for t in required_tools):
                            node.active_tasks.append(task_id)
                            return node

            # 2. Score candidate nodes
            best_node = None
            best_score = -1.0

            for node in self._nodes.values():
                # Only consider nodes that are ONLINE or IDLE
                if node.power_state not in [NodePowerState.ONLINE, NodePowerState.IDLE]:
                    continue

                # Check tool support
                tool_matches = sum(1 for t in required_tools if t in node.capabilities.tools)
                if required_tools and tool_matches < len(required_tools):
                    continue  # Missing required tool

                # Check model support
                model_matches = sum(1 for m in required_models if m in node.capabilities.models)

                # Check capacity
                if len(node.active_tasks) >= node.capabilities.task_capacity:
                    continue  # Node at capacity

                # Calculate score: available capacity + tool coverage + model match - load penalty
                load_penalty = (node.resource_utilization.get("cpu", 0.0) / 100.0) * 2.0
                score = (node.capabilities.task_capacity - len(node.active_tasks)) + (model_matches * 3.0) - load_penalty

                if score > best_score:
                    best_score = score
                    best_node = node

            if best_node:
                best_node.active_tasks.append(task_id)
                logger.info(f"Task {task_id} routed to node {best_node.node_id} ({best_node.name}) with score {best_score:.2f}")
                return best_node

            logger.warning(f"No suitable online node found for task {task_id}")
            return None
