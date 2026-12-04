# AIVA Phase 3 — Swarm Orchestration Specification

## 1. Executive Summary

Phase 3 upgrades AIVA's multi-agent swarm architecture to an asynchronous, DAG-based orchestration engine. The Swarm Orchestrator decomposes complex user intents into structured subtasks, sequences them according to dependency graphs, manages concurrent execution threads without resource collisions, and verifies outputs independently.

## 2. Core Architecture

### 2.1 Task Graph Model (DAG)
The execution engine is modeled as a Directed Acyclic Graph (`TaskDependencyGraph` in `packages/swarm/orchestrator/task_graph.py`). Each subtask is encapsulated as a `TaskGraphNode`:
- `task_id`: Unique deterministic identifier
- `objective`: Specific, bounded goal for the subtask
- `assigned_agent`: Specialist agent selected from the 14-agent catalog
- `assigned_node`: Target compute node (`node_pca`, `node_pcb`, `node_android`)
- `required_tools`: Explicit tool requirements (`powershell`, `ide`, `python`, etc.)
- `dependencies`: List of ancestor task IDs required prior to execution
- `resource_locks`: Mutex identifiers preventing simultaneous writes to identical files
- `status`: Lifecycle status (`PENDING`, `RUNNING`, `COMPLETED`, `FAILED`, `SKIPPED`)

### 2.2 Concurrency & Contention Management
- **Topological Dispatch**: `get_ready_nodes()` dynamically surfaces tasks whose parent dependencies have completed.
- **Resource Locking**: Before scheduling ready tasks to worker threads, `has_resource_conflict()` evaluates overlap between candidate `resource_locks` and currently active running tasks. Tasks with overlapping locks are deferred until running locks release.
- **Parallelism**: Independent task branches execute simultaneously using thread-safe execution pools.

### 2.3 Contradiction Detection
When parallel agents produce deliverables, `detect_contradictions()` compares output payloads for polarity discrepancies (e.g. Agent A asserting success while Agent B reports failure). Detected contradictions are flagged in the execution trace and require manual or higher-tier arbitration before transitioning to verified completion.

## 3. Verification & Evidence Trail

Every graph execution is recorded in the append-only `evidence_ledger.jsonl` via `ExecutionTruthfulnessEngine`. No task can transition to `COMPLETED_VERIFIED` without an independent verification receipt.
