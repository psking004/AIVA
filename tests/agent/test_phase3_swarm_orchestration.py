"""Tests for AIVA Phase 3 - Swarm Orchestration & Task Graph DAG."""

import unittest
from packages.swarm.orchestrator.swarm_engine import SwarmOrchestrator
from packages.swarm.orchestrator.task_graph import (
    GraphNodeStatus,
    TaskDependencyGraph,
    TaskGraphNode,
)


class TestPhase3SwarmOrchestration(unittest.TestCase):
    """Validates multi-agent decomposition, dependency tracking, parallel execution, and conflict detection."""

    def setUp(self):
        self.orchestrator = SwarmOrchestrator()

    def test_challenge_a_multi_agent_complex_task(self):
        """Challenge A: Assigns a complex task requiring at least 3 distinct capabilities.
        
        Demonstrates dynamic decomposition, dependency handling, execution, and verification.
        """
        graph = TaskDependencyGraph(root_task_id="chal_a_root")
        
        # Node 1: Research (agent_researcher)
        n1 = TaskGraphNode(
            task_id="chal_a_step1",
            name="Research Architecture",
            objective="Analyze repository architecture components",
            assigned_agent="agent_researcher",
            assigned_node="node_pca",
            dependencies=[],
            priority=3,
        )
        # Node 2: Implementation (agent_coder)
        n2 = TaskGraphNode(
            task_id="chal_a_step2",
            name="Code Implementation",
            objective="Implement core module based on research",
            assigned_agent="agent_coder",
            assigned_node="node_pca",
            dependencies=["chal_a_step1"],
            priority=2,
        )
        # Node 3: Verification (agent_reviewer)
        n3 = TaskGraphNode(
            task_id="chal_a_step3",
            name="Review and Verification",
            objective="Review code implementation quality and test outputs",
            assigned_agent="agent_reviewer",
            assigned_node="node_pca",
            dependencies=["chal_a_step2"],
            priority=1,
        )

        graph.add_node(n1)
        graph.add_node(n2)
        graph.add_node(n3)

        result = self.orchestrator.execute_task_graph(graph, max_concurrency=2)
        
        self.assertTrue(result["success"])
        self.assertEqual(result["final_state"], "COMPLETED_VERIFIED")
        self.assertEqual(result["graph_summary"]["completed"], 3)
        self.assertEqual(result["graph_summary"]["failed"], 0)

    def test_challenge_b_parallel_execution(self):
        """Challenge B: Executes at least two independent subtasks concurrently."""
        graph = TaskDependencyGraph(root_task_id="chal_b_root")

        # Two independent tasks that can run in parallel
        n1 = TaskGraphNode(
            task_id="chal_b_p1",
            name="Parallel Branch 1",
            objective="Gather security requirements",
            assigned_agent="agent_security",
            assigned_node="node_pca",
            dependencies=[],
        )
        n2 = TaskGraphNode(
            task_id="chal_b_p2",
            name="Parallel Branch 2",
            objective="Gather performance benchmarks",
            assigned_agent="agent_researcher",
            assigned_node="node_pca",
            dependencies=[],
        )
        # Join task
        n3 = TaskGraphNode(
            task_id="chal_b_join",
            name="Synthesize Findings",
            objective="Combine security and performance requirements",
            assigned_agent="agent_strategic_planner",
            assigned_node="node_pca",
            dependencies=["chal_b_p1", "chal_b_p2"],
        )

        graph.add_node(n1)
        graph.add_node(n2)
        graph.add_node(n3)

        result = self.orchestrator.execute_task_graph(graph, max_concurrency=3)
        
        self.assertTrue(result["success"])
        self.assertEqual(result["graph_summary"]["completed"], 3)

    def test_challenge_c_conflict_detection(self):
        """Challenge C: Introduces conflicting outputs from separate agents.
        
        Demonstrates conflict detection, evidence comparison, and reporting.
        """
        graph = TaskDependencyGraph(root_task_id="chal_c_root")

        # Two nodes reporting opposite verdicts
        n1 = TaskGraphNode(
            task_id="chal_c_pass",
            name="Agent Pass Report",
            objective="Check build status",
            assigned_agent="agent_tester",
            status=GraphNodeStatus.COMPLETED,
            output="All 15 test suites passed successfully with zero errors.",
        )
        n2 = TaskGraphNode(
            task_id="chal_c_fail",
            name="Agent Fail Report",
            objective="Check regression status",
            assigned_agent="agent_security",
            status=GraphNodeStatus.COMPLETED,
            output="Critical security check failed with authorization bypass.",
        )

        graph.add_node(n1)
        graph.add_node(n2)

        contradictions = graph.detect_contradictions()
        self.assertGreater(len(contradictions), 0)
        self.assertEqual(contradictions[0]["nature"], "Status polarity discrepancy (Success vs Failure)")

    def test_challenge_d_agent_failure_handling(self):
        """Challenge D: Causes controlled agent failure and verifies graceful handling."""
        graph = TaskDependencyGraph(root_task_id="chal_d_root")

        # Failing node
        n1 = TaskGraphNode(
            task_id="chal_d_fail",
            name="Intentional Failure Task",
            objective="Trigger known error",
            assigned_agent="agent_unknown_nonexistent",
            dependencies=[],
        )
        # Dependent node that should be skipped
        n2 = TaskGraphNode(
            task_id="chal_d_dep",
            name="Dependent Task",
            objective="Should never run",
            assigned_agent="agent_coder",
            dependencies=["chal_d_fail"],
        )

        graph.add_node(n1)
        graph.add_node(n2)

        result = self.orchestrator.execute_task_graph(graph)
        self.assertFalse(result["success"])
        self.assertEqual(result["final_state"], "FAILED")
        self.assertEqual(result["graph_summary"]["failed"], 1)
        self.assertEqual(result["graph_summary"]["skipped"], 1)

    def test_resource_contention_locking(self):
        """Verifies that tasks modifying the same file locks are prevented from running concurrently."""
        graph = TaskDependencyGraph(root_task_id="res_lock_root")
        n1 = TaskGraphNode(
            task_id="lock_1",
            objective="Write to shared config",
            resource_locks=["config/app.json"],
        )
        n2 = TaskGraphNode(
            task_id="lock_2",
            objective="Modify shared config simultaneously",
            resource_locks=["config/app.json"],
        )

        self.assertTrue(graph.has_resource_conflict(n2, [n1]))


if __name__ == "__main__":
    unittest.main()
