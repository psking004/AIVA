# AIVA Collaborative Multi-Agent Intelligence Architecture

## 1. Executive Summary

Recovery 08.2 elevates AIVA from distributed task orchestration into a **Collaborative Multi-Agent Operating System**. Multiple specialist agents can now collaborate on complex objectives, perform independent peer reviews of technical findings, synthesize evidence-backed consensus without naive majority voting, persist restart-safe execution snapshots, and broadcast authenticated real-time Server-Sent Events (SSE) across 13 lifecycle stages.

```mermaid
flowchart TD
    User([User Objective / Intent]) --> Coord[SwarmCoordinator]
    Coord --> Planner[SwarmTaskPlanner]
    Planner -->|Provider Router| Providers[Ollama / OpenRouter / Gemini]
    Planner -->|Validated Execution Plan| Checkpoint[SwarmCheckpointManager]
    Coord --> Sched[SwarmDAGScheduler]
    Sched -->|Scoped Delegations| Agents[Collaborative Specialist Agents\nCoder / Security / Infra / Arch / Planner]
    Agents -->|Claims + Concrete Evidence| Consensus[AgentConsensusEngine]
    Consensus -->|Independent Peer Reviews| Reviewers[Independent Reviewers\nagent_reviewer / agent_security]
    Reviewers -->|Evidence Evaluation| Verdict[Consensus Verdict\nUNANIMOUS / CONTESTED / SPLIT]
    Sched -->|Post-Execution Results| Checkpoint
    Coord -->|13 Typed Lifecycle Events| SSE[SwarmEventStream / SSE]
```

## 2. Architectural Subsystems

| Subsystem | Module | Responsibility |
|---|---|---|
| **SwarmModelProviderRouter** | `packages/swarm/adapters/model_provider_router.py` | Unified router across Ollama (local PC-B), OpenRouter, and Gemini. Circuit breakers, health checks, JSON extraction. |
| **SwarmTaskPlanner (LLM Ext.)** | `packages/swarm/orchestrator/task_planner.py` | Prompt-based structured DAG decomposition, schema validation, cycle detection, and deterministic fallback. |
| **AgentConsensusEngine** | `packages/swarm/consensus/consensus_engine.py` | Independent peer reviews, evidence weighting, disagreement detection, non-majority consensus synthesis. |
| **SwarmCheckpointManager** | `packages/swarm/checkpoints/swarm_checkpoint_manager.py` | Atomic disk persistence (`.json`), credential scrubbing (`CredentialMasker`), restart recovery, idempotent resume. |
| **SwarmEventStream** | `packages/swarm/events/swarm_event_stream.py` | Authenticated text/event-stream broadcast of 13 swarm lifecycle events with correlation IDs. |
| **SwarmCoordinator** | `packages/swarm/coordinator.py` | Master controller uniting planning, consensus, checkpointing, scheduling, and SSE monitoring. |
