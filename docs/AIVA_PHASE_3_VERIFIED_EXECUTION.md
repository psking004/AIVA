# AIVA Phase 3 — Verified Execution & Truthfulness Engine

## 1. Overview

The Execution Truthfulness Engine (`ExecutionTruthfulnessEngine` in `packages/swarm/lifecycle/truthfulness_engine.py`) is the central authority ensuring AIVA never fabricates background execution, false completion claims, or phantom node availability.

## 2. The 25-State Task Lifecycle

Tasks transition through a formal 25-state machine enforcing rigorous causality:
1. `CREATED`: Initial task intent logged.
2. `PLANNING`: Intent decomposed into execution plan / DAG.
3. `WAITING_FOR_DEPENDENCY`: Subtask waiting on prior graph nodes.
4. `QUEUED`: Ready for resource allocation.
5. `NODE_SELECTION`: Evaluating target node capabilities.
6. `NODE_WAKE_REQUESTED`: Wake-on-LAN packet transmitted.
7. `NODE_WAKING`: Bounded polling for network readiness.
8. `NODE_READY`: Node connection and agent port verified.
9. `APPLICATION_LAUNCH_REQUESTED`: Launching target IDE or terminal.
10. `APPLICATION_READY`: Application confirmed running in foreground.
11. `TASK_DISPATCHED`: Payload transmitted to execution agent.
12. `EXECUTION_ACKNOWLEDGED`: Agent acknowledges receipt.
13. `EXECUTION_CONFIRMED`: Process PID and initial handshake confirmed.
14. `RUNNING`: Process actively executing with verifiable PID and heartbeat.
15. `PROGRESS_OBSERVED`: Interim telemetry, log output, or file changes recorded.
16. `WAITING`: Temporarily blocked on external input or timer.
17. `RECOVERING`: Reconciling state after interruption or crash.
18. `CANCELLATION_REQUESTED`: Cooperative abort requested.
19. `CANCELLED`: Process terminated cleanly on user request.
20. `VERIFYING`: Independent verification checks running against output.
21. `COMPLETED_VERIFIED`: All verification receipts passed and physical evidence confirmed.
22. `COMPLETED_UNVERIFIED`: Completed without verifiable artifact proof (demoted).
23. `FAILED`: Execution error or verification check failure.
24. `FAILED_TO_LAUNCH`: Process or node failed to start.
25. `INTERRUPTED`: Heartbeat timeout or abrupt process termination.

## 3. Atomic Evidence Ledger

All state transitions, process IDs, tool outputs, and verification receipts are appended to `backend/data/tasks/evidence_ledger.jsonl`.
- Immutable append-only format.
- Automatic credential redaction via `sanitize_evidence_data()`.
- Thread-safe serialization across distributed workers.

## 4. Rejection of False Claims

The truthfulness engine strictly enforces the following invariants:
- **No Instant RUNNING**: A task cannot enter `RUNNING` without prior `EXECUTION_ACKNOWLEDGED` and a live process PID or active heartbeat.
- **No Fabricated COMPLETED_VERIFIED**: Attempting to complete a task without an independent verification receipt results in automatic demotion to `COMPLETED_UNVERIFIED`.
- **Stale Heartbeat Detection**: If a worker or node fails to send heartbeats, the task is marked `INTERRUPTED`, never assumed to be running or finished.
