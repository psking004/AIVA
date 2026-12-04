# AIVA Architecture Consolidation Proposal

**Status:** Assessment proposal only; not implemented.  
**Basis:** `AIVA_SYSTEM_STABILITY_ASSESSMENT.md` and the existing source tree at HEAD `2a48b32bc9e1ead86843eca56d621556e647f667` plus pre-existing uncommitted changes.

## Target in one sentence

Retain the current client platforms and NestJS backend, but establish one logical conversation/API authority, one backend model policy/router, one durable conversation-memory authority, one node registry/task protocol, and one authorization/audit boundary; keep platform-specific audio capture and execution adapters at the edge.

This is a target state, not a statement that these parts currently work together.

## Authoritative ownership decisions

| Capability | One intended owner | Existing implementation to retain | Consolidation boundary |
|---|---|---|---|
| Conversation/session lifecycle | NestJS conversation API (`AIController` → `AIVAService`) | Existing `POST /ai/chat`, Prisma conversation/messages, model router | Make streaming, text, voice transcript submissions, cancellation and history use the same service path. Desktop/mobile submit turns; they do not create separate authorities. |
| Model selection/routing | NestJS `ModelRouterService` plus provider adapters | Ollama/OpenRouter/Gemini provider interfaces and quota/circuit controls | Remove provider-selection policy from desktop and Python conversation entry points. Offline mode must call a compatible local runtime contract under the same declared policy, never silently call cloud from a local-only selection. |
| Durable conversation and memory | PostgreSQL/Supabase through Prisma | Prisma `Conversation`/`Message`, device/user relation, explicit memory service | Make persistent transcript, turn ordering, context retrieval, user memories and audit records use one owner. Redis is a cache only. Python JSON memory can remain a bounded offline cache/export until migration is complete, then be deprecated. |
| Device registry | Authenticated NestJS device/fabric API | Device registration/auth service and compute-node contracts | Persist node records and capabilities; bind stable `deviceId`, `nodeId`, owner and key ID. Python `NodeRegistry` becomes a worker-side adapter, not a second authoritative registry. |
| Task orchestration/protocol | One versioned backend task service and queue | Existing task ID, capability, receipt/verifier concepts; select one contract from `AIVA_API_CONTRACTS.md` | All clients/agents poll and return receipts through that API. Eliminate direct Android-to-Python gateway as a competing authority after client migration and parity tests. Use durable queue/terminal history. |
| Voice/audio management | Per-endpoint native adapter + shared API contract | Windows System.Speech/Whisper/Kokoro and Android native recognition/TTS components | One capture owner per device; do not share microphones between wake and STT services unintentionally. Session/turn IDs and stream lifecycle belong to the conversation API, audio device selection remains OS/native. |
| Agent execution | One backend agent orchestration boundary | Retain the safer/most-used of NestJS `AgentOrchestrator` and Python `UnifiedAgentRuntime` only after invocation/coverage comparison | Other runtime becomes a worker adapter during migration, then is removed from user-facing conversation routing. No parallel agent modes without explicit need and an owner. |
| Tool execution | Backend tool/capability registry and per-node adapters | Existing capability maps, ToolRegistry, task execution adapters | Resolve tools to approved capabilities; node workers execute only assigned capability/task. No raw desktop shell or arbitrary path operation bypass. |
| Authorization/approvals/audit | NestJS policy/approval/audit boundary for user intent and task issuance; device verifies signed assignment | Existing JWT/device guard, policy/approval services, Python `TaskVerifier` semantics | Carry actor, device, capability, risk tier, approval, task, result digest and audit correlation end-to-end. Receipt verification cannot replace task authorization. |
| Secrets and device keys | OS-protected per-install private key + backend public-key registry | Android Keystore/native identity candidate; current JWT for user session | Implement the already selected TLS + Ed25519 node profile before moving away from HMAC. No shared source default; key rotation/revocation and protocol version must be exercised. |

## Consolidate in safe order

### 1. Establish operational truth and remove immediate security hazards

- Obtain read-only Render/Supabase metadata, current revision, actual routes, DB/migration errors, and effective environment-key presence without revealing values.
- Investigate the shared Python token fallback and token-bearing registration log; rotate affected secrets only under a separately authorized change plan.
- Verify backup/restore and deployment rollback before database changes.
- Establish a baseline of passing focused tests and physical versions; current tests/build were not run in this assessment.

### 2. Unify the conversation API behavior

- Make `/ai/chat`, `/ai/stream`, streaming STT transcript submission, voice response streaming and cancellation share `AIVAService` context and persistence.
- Define stable `conversationId`, `turnId`, `audioSessionId`, device identity and event IDs.
- Ensure stream reconnect, duplicate submissions and user cancellation have idempotent behavior.
- Keep frontend UI and microphone/device handling local to clients; keep provider and policy decisions in the service.

### 3. Select one durable store and synchronization rule

- Prisma/PostgreSQL is the proposed canonical conversation/memory store because it is already integrated with authenticated users and conversations.
- Keep Redis as cache/ephemeral coordination only; never make it the sole history store.
- Treat local mobile/Desktop persistence as an offline outbox with client-generated stable IDs, monotonically ordered per-device sequence, idempotent replay, explicit server acknowledgement and conflict policy.
- Migrate/export Python JSON memory with provenance and privacy classification; prohibit silent dual writes after a measured cutover.

### 4. Unify node and task control plane

- Use the existing NestJS deployment as the candidate public control plane; extend durable device/task storage before declaring it authoritative.
- Android and both PCs use the same register/heartbeat/task-poll/receipt contract. LAN discovery may optimize transport but cannot change identity, assignment, auth or terminal state.
- Python becomes an authenticated worker runtime or is retired; it does not maintain a second public registry.
- Persist task states (`created → assigned → claimed → executing → receipt_pending → verified → terminal`) with deadlines, retry rules and idempotency keys.

### 5. Consolidate model routing and agent execution

- Backend policy enforces local-only/cloud preferences, privacy and budgets; clients cannot override with direct provider calls.
- Use one adapter contract for Ollama, OpenRouter and Gemini, and establish explicit local-host identity (`localhost` always means the process host).
- Choose one primary agent runtime through call-graph and behavior tests. Preserve capability isolation and approvals at every adapter.

### 6. Stabilize voice after API ownership is clear

- One native audio owner per endpoint; wake listener disabled until user enables; transition and cancellation state is owned once.
- Separate wake detection from utterance capture; TTS output cannot retrigger wake.
- Associate partial/final transcript events, response chunks and cancellation with a stable turn/session; reconnect without losing the transcript or conversation ID.
- Test physical microphones/speakers, Bluetooth devices, AirPods and OS routing independently on PC-A, PC-B and Android. Do not infer these tests from source support.

## Retain, reuse, consolidate, replace, deprecate

| Action | Components |
|---|---|
| **Retain** | Electron/React Windows endpoint; Expo/React Native Android endpoint; NestJS API modules; Prisma schema as the current durable data foundation; approved provider adapters; native platform audio adapters; explicit policy/approval concepts. |
| **Reuse behind one owner** | Python verifier/security checks after fixing secret handling; Python swarm scheduler as a backend worker implementation if selected; memory retrieval/ingestion algorithms after persistence migration; PyGPT provider/runtime contract patterns (no copied code). |
| **Consolidate** | AIVAService and streaming conversation paths; three provider routers; Prisma + JSON/in-memory memory implementations; NestJS and Python node registries/task queues; duplicated agent orchestration; Android JS/native lifecycle event ownership. |
| **Replace after parity** | Shared HMAC node credential with authenticated per-device Ed25519 keys and signed tasks/receipts; volatile task state with durable queue/state machine; desktop startup auto-listening with persisted opt-in default off. |
| **Deprecate after client migration** | Direct desktop model-provider calls; direct Android-to-Python gateway public integration; user-facing Python ConversationEngine if unused by API; duplicate memory stores/routers/agent runtimes; placeholder test/build claims. |

## Migration guardrails

1. Do not remove a path until invocation logs and client compatibility confirm it is unused or migrated.
2. Do not move secrets or alter live configuration before authorized change planning and rollback evidence.
3. Keep a single protocol version during migration with explicit adapters; reject unknown/unsigned task and receipt messages.
4. Keep source tests, simulated integration tests, physical acceptance and production observations as distinct evidence classes.
5. No phase is accepted by document claims alone; attach reproducible command output and sanitized runtime evidence.

## Unresolved decisions

- Whether the production Render instance is currently serving the reviewed source revision.
- Whether PC-A is available and whether PC-B's actual host is `COSMIC_004` or another machine.
- Which NestJS conversation and stream routes are currently used by every client.
- Current Supabase migration/reachability and whether direct URLs are correctly provisioned.
- Which of the NestJS/Python agent systems has real user traffic and existing artifacts.
- Offline merge semantics for multi-device concurrent conversation turns and memory tombstones.
- Node Ed25519 enrollment/rotation rollout and legacy-HMAC retirement window.
- AirPods and Bluetooth compatibility outcomes across Windows, Android and other supported operating systems.

## Recommendation

Consolidate incrementally around NestJS online conversation/policy ownership and the existing endpoint clients, while making production/runtime truth and security cleanup the first gates. Do not undertake a broad rewrite or desktop replacement. The proposed owners above require validation against actual production clients before any source migration.
