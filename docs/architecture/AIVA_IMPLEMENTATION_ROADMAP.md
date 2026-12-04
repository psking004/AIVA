# AIVA Architecture Consolidation Roadmap

**Planning only. No phase in this document is started or authorized for implementation.** This roadmap preserves the current NestJS, Prisma/PostgreSQL, Redis, Ollama, Gemini, OpenRouter, Electron, React Native/Expo, Kotlin, and Python technology decisions. It introduces neither Anthropic nor DashScope.

## Phase 0 — Deployment and authority inventory

- **Objective:** Establish which backend/fabric is live, what state it owns, and what can be safely migrated.
- **Existing sources:** `backend/src/ai/ai.controller.ts`, `backend/src/ai/nodes/*`, `packages/swarm/nodes/*`, `apps/mobile/src/services/remote/*`, `apps/desktop/main.js`, `backend/prisma/*`, deployment config and existing `docs/AIVA_*` reports.
- **New files:** inventory/evidence matrix and deployment topology record only.
- **Dependencies:** read-only access to deployed service configuration, Postgres/Redis metadata, node runtime inventory, and owner policy decisions.
- **Backend:** map routes, auth guards, database tables, migrations, Redis usage, task ID/state stores.
- **Android:** record installed version, API base URL source, device identity mechanism, permissions/capabilities; do not reset identity.
- **Desktop PC-A and PC-B:** determine actual chat path, Ollama host/models, local speech services and node agent separately; inventory built-in microphone/speaker, Bluetooth adapter, headset/AirPods, OS audio APIs, permissions, formats, and button exposure on each host.
- **PC-A/PC-B:** capture signed live capabilities, service versions, reachability and actual hardware telemetry.
- **Database:** schema/backup/read-only consistency assessment; no migration.
- **Security:** do not print tokens; identify and plan credential rotation for source-embedded fallback credentials.
- **Regression/physical tests:** none in this discovery phase; observe current health read-only.
- **Rollback:** no runtime or data changes; remove only the planning artifacts if abandoned.
- **Completion:** owners and write authority identified for conversation, nodes, tasks, memory, tool registry, deployment, and secrets.

## Phase 1 — Conversation API and persistence authority

- **Objective:** Make Android and desktop share a session ID, persisted history, context builder, streaming contract, and reconnect semantics.
- **Existing sources:** `backend/src/ai/{ai.controller.ts,aiva.service.ts,memory/*}`, `apps/mobile/src/services/api/aiva-client.ts`, `apps/desktop/{main.js,preload.js}`, `apps/desktop/src/App.tsx`.
- **New files:** versioned DTO/event schemas and shared client contract package if no suitable existing package exists.
- **Dependencies:** Phase 0; stable auth/device identity; migration/compatibility policy.
- **Backend:** unify `/ai/chat` and `/ai/stream` through same `AIVAService` prompt/context path; persist turn state before emitting; add idempotent turn IDs, event sequence and cancellation.
- **Android:** use common conversation/stream API, resume via cursor, preserve existing auth and conversation ID; persist offline turns in the client journal defined by `AIVA_API_CONTRACTS.md`.
- **Desktop PC-A and PC-B:** make shared API default on both endpoints; retain explicit local-only fallback with offline journal/sync semantics from `AIVA_API_CONTRACTS.md`. Provide the same chat/voice controls and model/provider selection on each PC.
- **PC-A:** no change unless local inference adapter needed by router.
- **PC-B:** no mandatory dependency for text chat.
- **Database:** add only required turn/request/event metadata through additive Prisma migration; dual-write/shadow read before cutover.
- **Security:** enforce owner-scoped conversation IDs, request idempotency, no provider secrets on clients.
- **Regression tests:** contract tests for create/continue/retry/resume/cancel, concurrent turns, auth, offline UUID/idempotent sync, client ordering, and conflicting offline branches.
- **Physical acceptance:** test the same persistent conversation on all three endpoints; alternate endpoints, kill/reconnect clients, create turns while offline, reconnect and sync, and confirm restored context and no duplicate turns on each.
- **Rollback:** feature flag to old endpoint; additive schema remains backward-compatible; stop new writes before reverting read path.
- **Completion:** same turn IDs/history visible from all three endpoints and streaming includes retrieved context; offline-created turns synchronize once with stable IDs and deterministic causal ordering.

## Phase 2 — Tool registry, policy, and audit unification

- **Objective:** One discoverable registry while keeping execution on authorized owning node.
- **Existing sources:** `backend/src/ai/tools/registry.ts`, `agents/*`, `intent.classifier.ts`, `packages/tools/*`, `packages/swarm/nodes/{auth,adapters,verifier}.py`, Kotlin Android `node/*`.
- **New files:** typed capability manifest and tool adapter contract if absent.
- **Dependencies:** Phase 0 identity and risk/approval matrix.
- **Backend:** expose registry metadata and policy decision API; turn agent calls into typed, correlated tasks.
- **Android:** report actual allowlisted native actions; preserve risk-tier checks and receipt signing.
- **Desktop:** register local application/coding tools with explicit scopes; no arbitrary shell access via assistant by default.
- **PC-A:** advertise Ollama/model and approved workload capabilities.
- **PC-B:** publish gateway tools as adapters, not a second registry authority.
- **Database:** durable approval/audit/task references and capability versions.
- **Security:** exact parameter binding, user confirmation for sensitive effects, audit redaction, assignment/receipt verification.
- **Regression tests:** unsupported capability, wrong node, expired approval, duplicate task/receipt, replay, forged receipt, parameter mutation, tool timeout.
- **Physical acceptance:** separately approve and execute harmless action on each relevant node; verify audit record and terminal receipt.
- **Rollback:** route selected tool IDs back through existing adapters; disable new registry advertisement without removing old executors.
- **Completion:** all exposed tools have owner, schema, risk tier, permission, node requirement, audit event, timeout, and verifier.

## Phase 3 — Durable tri-node registry and task recovery

- **Objective:** Remove PC-B as mandatory coordinator and make task state recoverable.
- **Existing sources:** `packages/swarm/nodes/{orchestrator.py,gateway.py,protocol.py,node_agent.py,standalone_pc_a_agent.py}`, `backend/src/ai/nodes/*`, Android identity manager.
- **New files:** versioned registration/task protocol and durable queue adapter as needed.
- **Dependencies:** Phase 1 correlation IDs and Phase 2 capability/policy definitions; decide which current fabric is public authority.
- **Backend:** durable registration, leases, task state machine, outbox/inbox, retry policy, reconciliation APIs.
- **Android:** outbound-only authenticated transport with resumable poll/ack/receipt; no inbound connectivity requirement.
- **Desktop:** register user-facing desktop node and restore chat/task state after reconnect.
- **PC-A:** secure outbound agent and live hardware/model telemetry.
- **PC-B:** optional coordinator/worker; no exclusive queue or registry.
- **Database:** node registry, task attempts, receipts, leases, idempotency keys; Redis accelerates notifications only.
- **Security:** use the single selected node-authentication profile in `AIVA_API_CONTRACTS.md` (TLS plus Ed25519 signatures), including enrollment, rotation, revocation, task/receipt binding, replay resistance, and least privilege; do not introduce an alternate mTLS profile.
- **Regression tests:** gateway restart, DB/Redis outage, duplicated poll, stale heartbeat, node replacement, uncertain execution, retry safety, simultaneous workloads.
- **Physical acceptance:** PC-B off while Android and PC-A register/communicate through cloud; bring PC-B back and reconcile; test PC-A off and both PCs off.
- **Rollback:** gateway adapter can continue old protocol; preserve task schema compatibility and exportable queue snapshots.
- **Completion:** no task loss on coordinator restart and no PC-B dependency for chat or recovery.

## Phase 4 — Streaming voice, audio devices, and unified cancellation

- **Objective:** Deliver incremental transcript, response, and audio with reliable barge-in on PC-A, PC-B, and Android, with shared conversation continuity and a first-class cross-platform Audio Device Manager.
- **Existing sources:** Android voice/Kotlin modules and wake-word package; desktop Electron `main.js`, `src/App.tsx`, Whisper/Kokoro/wake-gate/latency tracker; Nest `voice-pipeline.service.ts`, `ai.controller.ts`, provider stream methods.
- **New files:** media framing contract, VAD/STT/TTS adapters, per-platform Audio Device Manager (Windows and Android implementations), audio settings UI, latency telemetry schema if absent.
- **Dependencies:** Phase 1 stream/cancel lifecycle; OS audio APIs and device-change events on each supported Windows/Android version; microphone consent and cloud data policy. Phase 3 live capability/resource telemetry is required before routing interactive voice workloads to remote PC-A/PC-B workers or using GPU/queue-aware scheduling. The endpoint-local audio manager, local STT/TTS, and cloud conversation path do not wait on remote-node telemetry.
- **Backend:** unify voice session IDs with conversation turns; propagate abort signals to model/tools; emit response/audio events and route/session metadata.
- **Android:** maintain local wake and playback; add bounded incremental audio handling, device enumeration/selection, route callbacks and echo-aware interruption; retain native TTS fallback.
- **Desktop PC-A and PC-B:** each must expose a complete chat/voice endpoint; adapt local Whisper/Kokoro to the same control events; add independent mic/speaker selection, device status, reconnect fallback, headset controls when OS-exposed, and local/cloud mode.
- **PC-A:** optional GPU acceleration for supported speech/model workloads, enabled only after Phase 3 live GPU/capacity telemetry and bounded interactive-priority scheduling are available.
- **PC-B:** optional secondary speech processing/coordination, enabled only after Phase 3 capability/queue telemetry; voice must continue on PC-A or Android when PC-B is unavailable.
- **Database:** persist session/turn metadata and metrics, not raw audio by default.
- **Security:** transport encryption, short-lived stream authorization, explicit mic state, data egress rules.
- **Regression tests:** endpoint timing, partial vs final transcript, duplicate finals, cancellation races, network loss, audio sequence/backpressure, device removal/addition, independent input/output switching, route callback races, permission/mute state, duplicate session prevention.
- **Physical acceptance (source-level implementation is not a pass):** normal conversation on PC-A, PC-B, and Android; Bluetooth headset on each; AirPods on PC-A, PC-B, and Android; microphone switching mid-conversation; headset disconnect during playback; reconnect without context loss; interrupt AIVA during speech; continue the same conversation on another device; PC-B offline while PC-A continues; PC-A offline while PC-B continues. Record OS/audio device IDs, negotiated input/output formats, selected microphone/speaker, permission/mute state, route recovery, turn IDs, first-audio latency, and interruption latency. Do not assume AirPods controls/codecs/mic quality match across platforms.
- **Rollback:** retain existing full-buffer TTS and text chat behind feature flags.
- **Completion:** first audible chunk arrives before generation completes; barge-in stops local audio and server work; no duplicate side effects; all three endpoints pass headset/device-switch/reconnect tests and continue shared context; PC-A and PC-B each function independently. Bluetooth pairing remains owned by the OS.

## Phase 5 — Consolidated memory and knowledge retrieval

- **Objective:** One provenance-aware system for conversation, preferences, projects, documents, decisions, and execution history.
- **Existing sources:** Nest `backend/src/ai/memory/*`, Prisma files module, `ResearchAgent`; Python `packages/memory/*`; existing memory architecture docs.
- **New files:** canonical memory schema/index migration and import tooling as needed.
- **Dependencies:** Phase 1 durable conversation IDs; retention, egress, connector, and deletion policy decisions.
- **Backend:** ingestion pipeline, owner/project ACL filters, hybrid retrieval, citation objects, historical turn search.
- **Android:** ask/review/correct memory through same API; no local competing authority.
- **Desktop:** expose project/repository/build artifact ingestion with user-approved scopes.
- **PC-A:** optional local embedding provider; PC-B may cache retrieval only.
- **Database:** additive tables and durable vector backing; retain source IDs, offsets, model versions and checksums.
- **Security:** enforce ACL before ranking, deletion propagation, sensitive-field encryption, audit access.
- **Regression tests:** cross-user isolation, retrieval/citation grounding, deletion, deduplication, old-version embeddings, provider failure.
- **Physical acceptance:** ask about explicitly ingested decision, uploaded file and build log; verify source and citation on both clients.
- **Rollback:** shadow retrieval, compare results, feature-flag read path; preserve old JSON stores until reconciliation.
- **Completion:** all supported memory types have source/retention/ACL and answers cite retrievable evidence.

## Phase 6 — Scheduling, observability, and operational hardening

- **Objective:** Meet latency, fairness, capacity, and recovery goals across real workloads.
- **Existing sources:** `ModelRouterService`, compute scheduler, node telemetry and `latency-tracker.js`.
- **New files:** SLO dashboard/runbooks only if no existing observability layer covers it.
- **Dependencies:** live node metrics from Phase 3; streaming path from Phase 4.
- **Backend:** queue fairness, resource-aware scheduling, provider circuit state, cost/latency tracing.
- **Android/Desktop:** surface degraded state and actual selected provider/node without leaking secrets.
- **PC-A/PC-B:** publish hardware load/VRAM/thermal state and accept bounded work leases.
- **Database:** no new data model unless SLO traces need durable correlation; high-volume metrics go to approved telemetry store.
- **Security:** ensure diagnostics redact transcript, token, and private document content.
- **Regression tests:** load, provider failures, CPU/GPU saturation, simultaneous voice/task requests, Redis/database/network outages.
- **Physical acceptance:** measured load on PC-A GPU and PC-B CPU, Android thermal/battery, cloud fallback, full outage matrix.
- **Rollback:** retain conservative static limits and disable adaptive scheduling by flag.
- **Completion:** published SLOs met under representative physical workload with tested recovery and no unapproved data egress.

## Recommended implementation order

Phase 0 inventory → Phase 1 shared conversation/session → Phase 2 tool/policy contracts → Phase 3 durable node/task fabric → Phase 4 voice streaming → Phase 5 memory consolidation → Phase 6 scheduling and SLO hardening. Phase 2 and Phase 3 may share protocol design, but execution should not precede stable identity and security contracts.

Each phase requires a separate implementation authorization. This document does not begin any phase.
