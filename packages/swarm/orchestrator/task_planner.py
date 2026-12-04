"""AIVA Swarm Task Planner & Decomposition Engine.

Analyzes high-level objectives, decomposes goals into structured subtasks with explicit dependencies,
determines capability assignments, identifies parallel execution stages, and enforces an authorization
gate before any protected or high-risk actions can proceed to execution.

Supports LLM-assisted decomposition via permitted providers (Ollama, OpenRouter, Gemini)
with strict JSON schema validation, bounded retries, and deterministic fallback.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple

from packages.swarm.adapters.model_provider_router import (
    ModelPromptMessage,
    SwarmModelProviderRouter,
    extract_json_from_text,
)
from packages.swarm.orchestrator.task_graph import (
    GraphNodeStatus,
    TaskDependencyGraph,
    TaskGraphNode,
)

logger = logging.getLogger("SwarmTaskPlanner")


class PlanStatus(str, Enum):
    DRAFT = "DRAFT"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


# Protected action patterns requiring explicit authorization
PROTECTED_PATTERNS = [
    (re.compile(r"(?i)\b(?:delete|remove|erase|format|purge)\b"), "DESTRUCTIVE_ACTION"),
    (re.compile(r"(?i)\b(?:kill|terminate|stop)\s+(?:process|service|system)\b"), "PROCESS_TERMINATION"),
    (re.compile(r"(?i)\b(?:token|credential|secret|password|private_key)\b"), "CREDENTIAL_ACCESS"),
    (re.compile(r"(?i)\b(?:modify|edit|write)\s+.*(?:registry|system32|windows)\b"), "SYSTEM_MODIFICATION"),
    (re.compile(r"(?i)\b(?:launch|execute)\s+.*(?:cmd|powershell|bash|sh|script)\b"), "PRIVILEGED_EXECUTION"),
]


@dataclass
class SubtaskDefinition:
    """Formal definition for a decomposed subtask in a swarm plan."""
    subtask_id: str
    name: str
    objective: str
    required_capability: str
    action: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    dependencies: List[str] = field(default_factory=list)
    priority: int = 1
    timeout_seconds: int = 30
    node_affinity: str = "AUTO"  # AUTO, PC-A, PC-B
    is_protected_action: bool = False
    protection_reason: Optional[str] = None
    resource_locks: List[str] = field(default_factory=list)
    resource_requirements: Dict[str, Any] = field(default_factory=dict)
    expected_outputs: List[str] = field(default_factory=list)
    risk_tier: str = "T0_READ_ONLY"
    requires_approval: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SwarmExecutionPlan:
    """Complete decomposed DAG execution plan."""
    plan_id: str
    objective: str
    subtasks: List[SubtaskDefinition]
    parallel_stages: List[List[str]] = field(default_factory=list)  # Stage 0: [sub_1, sub_2], Stage 1: [sub_3]
    status: PlanStatus = PlanStatus.DRAFT
    requires_authorization: bool = False
    protected_reasons: List[str] = field(default_factory=list)
    approval_token: Optional[str] = None
    created_at: float = field(default_factory=time.time)
    approved_at: Optional[float] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dependency_graph(self) -> TaskDependencyGraph:
        """Converts the plan into an executable TaskDependencyGraph."""
        graph = TaskDependencyGraph(root_task_id=self.plan_id)
        for st in self.subtasks:
            node = TaskGraphNode(
                task_id=st.subtask_id,
                name=st.name,
                objective=st.objective,
                assigned_agent="",
                assigned_node=st.node_affinity,
                required_tools=[st.action],
                dependencies=list(st.dependencies),
                priority=st.priority,
                resource_locks=list(st.resource_locks),
            )
            graph.add_node(node)
        return graph

    def to_dict(self) -> Dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "objective": self.objective,
            "subtasks": [s.to_dict() for s in self.subtasks],
            "parallel_stages": self.parallel_stages,
            "status": self.status.value,
            "requires_authorization": self.requires_authorization,
            "protected_reasons": self.protected_reasons,
            "approval_token": self.approval_token,
            "created_at": self.created_at,
            "approved_at": self.approved_at,
            "metadata": self.metadata,
        }


class SwarmTaskPlanner:
    """Decomposes user objectives into dependency-aware execution DAGs."""

    def __init__(
        self,
        registry: Optional[Any] = None,
        model_router: Optional[SwarmModelProviderRouter] = None,
    ):
        self.registry = registry
        self.model_router = model_router

    def decompose_objective(
        self,
        objective: str,
        parameters: Optional[Dict[str, Any]] = None,
        use_llm: bool = True,
    ) -> SwarmExecutionPlan:
        """Primary entry point: attempts LLM decomposition if router is present, else deterministic plan."""
        if use_llm and self.model_router:
            return self.decompose_objective_with_llm(objective, parameters=parameters)
        return self.plan_objective(objective=objective, context=parameters or {}, force_auto_approve_safe=True)

    def decompose_objective_with_llm(
        self,
        objective: str,
        parameters: Optional[Dict[str, Any]] = None,
        max_retries: int = 2,
    ) -> SwarmExecutionPlan:
        """Decomposes objective using permitted model providers (Ollama, OpenRouter, Gemini).
        
        Enforces schema validation, bounded retries, and deterministic fallback on model failure.
        """
        if not self.model_router:
            logger.info("No model router configured; falling back to deterministic planner.")
            return self.plan_objective(objective=objective, context=parameters or {}, force_auto_approve_safe=False)

        plan_id = f"plan_llm_{uuid.uuid4().hex[:8]}"
        context = parameters or {}

        system_instruction = (
            "You are AIVA Swarm Decomposition Engine. Decompose the user's objective into a structured execution DAG.\n"
            "Return ONLY a valid JSON object matching this schema:\n"
            "{\n"
            '  "objective": "<user objective>",\n'
            '  "subtasks": [\n'
            "    {\n"
            '      "subtask_id": "sub_1",\n'
            '      "name": "<concise subtask name>",\n'
            '      "objective": "<actionable objective>",\n'
            '      "required_capability": "<one of: code_generation, security_audit, architecture_design, test_engineering, system_info, application_launch, research, planning, review>",\n'
            '      "action": "<action verb>",\n'
            '      "parameters": {},\n'
            '      "dependencies": [],\n'
            '      "priority": 1,\n'
            '      "timeout_seconds": 30,\n'
            '      "node_affinity": "AUTO",\n'
            '      "resource_requirements": {},\n'
            '      "expected_outputs": [],\n'
            '      "risk_tier": "T0_READ_ONLY",\n'
            '      "requires_approval": false\n'
            "    }\n"
            "  ]\n"
            "}\n"
            "Dependencies must form an acyclic graph. Never include dangerous instructions."
        )

        user_content = f"Objective: {objective}\nContext: {json.dumps(context)}"
        messages = [
            ModelPromptMessage(role="system", content=system_instruction),
            ModelPromptMessage(role="user", content=user_content),
        ]

        # Bounded planning retries
        for attempt in range(1, max_retries + 1):
            logger.info(f"LLM planning attempt {attempt}/{max_retries} for objective: '{objective[:60]}'")
            res = self.model_router.query(messages=messages, response_json=True, timeout_sec=25.0)

            if not res.success or not (res.parsed_json or res.content):
                logger.warning(f"LLM query failed on attempt {attempt}: {res.error}")
                continue

            parsed_data = res.parsed_json or extract_json_from_text(res.content)
            if not parsed_data or not isinstance(parsed_data, dict):
                logger.warning(f"Malformed or missing JSON on attempt {attempt}")
                continue

            plan, err = self._validate_and_build_llm_plan(parsed_data, plan_id, objective, context)
            if plan:
                plan.metadata["planner_backend"] = "llm"
                plan.metadata["model_provider"] = res.provider
                plan.metadata["model_name"] = res.model
                plan.metadata["planning_attempts"] = attempt
                return plan
            else:
                logger.warning(f"Schema validation failed on attempt {attempt}: {err}")

        # Deterministic fallback when providers or schemas fail
        logger.warning(f"LLM decomposition failed after {max_retries} attempts; engaging deterministic fallback.")
        fallback_plan = self.plan_objective(objective=objective, context=context, force_auto_approve_safe=False)
        fallback_plan.metadata["planner_backend"] = "deterministic_fallback"
        fallback_plan.metadata["fallback_reason"] = f"Model providers failed or returned invalid schema after {max_retries} attempts"
        return fallback_plan

    def _validate_and_build_llm_plan(
        self,
        data: Dict[str, Any],
        plan_id: str,
        objective: str,
        context: Dict[str, Any],
    ) -> Tuple[Optional[SwarmExecutionPlan], Optional[str]]:
        """Strictly validates LLM generated dictionary against SwarmExecutionPlan schema."""
        raw_subtasks = data.get("subtasks")
        if not raw_subtasks or not isinstance(raw_subtasks, list):
            return None, "Missing or non-list 'subtasks' field"

        subtasks: List[SubtaskDefinition] = []
        subtask_ids: Set[str] = set()
        requires_auth = False
        protected_reasons: List[str] = []

        for idx, st_data in enumerate(raw_subtasks):
            if not isinstance(st_data, dict):
                return None, f"Subtask #{idx} is not an object"

            s_id = str(st_data.get("subtask_id") or f"sub_{idx+1}").strip()
            if not s_id or s_id in subtask_ids:
                return None, f"Duplicate or empty subtask_id '{s_id}'"
            subtask_ids.add(s_id)

            req_cap = str(st_data.get("required_capability") or "system_info").strip()
            action = str(st_data.get("action") or "execute").strip()
            sub_obj = str(st_data.get("objective") or s_id)
            name = str(st_data.get("name") or s_id)

            deps = [str(d).strip() for d in st_data.get("dependencies", []) if str(d).strip()]
            priority = int(st_data.get("priority", 1))
            timeout = int(st_data.get("timeout_seconds", 30))
            affinity = str(st_data.get("node_affinity", "AUTO")).upper()
            resource_reqs = st_data.get("resource_requirements", {})
            expected_outs = st_data.get("expected_outputs", [])
            risk_tier = str(st_data.get("risk_tier", "T0_READ_ONLY"))
            user_req_approval = bool(st_data.get("requires_approval", False))

            st = SubtaskDefinition(
                subtask_id=s_id,
                name=name,
                objective=sub_obj,
                required_capability=req_cap,
                action=action,
                parameters=st_data.get("parameters", {}),
                dependencies=deps,
                priority=priority,
                timeout_seconds=timeout,
                node_affinity=affinity,
                resource_locks=st_data.get("resource_locks", []),
                resource_requirements=resource_reqs,
                expected_outputs=expected_outs,
                risk_tier=risk_tier,
                requires_approval=user_req_approval,
            )

            # Security: Check for protected actions
            is_prot, reason = self._check_protected_action(st)
            if is_prot or user_req_approval:
                st.is_protected_action = True
                st.protection_reason = reason or "Flagged for operator approval"
                requires_auth = True
                protected_reasons.append(f"Subtask '{st.subtask_id}': {st.protection_reason}")

            subtasks.append(st)

        # Validate dependencies exist within plan
        for st in subtasks:
            for dep in st.dependencies:
                if dep not in subtask_ids:
                    return None, f"Subtask '{st.subtask_id}' depends on non-existent task '{dep}'"
                if dep == st.subtask_id:
                    return None, f"Subtask '{st.subtask_id}' cannot depend on itself"

        # Check for cycles using Kahn's algorithm
        in_degrees = {s.subtask_id: 0 for s in subtasks}
        graph = {s.subtask_id: [] for s in subtasks}
        for s in subtasks:
            for dep in s.dependencies:
                graph[dep].append(s.subtask_id)
                in_degrees[s.subtask_id] += 1

        kahn_queue = [s_id for s_id, deg in in_degrees.items() if deg == 0]
        visited_count = 0
        while kahn_queue:
            curr = kahn_queue.pop(0)
            visited_count += 1
            for neighbor in graph[curr]:
                in_degrees[neighbor] -= 1
                if in_degrees[neighbor] == 0:
                    kahn_queue.append(neighbor)

        if visited_count != len(subtasks):
            return None, "Cyclic dependency detected in generated subtasks"

        stages = self._compute_parallel_stages(subtasks)

        status = PlanStatus.AWAITING_APPROVAL if requires_auth else PlanStatus.APPROVED

        plan = SwarmExecutionPlan(
            plan_id=plan_id,
            objective=objective,
            subtasks=subtasks,
            parallel_stages=stages,
            status=status,
            requires_authorization=requires_auth,
            protected_reasons=protected_reasons,
            metadata={"context": context, "generated_by": "llm"},
        )
        return plan, None

    def plan_objective(
        self,
        objective: str,
        context: Optional[Dict[str, Any]] = None,
        force_auto_approve_safe: bool = True,
    ) -> SwarmExecutionPlan:
        """Analyzes user objective and produces a formal execution plan via deterministic heuristics."""
        plan_id = f"plan_{uuid.uuid4().hex[:10]}"
        context = context or {}

        # 1. Parse and decompose into subtasks
        subtasks = self._decompose_objective(plan_id, objective, context)

        # 2. Check for protected actions requiring authorization
        requires_auth = False
        protected_reasons = []
        for st in subtasks:
            is_prot, reason = self._check_protected_action(st)
            if is_prot:
                st.is_protected_action = True
                st.protection_reason = reason
                requires_auth = True
                protected_reasons.append(f"Subtask '{st.subtask_id}': {reason}")

        # 3. Determine parallel stages via topological layering
        parallel_stages = self._compute_parallel_stages(subtasks)

        # 4. Determine initial plan status
        status = PlanStatus.AWAITING_APPROVAL if requires_auth else (
            PlanStatus.APPROVED if force_auto_approve_safe else PlanStatus.DRAFT
        )

        plan = SwarmExecutionPlan(
            plan_id=plan_id,
            objective=objective,
            subtasks=subtasks,
            parallel_stages=parallel_stages,
            status=status,
            requires_authorization=requires_auth,
            protected_reasons=protected_reasons,
            metadata={"context": context, "planner_backend": "deterministic"},
        )
        logger.info(
            f"Created plan [{plan_id}] with {len(subtasks)} subtasks across {len(parallel_stages)} stages. "
            f"Status: {status.value} (Requires Auth: {requires_auth})"
        )
        return plan

    def approve_plan(self, plan: SwarmExecutionPlan, approved_by: str = "HUMAN_OPERATOR") -> bool:
        """Approves a plan, clearing authorization gating."""
        token = f"tok_app_{uuid.uuid4().hex[:8]}"
        success, _ = self.authorize_plan(plan, approval_token=token)
        if success:
            plan.metadata["approved_by"] = approved_by
        return success

    def reject_plan(self, plan: SwarmExecutionPlan, reason: str = "Rejected by operator") -> bool:
        """Explicitly rejects a plan, preventing execution."""
        plan.status = PlanStatus.REJECTED
        plan.metadata["rejection_reason"] = reason
        return True

    def authorize_plan(self, plan: SwarmExecutionPlan, approval_token: str) -> Tuple[bool, Optional[str]]:
        """Authorizes a pending execution plan with a verified token."""
        if plan.status == PlanStatus.APPROVED:
            return True, None
        if not approval_token or len(approval_token.strip()) < 8:
            return False, "INVALID_APPROVAL_TOKEN: Token missing or too short"

        plan.status = PlanStatus.APPROVED
        plan.approval_token = approval_token
        plan.approved_at = time.time()
        logger.info(f"Plan [{plan.plan_id}] authorized successfully with token.")
        return True, None

    def _decompose_objective(
        self, plan_id: str, objective: str, context: Dict[str, Any]
    ) -> List[SubtaskDefinition]:
        """Decomposes the objective into structured subtask contracts."""
        obj_lower = objective.lower()
        subtasks: List[SubtaskDefinition] = []

        # Explicit subtasks provided in context
        if "explicit_subtasks" in context and isinstance(context["explicit_subtasks"], list):
            for i, st_data in enumerate(context["explicit_subtasks"]):
                st = SubtaskDefinition(
                    subtask_id=st_data.get("subtask_id", f"sub_{i+1}"),
                    name=st_data.get("name", f"Subtask {i+1}"),
                    objective=st_data.get("objective", ""),
                    required_capability=st_data.get("required_capability", "system_info"),
                    action=st_data.get("action", "get_system_info"),
                    parameters=st_data.get("parameters", {}),
                    dependencies=st_data.get("dependencies", []),
                    priority=st_data.get("priority", 1),
                    timeout_seconds=st_data.get("timeout_seconds", 30),
                    node_affinity=st_data.get("node_affinity", "AUTO"),
                    resource_locks=st_data.get("resource_locks", []),
                )
                subtasks.append(st)
            return subtasks

        # Pattern 0: Collaborative Multi-Agent Application Audit (Recovery 08.2 Phase 3)
        if "analyze" in obj_lower and ("performance" in obj_lower or "security" in obj_lower or "problem" in obj_lower):
            sub1 = SubtaskDefinition(
                subtask_id="sub_1_code_analysis",
                name="Static Code & AST Analysis",
                objective="Analyze application codebase for anti-patterns and structure",
                required_capability="code_generation",
                action="analyze_code",
                priority=3,
            )
            sub2 = SubtaskDefinition(
                subtask_id="sub_2_sec_analysis",
                name="Security Vulnerability Audit",
                objective="Audit codebase for injection flaws, privilege leaks, and sensitive data leakage",
                required_capability="security_audit",
                action="audit_security",
                dependencies=["sub_1_code_analysis"],
                priority=2,
            )
            sub3 = SubtaskDefinition(
                subtask_id="sub_3_perf_analysis",
                name="Performance & Resource Profiling",
                objective="Profile memory usage, latency bottlenecks, and CPU execution hotspots",
                required_capability="process_supervision",
                action="profile_performance",
                dependencies=["sub_1_code_analysis"],
                priority=2,
            )
            sub4 = SubtaskDefinition(
                subtask_id="sub_4_arch_review",
                name="Architectural Boundaries Review",
                objective="Evaluate system coupling, cohesion, and scalability boundaries",
                required_capability="architecture_design",
                action="review_architecture",
                dependencies=["sub_1_code_analysis"],
                priority=2,
            )
            sub5 = SubtaskDefinition(
                subtask_id="sub_5_synthesis",
                name="Consensus Findings Synthesis",
                objective="Synthesize security, performance, and architecture findings into prioritized remediation plan",
                required_capability="planning",
                action="synthesize_findings",
                dependencies=["sub_2_sec_analysis", "sub_3_perf_analysis", "sub_4_arch_review"],
                priority=1,
            )
            return [sub1, sub2, sub3, sub4, sub5]

        # Pattern 1: Multi-node health or diagnostic sweep
        if "cluster" in obj_lower or ("pc-a" in obj_lower and "pc-b" in obj_lower) or "distributed" in obj_lower:
            sub1 = SubtaskDefinition(
                subtask_id="sub_1_diag_pcb",
                name="Inspect PC-B System Diagnostics",
                objective="Collect host performance, core count, and memory telemetry on PC-B",
                required_capability="system_info",
                action="get_system_info",
                node_affinity="PC-B",
                priority=2,
            )
            sub2 = SubtaskDefinition(
                subtask_id="sub_2_diag_pca",
                name="Inspect PC-A System Diagnostics",
                objective="Collect host performance, GPU metrics, and core count on PC-A",
                required_capability="system_info",
                action="get_system_info",
                node_affinity="PC-A",
                priority=2,
            )
            sub3 = SubtaskDefinition(
                subtask_id="sub_3_cluster_report",
                name="Synthesize Distributed Cluster Report",
                objective="Aggregate PC-A and PC-B diagnostic evidence into a unified cluster state",
                required_capability="planning",
                action="synthesize_report",
                dependencies=["sub_1_diag_pcb", "sub_2_diag_pca"],
                priority=1,
            )
            return [sub1, sub2, sub3]

        # Pattern 1.5: Multi-agent Software Engineering Lifecycle
        if "microservice" in obj_lower or ("build" in obj_lower and "test" in obj_lower) or "authentication" in obj_lower:
            sub1 = SubtaskDefinition(
                subtask_id="sub_1_arch",
                name="Architecture Specification",
                objective="Design modular service contracts and data models",
                required_capability="architecture_design",
                action="design_system",
                priority=3,
            )
            sub2 = SubtaskDefinition(
                subtask_id="sub_2_code",
                name="Implement Service Implementation",
                objective="Write production implementation satisfying specifications",
                required_capability="code_generation",
                action="generate_code",
                dependencies=["sub_1_arch"],
                priority=2,
            )
            sub3 = SubtaskDefinition(
                subtask_id="sub_3_sec",
                name="Security Audit & Vulnerability Assessment",
                objective="Audit service logic against injection and authorization bypasses",
                required_capability="security_audit",
                action="audit_code",
                dependencies=["sub_2_code"],
                priority=2,
            )
            sub4 = SubtaskDefinition(
                subtask_id="sub_4_test",
                name="Automated Test Suite",
                objective="Execute unit and integration tests against implementation",
                required_capability="test_engineering",
                action="run_tests",
                dependencies=["sub_2_code"],
                priority=2,
            )
            sub5 = SubtaskDefinition(
                subtask_id="sub_5_review",
                name="Code Review & Sign-Off",
                objective="Review implementation against architecture and test results",
                required_capability="code_review",
                action="review_pr",
                dependencies=["sub_3_sec", "sub_4_test"],
                priority=1,
            )
            return [sub1, sub2, sub3, sub4, sub5]

        # Pattern 2: Application launch / Desktop execution
        if "launch" in obj_lower or "open" in obj_lower or "app" in obj_lower or "notepad" in obj_lower or "calc" in obj_lower:
            target_node = "PC-A" if "pc-a" in obj_lower else ("PC-B" if "pc-b" in obj_lower else "AUTO")
            app_name = "notepad" if "notepad" in obj_lower else ("calc" if "calc" in obj_lower else "notepad")
            sub1 = SubtaskDefinition(
                subtask_id="sub_1_app_launch",
                name=f"Launch Application ({app_name})",
                objective=f"Launch application '{app_name}' on target node {target_node}",
                required_capability="application_launch",
                action="launch_application",
                parameters={"application": app_name},
                node_affinity=target_node,
                priority=2,
            )
            return [sub1]

        # Pattern 3: File generation / Code workflow
        if "file" in obj_lower or "create" in obj_lower or "code" in obj_lower or "test" in obj_lower:
            file_name = context.get("file_path", "workspace_task.txt")
            target_node = "PC-A" if "pc-a" in obj_lower else ("PC-B" if "pc-b" in obj_lower else "AUTO")
            sub1 = SubtaskDefinition(
                subtask_id="sub_1_create_file",
                name="Create Workspace Artifact",
                objective=f"Write specified content to '{file_name}' on {target_node}",
                required_capability="file_operations",
                action="create_file",
                parameters={"file_path": file_name, "content": context.get("content", f"Artifact generated for {objective}")},
                node_affinity=target_node,
                resource_locks=[file_name],
                priority=2,
            )
            sub2 = SubtaskDefinition(
                subtask_id="sub_2_verify_file",
                name="Verify File Integrity",
                objective=f"Read and verify content of '{file_name}'",
                required_capability="file_operations",
                action="read_file",
                parameters={"file_path": file_name},
                dependencies=["sub_1_create_file"],
                node_affinity=target_node,
                resource_locks=[file_name],
                priority=1,
            )
            return [sub1, sub2]

        # Default fallback: 2-step research and synthesize
        sub1 = SubtaskDefinition(
            subtask_id="sub_1_research",
            name="Research and Gather Findings",
            objective=f"Investigate prerequisites and context for: {objective}",
            required_capability="research",
            action="gather_context",
            parameters={"query": objective},
            priority=2,
        )
        sub2 = SubtaskDefinition(
            subtask_id="sub_2_plan",
            name="Synthesize and Formulate Output",
            objective=f"Synthesize final results for: {objective}",
            required_capability="planning",
            action="summarize",
            dependencies=["sub_1_research"],
            priority=1,
        )
        return [sub1, sub2]

    def _check_protected_action(self, subtask: SubtaskDefinition) -> Tuple[bool, Optional[str]]:
        """Scans subtask action, parameters, and objective for protected action patterns."""
        if subtask.action in ("delete_file", "terminate_process", "execute_raw_shell"):
            return True, f"Action '{subtask.action}' is explicitly restricted."

        combined_text = f"{subtask.objective} {subtask.action} {subtask.parameters}"
        for pattern, label in PROTECTED_PATTERNS:
            if pattern.search(combined_text):
                return True, f"Matches protected security signature '{label}'"

        return False, None

    def _compute_parallel_stages(self, subtasks: List[SubtaskDefinition]) -> List[List[str]]:
        """Computes topological dependency layers to identify parallel execution stages."""
        completed_or_placed: Set[str] = set()
        remaining = list(subtasks)
        stages: List[List[str]] = []

        max_iterations = len(subtasks) + 1
        iteration = 0

        while remaining and iteration < max_iterations:
            iteration += 1
            current_stage: List[str] = []
            next_remaining = []

            for st in remaining:
                if all(dep in completed_or_placed for dep in st.dependencies):
                    current_stage.append(st.subtask_id)
                else:
                    next_remaining.append(st)

            if not current_stage:
                logger.warning("Unresolved dependency cycle detected; appending remaining subtasks sequentially.")
                for st in remaining:
                    stages.append([st.subtask_id])
                break

            stages.append(current_stage)
            completed_or_placed.update(current_stage)
            remaining = next_remaining

        return stages
