# AIVA Stability Roadmap

**Status:** Proposed recovery plan; no phase work was started by this assessment.  
**Planning basis:** `AIVA_SYSTEM_STABILITY_ASSESSMENT.md` and `AIVA_CONSOLIDATION_PROPOSAL.md`.

## Dependency map

```text
Phase 0: repository + production/runtime truth
   └── Phase 1: backend, database, credentials, health and durable operations
         └── Phase 2: one conversation API, context, persistence and routing
               ├── Phase 3: PC-A/PC-B endpoints and voice reliability
               └── Phase 4: Android endpoint and voice integration
                     └── Phase 5: unified device registry/task fabric
                           └── Phase 6: agents, tools, automation and advanced capabilities
```

Phases 3 and 4 may use the same Phase 2 contracts in parallel only after the contract is frozen; Phase 5 must not become a dependency for ordinary cloud conversations. Phase 6 is blocked until authorization, audit, durable task state and endpoint verification are accepted.

## Phase 0 — Repository and runtime truth

**Goal:** Replace assumptions and documentation claims with current, reproducible evidence.

**Work:**

- Record source HEAD, dirty paths, deployed revision, Render services/config-key presence, actual routes and sanitized logs.
- Verify Supabase endpoint class/reachability, Prisma schema/migrations and the originating DB health error using authorized read-only access.
- Identify PC-A and PC-B from actual host identity; verify local AIVA service, Ollama and node registration separately. Inspect Android version and existing heartbeat state without dispatching a task.
- Map every conversation, provider, memory, node, task, voice and security entry point to an actual caller.
- Preserve a physical-vs-unit-vs-simulation-vs-production evidence ledger.

**Acceptance criteria:**

1. Every production service has a service ID, deployed SHA, process owner, route list and sanitized health/log evidence.
2. Database query and migration state are confirmed without writes; health/readiness error cause is identified or explicitly marked access-blocked.
3. Each PC and Android endpoint has a confirmed host/device identity, app version, service state and heartbeat evidence or a precise unavailable reason.
4. A source call graph lists one actual caller/owner for each current conversation, routing and task path, or labels the path unused/unknown.
5. No existing worktree change is lost; unrelated dirty paths are excluded from future builds.

**Dependencies:** None.  
**Current state:** **Incomplete**; see system assessment checklist.

## Phase 1 — Core backend and infrastructure stability

**Goal:** Make the selected backend start, report readiness truthfully and preserve durable data across restarts.

**Work:**

- Reconcile Render start/build configuration, Prisma client generation, migration policy, runtime schema and health checks.
- Validate database and Redis behavior under connection loss/recovery; distinguish liveness from readiness.
- Remove secret-bearing logs and source fallback credentials; establish per-environment secret inventory/rotation procedures.
- Add sanitized correlation IDs, structured error classification and startup dependency reporting.
- Define backups, restore rehearsal, deploy rollback, and dependency ownership.

**Acceptance criteria:**

1. Reproducible clean build and deployment SHA recorded; deployed SHA matches approved source.
2. `/health` is liveness-only and `/health/ready` fails unless a real DB query succeeds; Redis degraded mode is explicit and tested.
3. Required Prisma migrations are applied exactly once under the approved pipeline; no application startup migration side effect.
4. A staging restart/recovery test preserves user, conversation, task and audit records.
5. Secret-scanning and log tests prove credentials never appear in output; credentials are rotated after approval.

**Dependencies:** Phase 0's production evidence and data/rollback plan.  
**Exit gate:** All critical security and database recovery findings have documented closure evidence.

## Phase 2 — Unified conversational runtime

**Goal:** Route text, voice transcripts, streaming and follow-ups through one conversation owner.

**Work:**

- Use `AIVAService` as the online turn coordinator; make non-streaming and streaming use the same context, auth, model policy and persistence services.
- Define conversation, turn, audio-session and event IDs; add explicit cancel/disconnect/retry semantics.
- Centralize provider selection and local/cloud privacy/budget rules in `ModelRouterService`.
- Establish Prisma as canonical transcript and durable-memory storage; Redis remains cache, clients use an offline outbox only.
- Remove direct provider routing from endpoints after behavior parity.

**Acceptance criteria:**

1. Desktop, mobile and web contract tests submit the same text-turn contract and get identical auth, context and persistence semantics.
2. Both SSE and normal response paths store one user/assistant pair linked to the same conversation/turn IDs.
3. Client disconnect, cancellation, duplicate turn, stream retry and provider timeout tests leave a valid single terminal state.
4. Routing policy tests cover Ollama, OpenRouter, Gemini, unavailable provider, local-only privacy and cloud budget without client override.
5. A multi-device test resumes one conversation with stable ordering after switching clients; offline replay is idempotent.

**Dependencies:** Phase 1 backend/database readiness.  
**Exit gate:** One route owner and one provider-policy owner demonstrated by tracing all clients.

## Phase 3 — Desktop endpoints and voice reliability

**Goal:** Make PC-A and PC-B independent conversational endpoints with safe, opt-in voice.

**Work:**

- Keep Electron/React; route both PCs through the Phase 2 contract and retain local inference only through controlled provider adapters.
- Persist wake-listening preference as disabled by default, ensure no startup microphone capture, and maintain one microphone owner.
- Stabilize Windows wake, streaming STT, interruption/barge-in, incremental TTS, playback echo suppression, device switching and session recovery.
- Test PC-A and PC-B independently and with either device offline.

**Acceptance criteria:**

1. Fresh install and app restart remain `WAKE_DISABLED` until explicit opt-in; logs prove no microphone capture before enable.
2. On both PCs, real microphone input, final transcript, model response and incremental TTS complete with correlated turn IDs; cancel/barge-in stops capture/playback and reaches idle.
3. Ordinary speech, TTS loopback, listener restart, device disconnect/reconnect and selected input/output switching produce no false wake and preserve the conversation.
4. Test built-in audio, a Bluetooth headset and AirPods separately on both PCs; document OS-reported device names and supported codec/route limitations.
5. PC-A works without PC-B; PC-B works without PC-A; cloud conversation works without either node; offline degraded mode is explicit.
6. Each PC receives a clean, isolated build from a reviewed source revision; no unrelated worktree change is packaged.

**Dependencies:** Phase 2 API and routing contracts.  
**Exit gate:** Physical acceptance evidence from both named PCs; unit tests alone do not satisfy this phase.

## Phase 4 — Android conversational integration

**Goal:** Make Android an independent endpoint for text and voice using the same conversation API.

**Work:**

- Migrate node heartbeat/task integration off a competing private gateway dependency where required by the chosen API.
- Align Android native voice session lifecycle, SpeechRecognizer/AudioRecord ownership, TTS, interruption and foreground restrictions to Phase 2 contracts.
- Add offline transcript outbox and deterministic replay with stable conversation/turn IDs.
- Preserve least-permission behavior and user-controlled microphone activation.

**Acceptance criteria:**

1. Installed signed build version/hash is recorded; normal launch shows text conversation with no implicit audio capture.
2. Physical text, voice, follow-up, cancel, TTS interruption and app background/foreground tests complete through the shared API.
3. Android joins an existing desktop conversation, sends ordered turns and receives the same stored history after reconnect.
4. AirPods Bluetooth input/output are physically tested on Android and documented with Android/OEM codec, route and control limitations.
5. Offline turns persist locally, upload once after reconnect and do not duplicate or reorder server turns.
6. Registration and heartbeat are observed without a task dispatch; task execution remains gated until Phase 5.

**Dependencies:** Phase 2 API; Phase 3 platform-neutral voice and turn contract.  
**Exit gate:** Physical Android acceptance and current installed version evidence.

## Phase 5 — Device fabric and distributed resources

**Goal:** One durable node registry and task protocol with authenticated execution and receipts.

**Work:**

- Make one control plane authoritative; use durable node/task records and explicit offline/expiry behavior.
- Complete TLS + per-install Ed25519 enrollment, key ID rotation/revocation, signed assignment/receipt binding, anti-replay and audit. Retire shared HMAC only after a time-bounded protocol migration.
- Make node adapters for PC-A, PC-B and Android enforce assignment, allowed capability, approval and bounded execution locally.
- Keep LAN discovery an optimization; cloud task/conversation operation must not silently require PC-B.

**Acceptance criteria:**

1. All endpoints register with unique stable identity and heartbeat; repeated registration, revocation and key rotation tests pass.
2. One task is assigned to exactly one node; wrong-node, duplicate, expired, replayed, altered-task, altered-receipt and unsupported-capability tests reject.
3. A verified receipt links to the original task, node, action, result digest and approval/audit event; terminal status survives service restart.
4. Simultaneous node loss, network partition and restart recover without duplicate side effects; unknown execution outcome remains `UNKNOWN`, not success.
5. Security review confirms no arbitrary shell/path bypass and no secret appears in logs.

**Dependencies:** Phase 1 durable backend and Phase 2 API identity; Phase 4 registration contract.  
**Exit gate:** Cross-node physical test on all three endpoints and independent receipt-verifier evidence.

## Phase 6 — Agents, tools, automation and advanced capabilities

**Goal:** Add higher-risk capabilities only over stable, auditable task and conversation foundations.

**Work:**

- Select one primary agent runtime; expose tools through capability registry with least privilege.
- Require policy decision, human approval where applicable, bounded parameters, execution receipts and audit.
- Add IDE, browser, desktop, research, vision and automation integrations one capability at a time.
- Add budgets, timeouts, cancellation, checkpoint/recovery and user-visible progress.

**Acceptance criteria:**

1. Every tool has an owner, capability ID, risk tier, input schema, timeout, approval rule, output schema and audit correlation.
2. Denied/unapproved tasks perform zero external side effects; approval tokens are single-use and bound to exact parameters.
3. Each supported agent task has deterministic replay/unit tests and an end-to-end test on the target endpoint.
4. Worker crashes, cancellation and lost receipt produce explicit non-success terminal states and resumable checkpoints.
5. Cost, resource use, success/failure and security metrics are observable without logging private transcript/audio content by default.

**Dependencies:** Phase 5 security and durability acceptance.  
**Exit gate:** Threat model and human approval boundary reviewed for each added capability.

## Roadmap-wide evidence rules

- A unit test proves a function contract, not a physical endpoint.
- A simulation proves only its simulated topology/driver behavior.
- ADB installation/package output proves package metadata, not Android execution correctness.
- A build proves packaging from the exact build inputs, not installation or runtime behavior.
- Physical acceptance requires named device, build hash/version, action/result, redacted logs and no unreported mocks.
- Production acceptance requires deployed SHA, route/request evidence, service logs and durable state evidence.
- Any unknown is recorded as unknown; no acceptance is inferred from reports, screenshots, directory names, or source comments.

## Recommendation

Start with **Phase 0 completion** and close the security/runtime truth blockers. Phase 1 should not start until the deployed revision, Supabase behavior, PC-A availability and identity mapping are established or formally recorded as access-blocked. Do not begin feature expansion or Phase 6 work before the early-phase exit gates are met.
