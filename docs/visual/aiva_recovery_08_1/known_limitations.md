# AIVA Recovery 08.1 — Known Limitations & Next Steps

## 1. Architectural Boundaries Established in 08.1

The objective of Recovery 08.1 was to establish the **Swarm Orchestration Core**: the agent registry, task planner, delegator, DAG scheduler, distributed compute router, and security gate.

The following capabilities were intentionally bounded to this milestone and represent known operational characteristics:

1. **Physical PC-A Node Connectivity**:
   - PC-A (`psking004`) has an authentic verified standalone deployment bundle (`deploy/pca-agent-bundle.zip`).
   - When PC-A is powered on and connected to the local Wi-Fi subnet (`10.192.171.194` or updated dynamic IP), heartbeats register automatically with Gateway.
   - When PC-A is offline or powered down, the cluster strictly blocks tasks requiring GPU or explicit PC-A affinity (no silent fallback).

2. **Heuristic Goal Decomposition vs LLM-Assisted Decomposition**:
   - `SwarmTaskPlanner` currently utilizes pattern-based semantic heuristics and explicit subtask specifications to produce deterministic DAGs.
   - Dynamic prompt-based LLM subtask decomposition with Ollama / OpenRouter / Gemini will be connected as an optional pluggable backend in Recovery 08.2.

3. **In-Memory Plan & Security State Persistence**:
   - Active plans, tokens, and audit events currently reside in thread-safe memory structures within the running coordinator process.
   - Durable disk persistence for cross-restart plan resumption will be added in Recovery 08.2.

4. **Android & Browser Automation Bridges**:
   - In accordance with the prompt's strict constraints, Android voice capture and browser automation were NOT modified or coupled during this distributed orchestration phase.
   - Agents for `agent_android` and `agent_desktop` are formally defined in the catalog and will be wired to their execution drivers in future phases.

## 2. Roadmap to Recovery 08.2

| Milestone | Target Capability |
|---|---|
| **Recovery 08.2** | Multi-Agent Collaborative Problem Solving (competitive agent consensus, synthesis pipelines, persistent plan checkpoints). |
| **Recovery 08.3** | Live SSE Visual Swarm Dashboard (real-time DAG graph visualization, agent state cards, node utilization telemetry). |
| **Recovery 09.0** | End-to-End Multimodal Integration (Voice -> Swarm Orchestrator -> Dual-Node Execution -> Physical Feedback). |
