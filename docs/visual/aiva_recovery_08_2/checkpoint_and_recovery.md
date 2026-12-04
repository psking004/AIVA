# AIVA Recovery 08.2 — Durable Checkpoint & Restart Recovery Specification

## 1. Overview & Objectives

In distributed multi-agent operations, complex collaborative plans may take considerable time to execute across multiple agents and compute nodes. In the event of process restarts, node disconnects, or unexpected system terminations, multi-agent state must not be lost, nor should previously completed subtasks be re-executed unnecessarily.

Recovery 08.2 establishes `SwarmCheckpointManager` (`packages/swarm/checkpoints/swarm_checkpoint_manager.py`), a durable state persistence engine designed to:
- Atomically record plan state, DAG execution progress, subtask outputs, consensus results, and node routing tables to disk.
- Scrub sensitive authentication credentials, tokens, and passwords prior to disk persistence via `CredentialMasker`.
- Rehydrate plan execution contexts following application or node crashes.
- Enforce **idempotent resume** with strict duplicate execution prevention.

---

## 2. Durable Snapshot Architecture

Snapshots are stored as JSON files under `backend/data/swarm_checkpoints/<plan_id>.json`.

### 2.1 Schema Definition (`SwarmDurableSnapshot`)

```json
{
  "plan_id": "plan-c0ffeebabe-1234",
  "objective": "Audit web backend authentication security",
  "status": "in_progress",
  "created_at": "2026-11-27T08:50:00Z",
  "updated_at": "2026-11-27T08:52:15Z",
  "stages": [
    ["sub_1_code_analysis", "sub_2_sec_analysis"],
    ["sub_3_perf_analysis"],
    ["sub_4_synthesis"]
  ],
  "subtasks": {
    "sub_1_code_analysis": {
      "id": "sub_1_code_analysis",
      "assigned_agent": "CodeAnalysisAgent",
      "status": "completed",
      "assigned_node": "aiva-node-pc-b",
      "result": { "issues_found": 0 }
    },
    "sub_2_sec_analysis": {
      "id": "sub_2_sec_analysis",
      "assigned_agent": "SecurityReviewerAgent",
      "status": "failed",
      "assigned_node": "aiva-node-pc-a",
      "error": "Connection timeout"
    }
  },
  "consensus_reports": {},
  "metadata": {
    "resumed_count": 0,
    "last_checkpoint_trigger": "subtask_completed"
  }
}
```

---

## 3. Secret Scrubbing & Data Hygiene

Before saving any state snapshot to disk, `SwarmCheckpointManager._sanitize_data` recursively traverses dictionaries, lists, strings, and primitives.

### Credential Masking Rules:
- Keys matching known secret patterns (`token`, `auth`, `password`, `secret`, `credential`, `key`, `bearer`, `signature`) have their values replaced with `[MASKED_CREDENTIAL]`.
- String values containing JWT headers, Bearer tokens, or API key signatures are regex-scrubbed.
- Ensures local and shared checkpoint storage never exposes credentials or sensitive tokens in plaintext at rest.

---

## 4. Idempotent Resumption & Duplicate Execution Prevention

When `SwarmCoordinator.resume_plan(plan_id)` is invoked:
1. `SwarmCheckpointManager.load_snapshot(plan_id)` loads the sanitized snapshot from disk.
2. The orchestrator rehydrates the original `DecomposedTaskPlan`.
3. An execution filter intercepts task scheduling:
   - Any subtask whose status in the snapshot was `COMPLETED` is immediately skipped; its cached result is retrieved directly from the snapshot without issuing a task dispatch.
   - Any subtask whose status was `FAILED`, `PENDING`, or `SCHEDULED` is re-evaluated and scheduled for dispatch to an active, capable compute node.
4. Downstream dependent subtasks receive outputs from both the recovered snapshot and the newly executed subtasks.
5. Duplicate execution count is strictly 0 for already finalized subtasks.

---

## 5. Verification & Test Evidence

Tested in `tests/test_collaborative_multi_agent_intelligence.py`:
- `test_08_checkpoint_creation_and_rehydration`: Validates atomic snapshot writing and deserialization.
- `test_09_checkpoint_secret_scrubbing`: Validates that auth tokens and passwords in task outputs are scrubbed.
- `test_10_duplicate_execution_prevention`: Validates that completed subtasks are never re-dispatched upon resume.
