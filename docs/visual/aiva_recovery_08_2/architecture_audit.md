# AIVA Recovery 08.2 — Architecture Audit & Gap Analysis

## 1. Baseline Systems from Recovery 08.1 & 07.1.2

The repository contains a fully verified, dual-node distributed execution foundation:
- **`SwarmCoordinator`** (`packages/swarm/coordinator.py`): Central facade orchestrating goals across nodes and specialist agents.
- **`SwarmAgentRegistry`** (`packages/swarm/registry/swarm_agent_registry.py`): 14 specialist agents with availability states, capability maps, and atomic workload bounds.
- **`SwarmTaskPlanner`** (`packages/swarm/orchestrator/task_planner.py`): Deterministic heuristic decomposition into dependency DAGs, parallel stage layering, and protected action screening.
- **`AgentDelegator`** (`packages/swarm/orchestrator/delegator.py`): Capability matching, ticket creation, exponential backoff retries, and output verification.
- **`SwarmDAGScheduler`** (`packages/swarm/scheduler/dag_scheduler.py`): Bounded thread pool, topological dependency execution, resource locks, failure isolation, cancellation tokens.
- **`DistributedComputeRouter`** (`packages/swarm/compute/node_router.py`): Hardware-aware routing (PC-A NVIDIA RTX 3050 vs PC-B Intel Iris Xe), zero silent fallback.
- **`SwarmSecurityManager`** (`packages/swarm/security/swarm_security.py`): HMAC-SHA256 capability tokens, default-deny tool allowlists, prompt injection quarantine, audit logs.
- **`TaskOrchestrator` & `TaskVerifier`** (`packages/swarm/nodes/`): Authenticated distributed task execution with independent OS-level process and file evidence verification.

---

## 2. Gap Analysis for Recovery 08.2 Requirements

| Area | Current Recovery 08.1 State | Recovery 08.2 Requirement | Gap / Architectural Action |
|---|---|---|---|
| **Model Providers** | `OllamaProvider` and `GeminiProvider` in `packages/agent/model_provider.py`. `ModelRouter` in `packages/swarm/adapters/model_adapter.py`. | Allowed: Ollama, OpenRouter, Google Gemini. Bounded retries, structured JSON outputs, health checks. | Add `OpenRouterProvider` and build `SwarmModelProviderRouter` unifying the 3 allowed providers with JSON schema mode. |
| **Task Planning** | Deterministic heuristics in `_decompose_objective()`. | LLM-assisted decomposition generating structured JSON plans with capabilities, dependencies, risks, approvals, with deterministic fallback. | Extend `SwarmTaskPlanner` to accept `model_router` with strict schema validation, bounded retries (2), and automatic fallback to heuristic planner. |
| **Multi-Agent Collaboration** | Single agent assigned per subtask; subtasks execute in stages. | Multiple specialist agents collaborating on complex objectives (code, security, perf, arch, synthesis). | Implement collaborative workflow patterns in planner and delegator, maintaining parent/child task IDs and scoped context. |
| **Agent Consensus** | Output verified for non-emptiness; no peer review. | Independent review, evidence-backed claims, disagreement detection, confidence scoring, conflict resolution, final synthesis. | Implement `AgentConsensusEngine` (`packages/swarm/consensus/consensus_engine.py`) with evidence verification and conflict synthesis without naive voting. |
| **Durable Checkpoints** | In-memory plans; basic `CheckpointManager` and `DurableTaskManager` separate from swarm coordinator. | Persist plan, subtask states, agent assignments, attempts, intermediate outputs, approval state, recovery metadata. Restart-safe resume. | Implement `SwarmCheckpointManager` (`packages/swarm/checkpoints/swarm_checkpoint_manager.py`) and wire into `SwarmCoordinator` and `SwarmDAGScheduler`. |
| **Live SSE Monitoring** | `TaskEventBus` publishes distributed node events. | 13 typed authenticated lifecycle events (`objective.received`, `planning.started`, `consensus.started`, etc.) with correlation IDs, timestamps, and zero secret exposure. | Implement `SwarmEventStream` emitting formatted Server-Sent Events (SSE) hooked into all coordinator stages. |
| **Security & Authorization** | HMAC tokens and allowlists implemented. | Treat agent output as untrusted, prevent agent-to-agent privilege granting, preserve default-deny. | Enforce that subtask outputs and consensus statements cannot escalate permissions or bypass approval gates. |

---

## 3. Implementation Plan

```mermaid
flowchart TD
    subgraph Core Components
        Coord[SwarmCoordinator]
        Planner[SwarmTaskPlanner + LLM Decomposer]
        Consensus[AgentConsensusEngine]
        Checkpointer[SwarmCheckpointManager]
        EventStream[SwarmEventStream / SSE]
    end

    subgraph Providers
        Ollama[Ollama Local PC-B]
        OpenRouter[OpenRouter API]
        Gemini[Google Gemini API]
    end

    Planner -->|Query Model| Ollama
    Planner -->|Query Model| OpenRouter
    Planner -->|Query Model| Gemini
    Coord --> Planner
    Coord --> Consensus
    Coord --> Checkpointer
    Coord --> EventStream
```
