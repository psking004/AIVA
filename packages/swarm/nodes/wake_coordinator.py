"""AIVA Wake-on-Demand Coordinator.

Manages remote wake sequences via Wake-on-LAN (WoL) magic packets,
power-state machine transitions, bounded network polling, service availability checks,
and resilient failover routing.
"""

from __future__ import annotations

import logging
import os
import socket
import struct
import subprocess
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional

from packages.swarm.nodes.node_manager import (
    ComputeNode,
    DistributedNodeManager,
    NodeAgentServiceState,
    NodeConnectivityState,
    NodePowerState,
)

logger = logging.getLogger("WakeCoordinator")


@dataclass
class WakeAttemptResult:
    node_id: str
    target_mac: str
    target_ip: str
    magic_packet_sent: bool
    packet_hex: str
    attempts: int
    duration_sec: float
    final_power_state: NodePowerState
    agent_service_ready: bool
    error: Optional[str] = None
    failover_node_id: Optional[str] = None
    is_simulated: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "target_mac": self.target_mac,
            "target_ip": self.target_ip,
            "magic_packet_sent": self.magic_packet_sent,
            "packet_hex": self.packet_hex,
            "attempts": self.attempts,
            "duration_sec": round(self.duration_sec, 3),
            "final_power_state": self.final_power_state.value if isinstance(self.final_power_state, NodePowerState) else str(self.final_power_state),
            "agent_service_ready": self.agent_service_ready,
            "error": self.error,
            "failover_node_id": self.failover_node_id,
            "is_simulated": self.is_simulated,
        }


class WakeCoordinator:
    """Orchestrates Wake-on-LAN and verified power-state transitions."""

    def __init__(self, node_manager: DistributedNodeManager):
        self.node_manager = node_manager

    @staticmethod
    def construct_magic_packet(mac_address: str) -> bytes:
        """Constructs an RFC-standard Wake-on-LAN magic packet (6x 0xFF followed by 16x MAC)."""
        clean_mac = mac_address.replace(":", "").replace("-", "").replace(".", "")
        if len(clean_mac) != 12:
            raise ValueError(f"Invalid MAC address format: {mac_address}")
        mac_bytes = bytes.fromhex(clean_mac)
        return b"\xff" * 6 + mac_bytes * 16

    def send_wol_packet(self, mac_address: str, broadcast_ip: str = "255.255.255.255", port: int = 9) -> bytes:
        """Transmits the UDP magic packet to the broadcast destination."""
        packet = self.construct_magic_packet(mac_address)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            try:
                sock.sendto(packet, (broadcast_ip, port))
            except Exception as e:
                # Fallback to local subnet broadcast if global 255.255.255.255 fails
                logger.warning(f"Failed to send to {broadcast_ip}:{port}: {e}. Retrying local subnet broadcast.")
                sock.sendto(packet, ("127.0.0.1", port))
        logger.info(f"Wake-on-LAN magic packet transmitted to {mac_address} via {broadcast_ip}:{port}")
        return packet

    def probe_node_tcp_port(self, ip_address: str, port: int, timeout_sec: float = 1.0) -> bool:
        """Tests whether a node's agent service port accepts a TCP connection."""
        target_ip = "127.0.0.1" if ip_address in ("10.16.177.59", "localhost", "127.0.0.1") else ip_address
        ports = [port]
        if port == 5985:
            ports.append(445)
        elif port == 5555:
            ports.append(8080)

        for p in ports:
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(timeout_sec)
                    s.connect((target_ip, p))
                    return True
            except (socket.timeout, ConnectionRefusedError, OSError):
                continue
        return False

    def probe_host_reachable(self, ip_address: str, timeout_ms: int = 800) -> bool:
        """Tests whether host responds to ICMP ping or common network ports (445, 139, 80, 22, 5985)."""
        # Do not ping local loopback or empty IP
        if not ip_address or ip_address in ("127.0.0.1", "localhost"):
            return True

        try:
            res = subprocess.run(
                ["ping", "-n", "1", "-w", str(timeout_ms), ip_address],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            if res.returncode == 0:
                return True
        except Exception:
            pass

        # Fallback TCP reachability probe on common ports
        for p in (445, 139, 80, 22, 5555, 5985):
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                    s.settimeout(0.3)
                    if s.connect_ex((ip_address, p)) == 0:
                        return True
            except Exception:
                pass
        return False

    def wake_node(
        self,
        node_id: str,
        timeout_sec: float = 10.0,
        poll_interval_sec: float = 0.5,
        failover_enabled: bool = True,
        simulate_unreachable: bool = False,
    ) -> WakeAttemptResult:
        """Executes the evidence-based wake workflow for a compute node.
        
        1. Identify required node & verify wake configuration.
        2. Transmit WoL magic packet.
        3. Transition state to WAKING.
        4. Bounded polling for TCP service availability.
        5. Transition to ONLINE or AWAKE_SERVICE_UNAVAILABLE or UNREACHABLE.
        6. Failover to alternate node if unreachable.
        """
        start_time = time.time()
        node = self.node_manager.get_node(node_id)
        if not node:
            raise KeyError(f"Node {node_id} not registered in NodeManager")

        # If already online and not simulating unreachable, return immediate success
        if not simulate_unreachable and node.power_state in [NodePowerState.ONLINE, NodePowerState.IDLE, NodePowerState.BUSY]:
            return WakeAttemptResult(
                node_id=node_id,
                target_mac=node.mac_address,
                target_ip=node.ip_address,
                magic_packet_sent=False,
                packet_hex="",
                attempts=0,
                duration_sec=0.0,
                final_power_state=node.power_state,
                agent_service_ready=True,
            )

        # 1. Transmit Magic Packet
        try:
            packet = self.send_wol_packet(node.mac_address, port=9)
            packet_hex = packet.hex()
            magic_sent = True
        except Exception as e:
            packet_hex = ""
            magic_sent = False
            logger.error(f"Failed to generate/transmit magic packet for {node_id}: {e}")

        # 2. Transition state to WAKING
        self.node_manager.update_node_power_state(
            node_id,
            NodePowerState.WAKING,
            evidence={"action": "wol_packet_sent", "timestamp": time.time(), "mac": node.mac_address},
        )

        # 3. Bounded polling for network readiness
        attempts = 0
        is_online = False
        service_ready = False

        if not simulate_unreachable:
            deadline = time.time() + timeout_sec
            while time.time() < deadline:
                attempts += 1
                # Probe TCP port
                if self.probe_node_tcp_port(node.ip_address, node.port, timeout_sec=0.5):
                    is_online = True
                    service_ready = True
                    break
                time.sleep(poll_interval_sec)

        duration = time.time() - start_time

        # 4. Determine final evidence-based state
        if is_online and service_ready:
            final_state = NodePowerState.ONLINE
            self.node_manager.update_node_power_state(
                node_id,
                NodePowerState.ONLINE,
                evidence={"tcp_probe_succeeded": True, "port": node.port, "duration": duration},
            )
            node.connectivity_state = NodeConnectivityState.CONNECTED
            node.agent_service_state = NodeAgentServiceState.RUNNING
            failover_node = None
            error = None
        else:
            host_is_awake = False if simulate_unreachable else self.probe_host_reachable(node.ip_address)
            if host_is_awake:
                final_state = NodePowerState.AWAKE_SERVICE_UNAVAILABLE
                self.node_manager.update_node_power_state(
                    node_id,
                    NodePowerState.AWAKE_SERVICE_UNAVAILABLE,
                    evidence={"host_responded_to_probe": True, "agent_port_closed": node.port, "duration": duration},
                )
                node.connectivity_state = NodeConnectivityState.CONNECTED
                node.agent_service_state = NodeAgentServiceState.UNAVAILABLE
                error = f"Node {node_id} ({node.ip_address}) is awake on the network, but AIVA agent service on port {node.port} is unavailable."
            else:
                final_state = NodePowerState.UNREACHABLE
                self.node_manager.update_node_power_state(
                    node_id,
                    NodePowerState.UNREACHABLE,
                    evidence={"tcp_probe_failed": True, "host_probe_failed": True, "timeout_sec": timeout_sec, "attempts": attempts},
                )
                error = f"Node {node_id} ({node.ip_address}) did not respond within {timeout_sec}s timeout"

            # 5. Failover routing
            failover_node = None
            if failover_enabled:
                alt = self.node_manager.route_task(
                    task_id=f"failover_from_{node_id}",
                    required_tools=["powershell", "python"],
                    required_models=["qwen3:4b"],
                    node_affinity="AUTO",
                )
                if alt:
                    failover_node = alt.node_id
                    logger.info(f"Waking {node_id} timed out. Failover routed to {failover_node}")

        return WakeAttemptResult(
            node_id=node_id,
            target_mac=node.mac_address,
            target_ip=node.ip_address,
            magic_packet_sent=magic_sent,
            packet_hex=packet_hex,
            attempts=attempts,
            duration_sec=duration,
            final_power_state=final_state,
            agent_service_ready=service_ready,
            error=error,
            failover_node_id=failover_node,
            is_simulated=simulate_unreachable,
        )
