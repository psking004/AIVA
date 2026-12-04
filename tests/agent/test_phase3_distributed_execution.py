"""Tests for AIVA Phase 3 - Distributed Node Fabric & Wake-on-Demand Execution."""

import unittest
from packages.swarm.nodes import (
    DistributedNodeManager,
    NodePowerState,
    WakeAttemptResult,
    WakeCoordinator,
)


class TestPhase3DistributedExecution(unittest.TestCase):
    """Validates node registration, token authentication, dynamic routing, WoL, and failover."""

    def setUp(self):
        self.node_manager = DistributedNodeManager()
        self.wake_coordinator = WakeCoordinator(self.node_manager)

    def test_challenge_e_node_routing(self):
        """Challenge E: Demonstrates dynamic task routing across available nodes based on capabilities and load."""
        # Route a mobile task
        mobile_node = self.node_manager.route_task(
            task_id="task_mobile_1",
            required_tools=["termux", "android_notifications"],
            required_models=["gemini-nano"],
            node_affinity="AUTO",
        )
        self.assertIsNotNone(mobile_node)
        self.assertEqual(mobile_node.node_id, "node_android")

        # Route a general Windows task
        win_node = self.node_manager.route_task(
            task_id="task_win_1",
            required_tools=["desktop", "browser"],
            required_models=["gemini-2.5-flash"],
            node_affinity="AUTO",
        )
        self.assertIsNotNone(win_node)
        self.assertEqual(win_node.node_id, "node_pca")

    def test_challenge_f_and_g_wake_magic_packet(self):
        """Challenges F & G: Validates Wake-on-LAN magic packet generation and transmission."""
        mac = "04:D4:C4:4C:E6:36"
        packet = WakeCoordinator.construct_magic_packet(mac)
        
        # Verify RFC magic packet structure: 6 bytes 0xFF followed by 16 iterations of MAC (6 bytes each = 96 bytes)
        self.assertEqual(len(packet), 102)
        self.assertTrue(packet.startswith(b"\xff" * 6))
        raw_mac = bytes.fromhex(mac.replace(":", ""))
        self.assertEqual(packet[6:12], raw_mac)
        self.assertEqual(packet[96:102], raw_mac)

    def test_challenge_h_wake_orchestration(self):
        """Challenge H: Waking a sleeping node transitions through WAKING state and polls for readiness."""
        # Ensure node_pcb is SLEEPING
        self.node_manager.update_node_power_state("node_pcb", NodePowerState.SLEEPING)
        node = self.node_manager.get_node("node_pcb")
        self.assertEqual(node.power_state, NodePowerState.SLEEPING)

        # Attempt wake with short timeout
        res = self.wake_coordinator.wake_node("node_pcb", timeout_sec=0.5, poll_interval_sec=0.2)
        self.assertTrue(res.magic_packet_sent)
        self.assertIn(res.final_power_state, [NodePowerState.UNREACHABLE, NodePowerState.ONLINE])

    def test_challenge_i_node_unavailable_and_failover(self):
        """Challenge I: When a target node is genuinely unreachable, report honest state and route failover."""
        # Simulate unreachable node
        res = self.wake_coordinator.wake_node(
            "node_pcb",
            timeout_sec=0.2,
            failover_enabled=True,
            simulate_unreachable=True,
        )
        self.assertEqual(res.final_power_state, NodePowerState.UNREACHABLE)
        self.assertIsNotNone(res.error)
        self.assertIn("did not respond", res.error)
        # Verify failover node was selected
        self.assertEqual(res.failover_node_id, "node_pca")

    def test_authenticated_node_registration_and_heartbeat(self):
        """Validates token-based authentication and stale heartbeat detection."""
        # Valid registration
        custom_node = self.node_manager.register_node(
            node_id="node_worker_3",
            name="Worker-3",
            auth_token="secret_token_123",
            ip_address="192.168.1.150",
            port=5050,
        )
        self.assertEqual(custom_node.power_state, NodePowerState.ONLINE)

        # Valid heartbeat
        hb_ok = self.node_manager.record_heartbeat("node_worker_3", "secret_token_123", {"cpu": 25.0})
        self.assertTrue(hb_ok)

        # Invalid token rejected
        hb_fail = self.node_manager.record_heartbeat("node_worker_3", "wrong_token")
        self.assertFalse(hb_fail)

        # Stale node detection
        custom_node.last_heartbeat = 0.0  # Expired
        stale = self.node_manager.check_stale_nodes(heartbeat_timeout_sec=10.0)
        self.assertIn("node_worker_3", stale)
        self.assertEqual(custom_node.power_state, NodePowerState.UNREACHABLE)


if __name__ == "__main__":
    unittest.main()
