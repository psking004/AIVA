# AIVA Recovery 08.2 — SSE Live Event Streaming Catalog

## 1. Overview & Protocol Specification

To provide full observability into collaborative multi-agent execution, Recovery 08.2 implements `SwarmEventStream` (`packages/swarm/events/swarm_event_stream.py`).

The stream broadcasts events formatted as standard Server-Sent Events (`text/event-stream` RFC 8895) over HTTP or internal event buses. Every event contains a monotonic event ID, an event type, and a structured JSON payload containing timestamps and correlation IDs (`plan_id`, `subtask_id`, `ticket_id`, `node_id`, `agent_name`).

---

## 2. Event Payload Schema

```
id: <integer_sequence_id>
event: <event_type>
data: {
  "event_type": "<event_type>",
  "plan_id": "<plan_id>",
  "subtask_id": "<subtask_id_optional>",
  "agent_name": "<agent_name_optional>",
  "node_id": "<node_id_optional>",
  "ticket_id": "<ticket_id_optional>",
  "timestamp": "2026-11-27T08:51:22.124Z",
  "payload": { ... }
}
```

---

## 3. Comprehensive Lifecycle Event Catalog

The 13 distinct lifecycle events emitted by the swarm coordination layer:

| # | Event Type | Description | Key Payload Fields |
|---|------------|-------------|--------------------|
| 1 | `plan_created` | Emitted when a new user objective is decomposed into a multi-agent DAG. | `objective`, `subtask_count`, `risk_tier` |
| 2 | `subtask_scheduled` | Emitted when a subtask is queued and dependencies are resolved. | `assigned_agent`, `assigned_node`, `dependencies` |
| 3 | `subtask_started` | Emitted when an agent begins execution of a subtask. | `agent_name`, `node_id`, `ticket_id` |
| 4 | `subtask_progress` | Emitted during execution with intermediate progress or telemetry. | `progress_pct`, `status_message` |
| 5 | `subtask_completed` | Emitted when a subtask completes successfully and results are available. | `result_summary`, `duration_ms` |
| 6 | `subtask_failed` | Emitted when a subtask execution fails, errors, or times out. | `error`, `error_type`, `retryable` |
| 7 | `consensus_requested` | Emitted when independent cross-agent verification is initiated. | `claim_id`, `author_agent`, `reviewer_agents` |
| 8 | `review_submitted` | Emitted when an independent reviewer agent submits a verdict. | `reviewer_agent`, `agreed`, `confidence` |
| 9 | `consensus_reached` | Emitted when the consensus engine determines agreement. | `verdict` (`UNANIMOUS`, `MAJORITY`, `CONFLICT`), `score` |
| 10 | `node_dispatched` | Emitted when an execution payload is transmitted to a remote node. | `target_node_id`, `action`, `endpoint` |
| 11 | `checkpoint_saved` | Emitted when a durable state snapshot is committed to disk. | `plan_id`, `subtasks_completed`, `path` |
| 12 | `checkpoint_resumed` | Emitted when a plan is rehydrated and resumed from disk snapshot. | `resumed_subtasks`, `skipped_subtasks` |
| 13 | `plan_completed` | Emitted when all DAG stages and consensus reports are finalized. | `status`, `duration_seconds`, `final_verdict` |

---

## 4. Client Integration Example

Clients (frontend web dashboards, CLI watchers, or desktop notification hooks) subscribe to `/api/swarm/events?plan_id=<plan_id>`:

```javascript
const eventSource = new EventSource('/api/swarm/events?plan_id=plan-1234');

eventSource.addEventListener('subtask_started', (event) => {
  const data = JSON.parse(event.data);
  console.log(`[Swarm] Agent ${data.agent_name} started subtask ${data.subtask_id} on ${data.node_id}`);
});

eventSource.addEventListener('consensus_reached', (event) => {
  const data = JSON.parse(event.data);
  console.log(`[Consensus] Claim ${data.payload.claim_id}: ${data.payload.verdict} (Confidence: ${data.payload.confidence_score})`);
});
```

---

## 5. Verification & Test Evidence

Tested in `tests/test_collaborative_multi_agent_intelligence.py`:
- `test_11_event_stream_emission`: Emits events and asserts proper RFC formatting, correlation IDs, and sequence continuity.
- `test_12_event_stream_subscriber_filtering`: Tests stream subscription and plan-specific filtering.
