# AIVA Swarm Orchestration Core — Architecture Specification

## 1. Executive Overview

The Swarm Orchestration Core represents AIVA's primary multi-agent coordinator, bridging user intent and autonomous agent delegation with authenticated distributed execution across heterogeneous compute nodes (**PC-A** with NVIDIA RTX 3050 and **PC-B** with Intel Iris Xe).

```mermaid
flowchart TD
    User([User Objective / Intent]) --> Coord[SwarmCoordinator]
    Coord --> Planner[SwarmTaskPlanner]
    Planner -->|Subtask Definitions + Dependencies| Gate[SwarmSecurityManager / Gate]
    Gate -->|Authorized DAG Plan| Sched[SwarmDAGScheduler]
    Sched -->|Subtasks via Bounded Pool| Delegator[AgentDelegator]
    Delegator -->|Capability Lookup| Reg[SwarmAgentRegistry\n14 Specialist Agents]
    Delegator -->|Compute Affinity / Specs| Router[DistributedComputeRouter]
    Router -->|Node PC-A: GPU / 16 Cores| NodeA[PC-A Node: psking004]
    Router -->|Node PC-B: 12 Cores| NodeB[PC-B Node: Cosmic_004]
    NodeA -->|Receipt + Evidence| Verifier[TaskVerifier]
    NodeB -->|Receipt + Evidence| Verifier
    Verifier -->|Verification Verdict| Sched
    Sched -->|Aggregated Outputs| Coord
```

## 2. Core Subsystems & Contracts

| Subsystem | Module Path | Primary Responsibility | Key Interfaces |
|---|---|---|---|
| **SwarmAgentRegistry** | `packages/swarm/registry/swarm_agent_registry.py` | Tracks all 14 specialist agents, capabilities, tools, concurrency bounds, and real-time health telemetry. | `get_agent()`, `acquire_workload()`, `release_workload()`, `find_agents_for_capability()` |
| **SwarmTaskPlanner** | `packages/swarm/orchestrator/task_planner.py` | Decomposes goals into dependency-ordered DAG subtasks; identifies parallel stages; screens for protected actions. | `plan_objective()`, `decompose_objective()`, `approve_plan()`, `reject_plan()` |
| **DistributedComputeRouter** | `packages/swarm/compute/node_router.py` | Hardware-aware routing (NVIDIA RTX 3050 vs Intel Iris Xe, core counts), zero silent fallback, and dispatch. | `select_node_for_task()`, `select_node_for_subtask()`, `dispatch_remote_task()` |
| **AgentDelegator** | `packages/swarm/orchestrator/delegator.py` | Matches agent profiles, creates tickets, executes locally or remotely, handles retry loops, validates outputs. | `delegate_subtask()`, `_execute_ticket()` |
| **SwarmDAGScheduler** | `packages/swarm/scheduler/dag_scheduler.py` | Bounded concurrent thread pool, topological dependency execution, resource locks, failure isolation, cancellation tokens. | `execute_plan()`, `CancellationToken` |
| **SwarmSecurityManager** | `packages/swarm/security/swarm_security.py` | Cryptographically signed HMAC-SHA256 capability tokens, default-deny tool allowlists, prompt injection quarantine, audit logging. | `mint_task_token()`, `validate_token()`, `authorize_tool_invocation()` |
| **SwarmCoordinator** | `packages/swarm/coordinator.py` | Master facade unifying Planner, Delegator, Scheduler, Router, and Security Gate. | `execute_objective()`, `create_plan()`, `execute_plan()`, `get_cluster_status()` |

## 3. Hardware Asymmetry & Zero-Fallback Policy

The cluster operates across two physically distinct compute nodes established in Recovery 07.1.2:
- **PC-A (`psking004`)**: Windows 11 Build 26200, 16 CPU cores, NVIDIA GeForce RTX 3050 Laptop GPU (4 GB VRAM).
- **PC-B (`Cosmic_004`)**: Windows 11, 12 CPU cores, Intel Iris Xe Graphics.

Under the **Zero Silent Fallback Policy**:
1. Any task targeting PC-A explicitly, or requiring `gpu_compute` / `cuda_acceleration`, must strictly route to PC-A.
2. If PC-A is offline or unregistered, the system raises an explicit `EXPLICIT_ROUTING_FAILED` or `GPU_RESOURCE_UNAVAILABLE` error.
3. The system NEVER silently falls back to PC-B for GPU workloads.
