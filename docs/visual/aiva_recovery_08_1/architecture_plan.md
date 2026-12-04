# AIVA Recovery 08.1 — Swarm Orchestration Core Architecture & Implementation Plan

## 1. Executive Summary & Repository Audit

Recovery 07.1.2 established the distributed compute, remote execution, and independent verification foundation across **PC-B (`Cosmic_004`)** and **PC-A (`psking004`)**.

Recovery 08.1 builds the **Swarm Orchestration Core**: a multi-agent coordination layer that:
1. Decomposes high-level objectives into dependency-aware Directed Acyclic Graphs (DAGs).
2. Assigns subtasks to specialized agents based on capabilities, tools, and resource budgets.
3. Intelligently routes compute to physical nodes (PC-A vs PC-B) based on GPU (NVIDIA RTX 3050 vs Intel Iris Xe), CPU, and availability.
4. Executes independent subtasks concurrently with bounded parallelism and failure isolation.
5. Enforces default-deny task-scoped security and independent result verification.

---

## 2. Audit of Existing Components

| Subsystem | Existing Files | Discovered Capabilities | Reusable / Extension Strategy |
|---|---|---|---|
| **Distributed Node Infrastructure** | `packages/swarm/nodes/` (`orchestrator.py`, `protocol.py`, `verifier.py`, `gateway.py`, `event_bus.py`, `auth.py`) | Live node registry, heartbeat tracking, authenticated remote dispatch (`POST /tasks/execute`), remote OS verification (`POST /verify`), SSE event bus. | **Directly reused as the compute execution substrate.** Do not rebuild. |
| **Agent Registry & Definitions** | `packages/swarm/registry/agent_definitions.py` | 14 specialist agent definitions (`AgentDefinition`) with roles, models, tools, schemas, timeouts. | Extended with dynamic runtime lifecycle, availability states, active workload tracking, and capability matching. |
| **Task Dependency Graph** | `packages/swarm/orchestrator/task_graph.py` | `TaskDependencyGraph`, `TaskGraphNode`, status enum (`PENDING`, `READY`, `RUNNING`, `COMPLETED`, `FAILED`, `SKIPPED`), contradiction detection. | Reused and enhanced for DAG scheduling and parallel evaluation. |
| **Model Routing & Providers** | `packages/agent/model_provider.py`, `packages/swarm/adapters/model_adapter.py` | `OllamaProvider`, `GeminiProvider`, `MultiModelRouter`, `ModelRouter`. | Reused for agent model assignment and LLM inference. |
| **Security & Authorization** | `packages/agent/security.py`, `packages/swarm/security/swarm_security_gate.py` | `ExecutionCapability`, `RiskTier`, `SwarmSecurityGate`, injection quarantine, credential masking. | Integrated into task planning and delegation gate to enforce approval before protected actions. |
| **Persistence & Checkpointing** | `packages/swarm/checkpoints/checkpoint_manager.py`, `packages/swarm/lifecycle/task_lifecycle.py` | Task checkpoints, JSONL state store, task records, and state transitions. | Reused for persistent task tracking and audit history. |

---

## 3. Core Subsystem Architecture

```mermaid
flowchart TD
    UserObjective["User Objective / Goal"] --> Coordinator["SwarmCoordinator"]
    
    subgraph Planning ["Phase 3: Task Decomposition"]
        Coordinator --> Planner["SwarmTaskPlanner"]
        Planner --> DAG["TaskDependencyGraph (DAG)"]
        Planner --> SecurityCheck{"Protected Actions?"}
        SecurityCheck -- Yes --> Approval["AWAITING_APPROVAL Gate"]
        SecurityCheck -- No --> ApprovedPlan["Approved Execution Plan"]
        Approval -- Human/Policy Granted --> ApprovedPlan
    end

    subgraph Scheduling ["Phase 4 & 5: Parallel Delegation & Scheduling"]
        ApprovedPlan --> Scheduler["SwarmDAGScheduler (Bounded Concurrency)"]
        Scheduler --> ReadyNodes["Ready Nodes (Dependencies Met)"]
        ReadyNodes --> Delegator["AgentDelegator"]
        Delegator --> AgentReg["SwarmAgentRegistry (14 Specialists)"]
    end

    subgraph Compute ["Phase 6: Distributed Compute Integration"]
        Delegator --> ComputeRouter["DistributedComputeRouter"]
        ComputeRouter --> NodeReg["NodeRegistry (PC-A / PC-B)"]
        ComputeRouter --> NodeDispatch["TaskOrchestrator.dispatch_task()"]
        NodeDispatch --> PCA["PC-A (RTX 3050, 16 Cores)"]
        NodeDispatch --> PCB["PC-B (Intel Iris Xe, 12 Cores)"]
    end

    subgraph Verification ["Independent Verification & Audit"]
        PCA --> Verifier["TaskVerifier (Central Adjudicator)"]
        PCB --> Verifier
        Verifier --> ResultAggregator["Result Aggregator"]
        ResultAggregator --> EventBus["TaskEventBus (SSE)"]
        ResultAggregator --> FinalResult["Aggregated Objective Result"]
    end
```

---

## 4. Subsystem Implementation Plan

1. **`packages/swarm/registry/swarm_agent_registry.py`**:
   - `SwarmAgentRegistry`: Thread-safe registry holding runtime state of agents (`AgentRuntimeState`: status, current_workload, last_execution_time, failure_count).
   - Seeded with the 14 foundational specialist agents.
   - Capability-based and tool-based query methods.

2. **`packages/swarm/orchestrator/task_planner.py`**:
   - `SwarmTaskPlanner`: Decomposes high-level intent into `TaskDependencyGraph`.
   - Analyzes subtask dependencies, required capabilities, resource constraints, and risk tiers.
   - Produces structured `SwarmPlan` with parallel execution stages.
   - Enforces approval gate before protected operations (e.g. destructive file deletion, external script execution).

3. **`packages/swarm/orchestrator/delegator.py`**:
   - `AgentDelegator`: Matches subtasks to qualified agents using capabilities and tools.
   - Creates task tickets with task-scoped `ExecutionCapability`.
   - Validates subtask outputs against schemas and contract rules.
   - Implements retry policies with exponential backoff.
   - Aggregates subtask outcomes into unified response.

4. **`packages/swarm/scheduler/dag_scheduler.py`**:
   - `SwarmDAGScheduler`: Bounded concurrency execution engine (default max concurrency = 5).
   - Evaluates DAG for ready nodes in dependency order.
   - Per-task timeout management and cooperative cancellation.
   - Failure isolation: skips downstream dependents of failed tasks while allowing independent branches to finish.

5. **`packages/swarm/compute/compute_router.py`**:
   - `DistributedComputeRouter`: Evaluates compute nodes (PC-A vs PC-B) based on GPU requirement (NVIDIA RTX 3050 vs Intel Iris Xe), CPU load, memory, online status.
   - Dispatches subtasks via `TaskOrchestrator.dispatch_task`.
   - Collects `ExecutionReceipt` and verifies via `TaskVerifier`.

6. **`packages/swarm/coordinator.py`**:
   - `SwarmCoordinator`: Unified master coordinator tying together Planner, Delegator, Scheduler, Compute Router, and Security Gate.
   - Emits lifecycle events (`swarm.planning`, `swarm.scheduled`, `swarm.subtask.dispatched`, `swarm.subtask.verified`, `swarm.completed`).

7. **Comprehensive Test Suite**:
   - Unit tests covering all 15 scenarios specified in Phase 8.
   - Physical integration tests against the live cluster on PC-A and PC-B.
