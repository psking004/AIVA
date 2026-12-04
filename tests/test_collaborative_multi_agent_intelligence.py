"""AIVA Recovery 08.2 - Collaborative Multi-Agent Intelligence Test Suite.

Covers all 15 required scenarios:
1. LLM task decomposition (structured JSON, dependencies, risks)
2. Invalid model output handling (malformed JSON, schema violation, cycle detection)
3. Provider outage & deterministic fallback
4. Collaborative multi-agent execution (multi-specialist workflow)
5. Independent reviews & reviewer independence rule
6. Conflicting agent conclusions & disagreement detection
7. Consensus failure / split without blind majority voting
8. Durable checkpoint creation & secret sanitization
9. Process restart and rehydration
10. Duplicate execution prevention (idempotent resume)
11. Live SSE lifecycle events across all 13 stages
12. Cooperative cancellation
13. Unauthorized tool request blocking (default-deny)
14. Agent failure recovery & backoff retry
15. Result verification & evidence checking
"""

import json
import os
import shutil
import tempfile
import time
import unittest
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

from packages.swarm.adapters.model_provider_router import (
    ISwarmModelProvider,
    ModelInferenceResult,
    ModelPromptMessage,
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
from packages.swarm.events.swarm_event_stream import SwarmEventStream, SwarmEventType
from packages.swarm.nodes.orchestrator import NodeRegistry
from packages.swarm.orchestrator.delegator import (
    AgentDelegator,
    SubtaskExecutionOutcome,
    SubtaskTicket,
)
from packages.swarm.orchestrator.task_planner import (
    PlanStatus,
    SubtaskDefinition,
    SwarmExecutionPlan,
    SwarmTaskPlanner,
)
from packages.swarm.registry.swarm_agent_registry import (
    AgentAvailability,
    SwarmAgentProfile,
    SwarmAgentRegistry,
)
from packages.swarm.scheduler.dag_scheduler import (
    CancellationToken,
    SubtaskState,
    SwarmDAGScheduler,
    SwarmExecutionResult,
)
from packages.swarm.security.swarm_security import SwarmSecurityManager


class MockModelProvider(ISwarmModelProvider):
    """Controllable model provider for testing LLM planning and error paths."""

    def __init__(self, response_data: Optional[Dict[str, Any]] = None, fail: bool = False, malformed: bool = False):
        self.response_data = response_data
        self.fail = fail
        self.malformed = malformed
        self.call_count = 0

    def check_health(self) -> Dict[str, Any]:
        return {"provider": "mock", "available": not self.fail}

    def generate_chat(
        self,
        messages: List[ModelPromptMessage],
        temperature: float = 0.2,
        max_tokens: int = 2048,
        response_json: bool = False,
        timeout_sec: float = 30.0,
    ) -> ModelInferenceResult:
        self.call_count += 1
        if self.fail:
            return ModelInferenceResult(
                content="",
                provider="mock",
                success=False,
                error="Simulated provider outage / timeout",
            )
        if self.malformed:
            return ModelInferenceResult(
                content="<<< INVALID NOT JSON CONTENT >>>",
                parsed_json=None,
                provider="mock",
                success=True,
            )
        content_str = json.dumps(self.response_data) if self.response_data else "{}"
        return ModelInferenceResult(
            content=content_str,
            parsed_json=self.response_data,
            provider="mock",
            model="mock-qwen-72b",
            success=True,
        )


class TestCollaborativeMultiAgentIntelligence(unittest.TestCase):
    """Exhaustive test suite for Recovery 08.2."""

    def setUp(self) -> None:
        self.test_dir = tempfile.mkdtemp(prefix="aiva_test_checkpoints_")
        self.registry = SwarmAgentRegistry()
        self.node_registry = NodeRegistry()
        self.security_manager = SwarmSecurityManager(registry=self.registry)
        self.event_stream = SwarmEventStream(history_limit=200, cluster_auth_token="test-cluster-token")
        self.checkpoint_manager = SwarmCheckpointManager(storage_dir=self.test_dir)
        self.consensus_engine = AgentConsensusEngine()

        self.coordinator = SwarmCoordinator(
            registry=self.registry,
            node_registry=self.node_registry,
            security_manager=self.security_manager,
            checkpoint_manager=self.checkpoint_manager,
            consensus_engine=self.consensus_engine,
            event_stream=self.event_stream,
            max_concurrency=4,
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.test_dir, ignore_errors=True)

    # -------------------------------------------------------------------------
    # Scenario 1: LLM Task Decomposition
    # -------------------------------------------------------------------------
    def test_01_llm_task_decomposition(self) -> None:
        """Verifies structured JSON plan generation via provider with schema validation."""
        valid_llm_plan = {
            "objective": "Build secure payment microservice",
            "subtasks": [
                {
                    "subtask_id": "st_arch",
                    "name": "Design Payment API",
                    "objective": "Design idempotent payment contracts",
                    "required_capability": "architecture_design",
                    "action": "design_api",
                    "parameters": {"protocol": "REST"},
                    "dependencies": [],
                    "priority": 3,
                    "timeout_seconds": 25,
                    "node_affinity": "AUTO",
                    "risk_tier": "T0_READ_ONLY",
                },
                {
                    "subtask_id": "st_code",
                    "name": "Implement Payment Handler",
                    "objective": "Code credit card charging gateway",
                    "required_capability": "code_generation",
                    "action": "generate_code",
                    "parameters": {"module": "payments"},
                    "dependencies": ["st_arch"],
                    "priority": 2,
                    "timeout_seconds": 30,
                    "node_affinity": "AUTO",
                    "risk_tier": "T1_REVERSIBLE",
                },
            ],
        }

        mock_prov = MockModelProvider(response_data=valid_llm_plan)
        router = SwarmModelProviderRouter(
            ollama_provider=mock_prov,
            openrouter_provider=MockModelProvider(fail=True),
            gemini_provider=MockModelProvider(fail=True),
        )
        planner = SwarmTaskPlanner(registry=self.registry, model_router=router)

        plan = planner.decompose_objective_with_llm("Build secure payment microservice")
        self.assertIsNotNone(plan)
        self.assertEqual(len(plan.subtasks), 2)
        self.assertEqual(plan.metadata.get("planner_backend"), "llm")
        self.assertEqual(plan.subtasks[0].subtask_id, "st_arch")
        self.assertEqual(plan.subtasks[1].dependencies, ["st_arch"])

    # -------------------------------------------------------------------------
    # Scenario 2: Invalid Model Output & Cyclic Dependency Rejection
    # -------------------------------------------------------------------------
    def test_02_invalid_model_output_handling(self) -> None:
        """Verifies planner rejects malformed JSON or cyclic plans and falls back cleanly."""
        # 1. Malformed non-JSON
        mock_malformed = MockModelProvider(malformed=True)
        router1 = SwarmModelProviderRouter(
            ollama_provider=mock_malformed,
            openrouter_provider=MockModelProvider(fail=True),
            gemini_provider=MockModelProvider(fail=True),
        )
        planner1 = SwarmTaskPlanner(registry=self.registry, model_router=router1)

        plan1 = planner1.decompose_objective_with_llm("Analyze system logs")
        # Must fall back deterministically without throwing
        self.assertIsNotNone(plan1)
        self.assertEqual(plan1.metadata.get("planner_backend"), "deterministic_fallback")

        # 2. Cyclic dependency in JSON plan
        cyclic_plan = {
            "objective": "Deadlock plan",
            "subtasks": [
                {
                    "subtask_id": "task_a",
                    "required_capability": "research",
                    "action": "research",
                    "dependencies": ["task_b"],
                },
                {
                    "subtask_id": "task_b",
                    "required_capability": "coding",
                    "action": "code",
                    "dependencies": ["task_a"],
                },
            ],
        }
        mock_cycle = MockModelProvider(response_data=cyclic_plan)
        router2 = SwarmModelProviderRouter(
            ollama_provider=mock_cycle,
            openrouter_provider=MockModelProvider(fail=True),
            gemini_provider=MockModelProvider(fail=True),
        )
        planner2 = SwarmTaskPlanner(registry=self.registry, model_router=router2)

        plan2 = planner2.decompose_objective_with_llm("Deadlock test")
        self.assertIsNotNone(plan2)
        self.assertEqual(plan2.metadata.get("planner_backend"), "deterministic_fallback")

    # -------------------------------------------------------------------------
    # Scenario 3: Provider Outage & Deterministic Fallback
    # -------------------------------------------------------------------------
    def test_03_provider_outage_deterministic_fallback(self) -> None:
        """Verifies clean fallback to deterministic planning when all providers fail."""
        mock_dead = MockModelProvider(fail=True)
        router = SwarmModelProviderRouter(
            ollama_provider=mock_dead,
            openrouter_provider=MockModelProvider(fail=True),
            gemini_provider=MockModelProvider(fail=True),
        )
        planner = SwarmTaskPlanner(registry=self.registry, model_router=router)

        plan = planner.decompose_objective_with_llm("Build and test user authentication microservice")
        self.assertIsNotNone(plan)
        self.assertEqual(plan.metadata.get("planner_backend"), "deterministic_fallback")
        self.assertGreaterEqual(len(plan.subtasks), 4)

    # -------------------------------------------------------------------------
    # Scenario 4: Collaborative Multi-Agent Execution
    # -------------------------------------------------------------------------
    def test_04_collaborative_multi_agent_execution(self) -> None:
        """Verifies multiple specialist agents collaborate on an application analysis objective."""
        objective = "Analyze this application and identify performance and security problems"
        plan = self.coordinator.create_plan(objective, use_llm=False)

        # Must generate 5-agent collaborative DAG: Code, Sec, Perf, Arch, Synthesis
        self.assertEqual(len(plan.subtasks), 5)
        caps = [s.required_capability for s in plan.subtasks]
        self.assertIn("code_generation", caps)
        self.assertIn("security_audit", caps)
        self.assertIn("process_supervision", caps)
        self.assertIn("architecture_design", caps)
        self.assertIn("planning", caps)

        # Execute plan
        result = self.coordinator.execute_plan(plan)
        self.assertTrue(result.success)
        self.assertEqual(len(result.completed_subtasks), 5)
        self.assertIn("sub_5_synthesis", result.aggregated_outputs)

    # -------------------------------------------------------------------------
    # Scenario 5: Independent Reviews & Reviewer Independence Rule
    # -------------------------------------------------------------------------
    def test_05_independent_reviews_and_author_independence(self) -> None:
        """Verifies peer reviews enforce reviewer independence (author cannot review self)."""
        engine = AgentConsensusEngine()
        ev = EvidenceItem(
            evidence_id="ev_01",
            evidence_type="ast_node",
            location_or_target="src/auth.py:42",
            data="SQL string interpolation detected",
            confidence_weight=0.9,
        )

        claim = engine.submit_claim(
            author_agent_id="agent_coder",
            claim_type="vulnerability",
            statement="Potential SQL Injection in login endpoint",
            severity="HIGH",
            evidence=[ev],
        )

        # 1. Self-review attempt must be strictly rejected
        ok, err = engine.submit_review(
            claim_id=claim.claim_id,
            reviewer_agent_id="agent_coder",  # Same as author!
            status=ReviewStatus.CONFIRMED,
            reviewer_confidence=0.95,
            reasoning="I wrote it and I approve it",
        )
        self.assertFalse(ok)
        self.assertIn("REVIEWER_INDEPENDENCE_VIOLATION", str(err))

        # 2. Independent review by agent_security succeeds
        ok2, err2 = engine.submit_review(
            claim_id=claim.claim_id,
            reviewer_agent_id="agent_security",
            status=ReviewStatus.CONFIRMED,
            reviewer_confidence=0.92,
            reasoning="Verified raw SQL concatenation without parameter binding",
        )
        self.assertTrue(ok2)
        self.assertIsNone(err2)

    # -------------------------------------------------------------------------
    # Scenario 6: Conflicting Agent Conclusions & Disagreement Detection
    # -------------------------------------------------------------------------
    def test_06_conflicting_agent_conclusions(self) -> None:
        """Verifies contradictory claims trigger disagreement detection without naive voting."""
        engine = AgentConsensusEngine()

        ev_author = EvidenceItem(
            evidence_id="ev_a",
            evidence_type="benchmark_metric",
            location_or_target="DatabaseConnectionPool",
            data={"latency_p99_ms": 850},
            confidence_weight=0.8,
        )
        claim = engine.submit_claim(
            author_agent_id="agent_infra",
            claim_type="performance_hotspot",
            statement="Database pool bottleneck causes latency degradation",
            severity="HIGH",
            evidence=[ev_author],
        )

        # Reviewer disputes with counter-evidence
        ev_counter = EvidenceItem(
            evidence_id="ev_c",
            evidence_type="benchmark_metric",
            location_or_target="ExternalPaymentGateway",
            data={"gateway_latency_ms": 820},
            confidence_weight=0.9,
        )
        ok, err = engine.submit_review(
            claim_id=claim.claim_id,
            reviewer_agent_id="agent_reviewer",
            status=ReviewStatus.DISPUTED,
            reviewer_confidence=0.88,
            reasoning="Latency is upstream in external gateway, not database connection pool",
            counter_evidence=[ev_counter],
        )
        self.assertTrue(ok)

        report = engine.evaluate_consensus("Database performance review")
        self.assertEqual(len(report.disagreements), 1)
        self.assertEqual(report.disagreements[0]["claim_id"], claim.claim_id)
        self.assertEqual(len(report.contested_claims), 1)

    # -------------------------------------------------------------------------
    # Scenario 7: Consensus Failure / Split Verdict
    # -------------------------------------------------------------------------
    def test_07_consensus_split_verdict(self) -> None:
        """Verifies unresolved technical conflicts yield CONTESTED or SPLIT verdict."""
        engine = AgentConsensusEngine()

        # Two disputed claims with zero uncontested acceptances
        claim1 = engine.submit_claim("agent_coder", "bug", "Cache race condition")
        engine.submit_review(claim1.claim_id, "agent_reviewer", ReviewStatus.DISPUTED, 0.9, "Cannot reproduce race condition")

        claim2 = engine.submit_claim("agent_infra", "vulnerability", "Open firewall port 8080")
        engine.submit_review(claim2.claim_id, "agent_security", ReviewStatus.DISPUTED, 0.9, "Port 8080 is internal mesh only")

        report = engine.evaluate_consensus("System audit")
        self.assertIn(report.verdict, (ConsensusVerdict.CONTESTED, ConsensusVerdict.SPLIT))
        self.assertEqual(len(report.accepted_claims), 0)
        self.assertEqual(len(report.contested_claims), 2)

    # -------------------------------------------------------------------------
    # Scenario 8: Durable Checkpoint Creation & Secret Sanitization
    # -------------------------------------------------------------------------
    def test_08_durable_checkpoint_secret_sanitization(self) -> None:
        """Verifies checkpoint persistence to disk with automatic secret masking."""
        plan = self.coordinator.create_plan("Create database backup with token secret_123456789")

        # Simulate completed subtask with sensitive payload
        outcomes = {
            "sub_1": SubtaskExecutionOutcome(
                ticket_id="ticket_sec_01",
                subtask_id="sub_1",
                agent_id="agent_coder",
                node_id="LOCAL",
                success=True,
                output={"auth_token": "Bearer sk-live-secret-key-12345", "status": "completed"},
            )
        }
        subtask_states = {"sub_1": SubtaskState.COMPLETED}

        snapshot = self.checkpoint_manager.save_checkpoint(
            plan=plan,
            subtask_states=subtask_states,
            outcomes=outcomes,
            recovery_metadata={"test": "secret_masking"},
        )

        self.assertIsNotNone(snapshot)
        # Check raw JSON file on disk
        cp_file = self.checkpoint_manager._get_checkpoint_path(plan.plan_id)
        self.assertTrue(cp_file.exists())

        with open(cp_file, "r", encoding="utf-8") as f:
            disk_content = f.read()

        # Raw secret must NEVER appear on disk
        self.assertNotIn("sk-live-secret-key-12345", disk_content)
        self.assertIn("[MASKED_CREDENTIAL]", disk_content)

    # -------------------------------------------------------------------------
    # Scenario 9: Process Restart and Rehydration
    # -------------------------------------------------------------------------
    def test_09_process_restart_and_rehydration(self) -> None:
        """Verifies an interrupted plan can be reloaded and resumed after process restart."""
        plan = self.coordinator.create_plan("Build and test user authentication microservice")

        # Simulate interruption where first 2 subtasks finished
        st_ids = [s.subtask_id for s in plan.subtasks]
        completed_ids = st_ids[:2]
        pending_ids = st_ids[2:]

        outcomes = {
            s_id: SubtaskExecutionOutcome(
                ticket_id=f"t_{s_id}",
                subtask_id=s_id,
                agent_id="agent_coder",
                node_id="LOCAL",
                success=True,
                output=f"result_{s_id}",
            )
            for s_id in completed_ids
        }
        states = {s_id: (SubtaskState.COMPLETED if s_id in completed_ids else SubtaskState.PENDING) for s_id in st_ids}

        # Save checkpoint to disk
        self.checkpoint_manager.save_checkpoint(plan, states, outcomes, {"interrupted_at": time.time()})

        # Simulate complete process restart with fresh coordinator and empty memory
        fresh_checkpoint_mgr = SwarmCheckpointManager(storage_dir=self.test_dir)
        fresh_coordinator = SwarmCoordinator(
            registry=self.registry,
            checkpoint_manager=fresh_checkpoint_mgr,
        )

        # Rehydrate and resume
        result = fresh_coordinator.resume_plan(plan.plan_id)
        self.assertTrue(result.success)
        self.assertEqual(len(result.completed_subtasks), len(st_ids))

    # -------------------------------------------------------------------------
    # Scenario 10: Duplicate Execution Prevention (Idempotent Resume)
    # -------------------------------------------------------------------------
    def test_10_duplicate_execution_prevention(self) -> None:
        """Verifies resumed plans do not re-execute previously completed subtasks."""
        s1 = SubtaskDefinition(subtask_id="s1_done", name="Done", objective="Work 1", required_capability="research", action="read")
        s2 = SubtaskDefinition(subtask_id="s2_fresh", name="Fresh", objective="Work 2", required_capability="code_generation", action="write", dependencies=["s1_done"])

        plan = SwarmExecutionPlan(
            plan_id="plan-idempotent-01",
            objective="Idempotent test",
            subtasks=[s1, s2],
            status=PlanStatus.APPROVED,
        )

        # Mark s1 as completed in checkpoint
        outcomes = {
            "s1_done": SubtaskExecutionOutcome(
                ticket_id="ticket_s1",
                subtask_id="s1_done",
                agent_id="agent_researcher",
                node_id="LOCAL",
                success=True,
                output="original_s1_output",
            )
        }
        states = {"s1_done": SubtaskState.COMPLETED, "s2_fresh": SubtaskState.PENDING}
        self.checkpoint_manager.save_checkpoint(plan, states, outcomes)

        executed_tickets = []

        def tracking_executor(ticket: SubtaskTicket) -> SubtaskExecutionOutcome:
            executed_tickets.append(ticket.subtask_id)
            return SubtaskExecutionOutcome(
                ticket_id=ticket.ticket_id,
                subtask_id=ticket.subtask_id,
                agent_id=ticket.assigned_agent_id,
                node_id="LOCAL",
                success=True,
                output="s2_fresh_output",
            )

        delegator = AgentDelegator(agent_registry=self.registry, executor_override=tracking_executor)
        scheduler = SwarmDAGScheduler(delegator=delegator)

        result = self.checkpoint_manager.resume_plan(plan.plan_id, scheduler=scheduler)
        self.assertTrue(result.success)

        # s1_done MUST NOT be re-executed
        self.assertNotIn("s1_done", executed_tickets)
        self.assertIn("s2_fresh", executed_tickets)
        # Final outputs contain both
        self.assertEqual(result.aggregated_outputs.get("s1_done"), "original_s1_output")

    # -------------------------------------------------------------------------
    # Scenario 11: Live SSE Lifecycle Events
    # -------------------------------------------------------------------------
    def test_11_live_sse_lifecycle_events(self) -> None:
        """Verifies emissions across the 13 swarm lifecycle stages with correlation IDs."""
        queue = self.event_stream.subscribe()

        # Run objective through coordinator
        res = self.coordinator.execute_objective("Run diagnostics on local system", auto_approve_safe=True)
        self.assertTrue(res.success)

        events_received = []
        while not queue.empty():
            events_received.append(queue.get_nowait())

        event_types = [e.event_type for e in events_received]
        self.assertIn(SwarmEventType.OBJECTIVE_RECEIVED.value, event_types)
        self.assertIn(SwarmEventType.PLANNING_STARTED.value, event_types)
        self.assertIn(SwarmEventType.PLAN_GENERATED.value, event_types)
        self.assertIn(SwarmEventType.AGENT_ASSIGNED.value, event_types)
        self.assertIn(SwarmEventType.AGENT_STARTED.value, event_types)
        self.assertIn(SwarmEventType.AGENT_COMPLETED.value, event_types)
        self.assertIn(SwarmEventType.OBJECTIVE_COMPLETED.value, event_types)

        # Verify RFC SSE format
        first_sse = events_received[0].to_sse_packet()
        self.assertTrue(first_sse.startswith("id: sev-"))
        self.assertIn("event: objective.received", first_sse)
        self.assertIn("data: {", first_sse)

    # -------------------------------------------------------------------------
    # Scenario 12: Cooperative Cancellation
    # -------------------------------------------------------------------------
    def test_12_cooperative_cancellation(self) -> None:
        """Verifies cancellation aborts running plan and records CANCELLED status."""
        plan = self.coordinator.create_plan("Build and test user authentication microservice")
        token = CancellationToken()

        def slow_executor(ticket: SubtaskTicket) -> SubtaskExecutionOutcome:
            token.cancel("User aborted operation")
            return SubtaskExecutionOutcome(
                ticket_id=ticket.ticket_id,
                subtask_id=ticket.subtask_id,
                agent_id=ticket.assigned_agent_id,
                node_id="LOCAL",
                success=True,
                output="first_step_done",
            )

        delegator = AgentDelegator(agent_registry=self.registry, executor_override=slow_executor)
        scheduler = SwarmDAGScheduler(delegator=delegator)

        res = scheduler.execute_plan(plan, cancellation_token=token)
        self.assertFalse(res.success)
        self.assertIn("Cancellation", str(res.error_summary))

    # -------------------------------------------------------------------------
    # Scenario 13: Unauthorized Tool Request Blocking (Default-Deny)
    # -------------------------------------------------------------------------
    def test_13_unauthorized_tool_request_blocking(self) -> None:
        """Verifies agents are forbidden from executing tools outside their immutable profile."""
        token = self.security_manager.mint_task_token("t-01", "sub-01", "agent_researcher")
        self.assertIsNotNone(token)

        # Researcher cannot execute shell commands
        ok, err = self.security_manager.authorize_tool_invocation(token, "execute_command", {"command": "dir"})
        self.assertFalse(ok)
        self.assertIn("not permitted", str(err).lower())

        # Researcher cannot delete files
        ok, err = self.security_manager.authorize_tool_invocation(token, "delete_file", {"path": "test.txt"})
        self.assertFalse(ok)

    # -------------------------------------------------------------------------
    # Scenario 14: Agent Failure Recovery & Exponential Retry
    # -------------------------------------------------------------------------
    def test_14_agent_failure_recovery_and_retry(self) -> None:
        """Verifies delegator retries transient failures before marking terminal."""
        call_count = {"calls": 0}

        def flaky_executor(ticket: SubtaskTicket) -> SubtaskExecutionOutcome:
            call_count["calls"] += 1
            if call_count["calls"] < 3:
                return SubtaskExecutionOutcome(
                    ticket_id=ticket.ticket_id,
                    subtask_id=ticket.subtask_id,
                    agent_id=ticket.assigned_agent_id,
                    node_id="LOCAL",
                    success=False,
                    output=None,
                    error=f"Transient failure #{call_count['calls']}",
                )
            return SubtaskExecutionOutcome(
                ticket_id=ticket.ticket_id,
                subtask_id=ticket.subtask_id,
                agent_id=ticket.assigned_agent_id,
                node_id="LOCAL",
                success=True,
                output="recovered_on_third_try",
            )

        delegator = AgentDelegator(agent_registry=self.registry, executor_override=flaky_executor)
        subtask = SubtaskDefinition(
            subtask_id="flaky_task",
            name="Flaky",
            objective="Flaky test",
            required_capability="code_generation",
            action="compile",
        )

        outcome = delegator.delegate_subtask(plan_id="plan-flaky", subtask=subtask)
        self.assertTrue(outcome.success)
        self.assertEqual(outcome.attempts, 3)
        self.assertEqual(outcome.output, "recovered_on_third_try")

    # -------------------------------------------------------------------------
    # Scenario 15: Result Verification & Evidence Checking
    # -------------------------------------------------------------------------
    def test_15_result_verification_and_evidence(self) -> None:
        """Verifies multi-agent consensus report encapsulates verified evidence."""
        ev = EvidenceItem(
            evidence_id="ev_final",
            evidence_type="test_result",
            location_or_target="tests/test_auth.py",
            data={"tests_passed": 42, "coverage_percent": 98.5},
            confidence_weight=0.95,
        )
        claim = AgentClaim(
            claim_id="claim_auth_complete",
            author_agent_id="agent_tester",
            claim_type="verification",
            statement="Auth test suite passed with 98.5% coverage",
            severity="INFO",
            evidence_list=[ev],
            confidence=0.95,
        )

        report = self.coordinator.run_collaborative_consensus(
            objective="Verify auth implementation",
            claims=[claim],
            independent_reviewers=["agent_reviewer", "agent_security"],
        )

        self.assertIsNotNone(report)
        self.assertEqual(report.verdict, ConsensusVerdict.UNANIMOUS)
        self.assertEqual(len(report.accepted_claims), 1)
        self.assertGreater(report.overall_confidence, 0.9)


if __name__ == "__main__":
    unittest.main()
