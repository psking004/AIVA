# AIVA System Stability Assessment

**Assessment date:** 2026-12-01  
**Repository:** `C:\Users\bhara\AIVA`  
**HEAD:** `2a48b32bc9e1ead86843eca56d621556e647f667`  
**Scope:** Read-only review of repository source, existing local configuration metadata, one local Ollama availability check, and read-only Android package metadata. No tests, builds, deployments, database writes, application restarts, task dispatches, audio capture, or secret-value inspection were performed.

## Executive finding

**Stability status: PARTIAL, with several critical ownership and runtime-verification gaps.** AIVA has substantial working-tree implementations for conversation, voice, model providers, memory, agents, tools, node fabric, and Android integration. These are not one integrated runtime: the NestJS backend, Electron client, Python swarm gateway, Python local memory, and Android JavaScript/native modules implement overlapping responsibilities. Repository presence, test files, and prior acceptance-report titles do not establish that the current checkout is built, deployed, or operating correctly.

The best-supported target is to consolidate around the existing NestJS service as the online conversation API and policy/model-routing authority, preserve endpoint-specific voice and compute adapters, and converge node/task protocols on the API actually used by production clients. Keep the Python swarm and durable-memory code as candidate implementation material until their ownership and runtime tests are established. A wholesale desktop replacement with PyGPT is not supported by this evidence.

## Evidence rules

- **Source-only:** code or configuration is present; its execution is not proven.
- **Automated-test evidence:** test definitions exist. No test command was run for this report, and no CI result was inspected.
- **Build evidence:** no build was performed or independently verified here.
- **Physical evidence:** the earlier conversation includes user-reported Android execution/receipt delivery with gateway signature failures. This report did not repeat that test. ADB confirmed only the installed Android package metadata.
- **Production evidence:** prior user-supplied Render/Supabase facts are identified as such. This session had no Render/Supabase account metadata or production logs, so current production status is not independently verified.
- **UNKNOWN:** evidence was unavailable or deliberately not collected.

## Repository truth and preservation

The checkout is at the HEAD above and is **not clean**. At review start, `git status --porcelain` showed 192 pre-existing entries: 34 tracked modifications and 158 untracked entries. The current working tree includes changes in desktop, Android, backend-adjacent packages, memory, swarm, tools, scripts, and extensive documentation/data. The reports in this directory did not exist before this review. Source, configuration, test, and existing untracked files were not changed by the review.

Root organization and representative ownership:

| Area | Observed contents | Assessment |
|---|---|---|
| `apps/desktop` | Electron main/preload/React UI, PowerShell `System.Speech` listener, Python Whisper and Kokoro daemons | Desktop endpoint and local model/voice adapters, but voice startup/lifecycle overlaps |
| `apps/mobile` | Expo/React Native UI/services plus Android Kotlin native modules | Mobile endpoint, native voice and node adapters; JS and Kotlin responsibilities overlap |
| `backend` | NestJS modules, Prisma schema/migrations, providers, router, memory, voice, nodes, tools and agents | Best-defined online service/API boundary; current node state is in-process |
| `packages/conversational` | Python `ConversationEngine`, intent classification and dialogue context | Separate conversation implementation; no single route from production API established |
| `packages/memory` | Python JSON-backed durable memory, retrieval, assembly, adaptive profile and synchronization | Separate memory system, not the same authority as Prisma conversation storage |
| `packages/swarm` | Python task gateway/orchestrator, node registry, signing/verifier, scheduler, agent and event systems | Rich local/distributed implementation; separate protocol and volatile state |
| `packages/tools`, `packages/vision`, `packages/shared` | Tool executors, vision engine, types, UI/API packages | Implementations exist; integration and runtime acceptance vary |
| `scripts`, `tests`, CI and `deployment` | Acceptance scripts, automated tests, Render/Docker/Kubernetes/Supabase/Upstash configuration | Presence is not execution evidence; several test names explicitly use simulation or acceptance harnesses |

Root `package.json` defines a pnpm/Turbo JavaScript/TypeScript monorepo. Python packages and tests have separate execution paths. Desktop `package.json`'s `test` command prints “Desktop tests passed” without running a suite; real focused wake tests are in `apps/desktop/test/wake-gate.test.js`. Backend tests are an explicit chain of `tsx` scripts. The repository also contains Python `unittest`/pytest suites. None were run here.

## Subsystem inventory and status

| Subsystem | Status classification | Evidence and limitation |
|---|---|---|
| Online conversational API | **IMPLEMENTED BUT NOT RUNTIME VERIFIED** | `backend/src/ai/ai.controller.ts:59-102` defines authenticated `POST /ai/chat`; `:104-158` defines SSE `POST /ai/stream`. Render config starts the NestJS backend, but no live route check was made. |
| Conversation/session ownership | **DUPLICATED / CONFLICTING** | NestJS `AIVAService` and Prisma `MemoryService` coexist with Python `ConversationEngine`, Electron-local routing/UI state, mobile client history state, and an additional NestJS `VoicePipelineService`. Streaming controller uses a separate code path from normal chat. |
| Model routing | **DUPLICATED / CONFLICTING** | NestJS `ModelRouterService` supports local-first/cloud-first and provider fallback; desktop main process also directly calls Ollama, OpenRouter, Gemini and then `/ai/chat`; Python swarm router independently routes Ollama/OpenRouter/Gemini. No current provider connectivity is proven. |
| Desktop voice | **PARTIALLY IMPLEMENTED; PHYSICAL ACCEPTANCE UNKNOWN** | PowerShell listener event payload and hardened gate exist. `main.js` initializes speech recognition and Whisper at application startup. The current working-tree default `wakeListeningEnabled = true` means startup calls the listener; this conflicts with the desired disabled-by-default behavior. The fixed source has not had physical microphone/TTS acceptance verified in this report. |
| Android voice | **PARTIALLY IMPLEMENTED; PHYSICAL ACCEPTANCE UNKNOWN** | JS voice service, Android `SpeechRecognizer` module, `AudioRecord` wake foreground service and TTS code exist. Manifest declares microphone, foreground-microphone and wake-lock permissions. Current package metadata is verified below; microphone use, service start, device switching, and backend conversation flow were not exercised. |
| Cross-device conversation continuity | **PARTIALLY IMPLEMENTED** | API accepts `conversationId`; Prisma stores `Conversation`/`Message`. Clients carry an ID, but streaming path does not use it to load persistent history and desktop often routes provider calls directly. Offline ordering/sync and cross-client replay semantics are not proven. |
| Memory | **DUPLICATED** | NestJS Prisma conversation/message storage, in-memory short/session/long-term providers, Python `MemoryManager` JSON stores and synchronizer all exist. No unified durable memory owner or verified cross-device synchronization is established. |
| Device registration | **CONFLICTING** | NestJS `/ai/fabric/register` + `ComputeNodeService` (in-memory Map); Python `TaskGateway` + `NodeRegistry`; Android node module targets the Python gateway. Static identity files name both PC-A and PC-B but are not runtime registry evidence. |
| Task dispatch and receipts | **DUPLICATED / NOT RUNTIME VERIFIED** | NestJS `/ai/fabric/work/poll` and `/complete` use an in-memory `FabricDispatchService`; Python gateway has polling, receipt ingestion, HMAC checks and `TaskVerifier`. They are separate authorities/protocols. User-reported Android native execution/receipt delivery existed, but three L0 receipts were rejected by gateway HMAC verification in earlier evidence. |
| Agent orchestration | **DUPLICATED / PARTIALLY IMPLEMENTED** | NestJS `AgentOrchestrator` and Python `UnifiedAgentRuntime`/swarm scheduler implement competing agents/workflows. Automated tests exist, but this report did not run them or prove production invocation. |
| Tools / computer use | **PARTIALLY IMPLEMENTED** | Backend `ToolRegistry`, `PolicyEngine`/approval paths, Python tool executors and Electron local action handlers coexist. Authorization boundaries must remain explicit; source does not prove all action paths are mediated by one policy authority. |
| Vision | **IMPLEMENTED BUT NOT RUNTIME VERIFIED** | Backend and Python vision-lens implementations and mobile overlay exist; no camera or physical acceptance was performed. |
| Database | **CONFIGURED-BUT-UNVERIFIED at runtime** | Prisma schema uses PostgreSQL `DATABASE_URL` and `DIRECT_URL`; two migration directories exist. Prisma connects in module initialization and throws on failure. Current Supabase connectivity, applied migration state, deployed schema, and production error are UNKNOWN in this review. |
| Redis/cache | **CONFIGURED-BUT-UNVERIFIED** | NestJS reads `REDIS_URL` and otherwise uses host/port with `ioredis`; it pings at startup but degrades if unavailable. `UPSTASH_REDIS_REST_URL` is not read by this implementation. Current service reachability is UNKNOWN. |
| Deployment | **CONFIGURED-BUT-UNVERIFIED** | `deployment/render/render.yaml` starts `@aiva/backend`, declares health route and environment key names. No Render service metadata, deployed SHA, current health response, or logs were accessible here. Python gateway has no Render service in this config. |
| Authentication/security | **PARTIALLY IMPLEMENTED with HIGH-RISK defects** | NestJS uses bearer JWT plus registered-device checks. Python gateway uses a shared cluster token, request timestamp/nonce and HMAC receipt verification. A local runner includes a default shared token in source, and a Python registration error log formats token values and all request headers. Ed25519 appears in target documentation but no implementation was found in relevant node code. |
| Observability and test evidence | **PARTIALLY IMPLEMENTED** | Winston/Nest health, Python logs, desktop transcript-bearing logs, and many tests/scripts exist. Health check performs a real Prisma query. No tests, CI, production log review or build were run for this report. Desktop logs can include transcripts; they were not inspected. |

## Runtime and device snapshot

| Endpoint | Current evidence | Status |
|---|---|---|
| Local repository host | Read-only host query: `COSMIC_004`; Intel 13th Gen i5-1335U, ~15.7 GiB RAM, Intel Iris Xe. An AIVA executable process was present. One `127.0.0.1:11434/api/tags` request was unreachable. | **VERIFIED for this host only**; it is not proved to be PC-B. No GPU inference, voice, or node registration tested. |
| PC-B identity | `.aiva_pc_b_identity.json` metadata names `PC-B` but gives hostname `psking004`; local repository host is `COSMIC_004`. Token/identity secrets were not read. | **SOURCE-ONLY / mismatch**; current mapping and registration unknown. |
| PC-A | No fresh PC-A network attempt was made in this assessment. Previous Phase 0 reports treated availability as unknown/unavailable. | **UNKNOWN**; CPU/GPU/Ollama/desktop/registration not verified. |
| Android | One connected ADB device; read-only package metadata reports `com.aiva.personal.ai`, versionCode 3 / versionName 1.0.2. | **VERIFIED package metadata only**. No launch, logs, task, voice, registration or heartbeat was examined. |
| Render/Supabase | Prior user-supplied facts report Render NestJS and a canceled deployment, and migration history with two successful migrations. No current account/session access was available in this review. | **CONFIGURED-BUT-UNVERIFIED / UNKNOWN current state**. |

The repository has both `.aiva_node_identity.json` and `.aiva_pc_b_identity.json`; their visible metadata identifies PC-A and PC-B with the same hostname (`psking004`). The local host `COSMIC_004` does not match that value. These files establish only local static metadata, not the registry's current state.

## Conversation, routing, persistence and API boundaries

NestJS is the strongest candidate online conversation authority. `POST /ai/chat` calls `AIVAService.chat` with user/device/platform and `conversationId`. The service builds augmented context, calls the NestJS model router, and stores messages in Prisma. The same controller's SSE `/ai/stream` directly invokes `ModelRouterService.streamChat` with only the current user message and writes turns through the in-memory memory orchestrator; it does not load prior Prisma conversation context or persist through `MemoryService.addMessage`. Thus normal and streaming conversation behavior diverges. The route does not expose an explicit cancellation contract in the reviewed handler.

`AIVAService` scheduling can route inference to a node (`backend/src/ai/aiva.service.ts:72-136`), while standalone desktop code independently sends provider requests. A `localhost:11434` configured on a cloud service is that service's own loopback; it is not PC-A/PC-B. `ModelRouterService` defaults to `local-first`, reads `AIVA_ROUTING_STRATEGY`, checks Ollama/OpenRouter/Gemini, and keeps circuit-breaker and daily cloud-use state in memory. Deployment currently passes the router strategy through Render configuration; no effective production value was independently queried.

Prisma `Conversation`/`Message` is durable server history. Redis accelerates latest-conversation lookup. NestJS's short-term and session memory providers are in-memory; long-term memory persists to a local JSON file. Python `packages/memory` persists separate JSON files under `backend/data/memory`, holds its short-term list in process memory, and offers a delta/tombstone synchronizer. A sync implementation is not evidence of deployed cross-device synchronization. Offline client persistence/order/merge behavior is UNKNOWN.

## Voice and listening safety

The desktop path uses Windows `System.Speech` for wake recognition (`apps/desktop/speech-listener.ps1`) and a separate faster-Whisper service (`apps/desktop/whisper-service.py`) that opens a continuous microphone stream. `apps/desktop/main.js:2705-2710` starts recognition and Whisper automatically on app readiness. The wake gate (`apps/desktop/wake-gate.js`) checks exact normalized phrases, final/rejected flags, finite numeric confidence at least 0.75, dormant state, paused state and acoustic settling. The current default at `main.js:227` still enables wake listening, so the gate reduces false positives but does **not** satisfy disabled-on-launch or no-microphone-at-startup. Separate recognition and continuous Whisper capture also make singular microphone ownership and lifecycle coordination a required physical check.

The backend contains another `VoicePipelineService` with in-memory sessions and a nominal wake/STT/model/TTS sequence. Its state machine is not shown connected to the actual desktop/Android audio capture in the inspected route. The config describes Porcupine/Whisper/Coqui, while active clients use Windows System.Speech, Whisper, Kokoro and Android native recognizers/TTS fallback. This is documentation/config divergence, not evidence of a working integrated pipeline.

Prior user-provided context reports physical Android native execution and receipt delivery while gateway verification failed for three L0 tasks with `CRYPTOGRAPHIC_SIGNATURE_FORGERY_DETECTED`. That demonstrates neither a successful verified terminal task nor current 1.0.2 behavior. The current Android install metadata was read only. The PC-B wake fix exists in the current dirty source tree, but physical false-wake, TTS feedback, restart, authorization, and disabled-default acceptance remain **unverified**. No private audio or transcript logs were viewed.

## Device fabric and security boundaries

NestJS `AIController` is guarded by `DeviceAuthGuard` and exposes node registration, heartbeat, list, poll, and complete endpoints. `ComputeNodeService` stores nodes in a process-local `Map`; `FabricDispatchService` also holds transient queued work. This is not durable and resets with a process restart. Python `TaskGateway` is a different HTTP service with an in-memory `NodeRegistry` and `TaskOrchestrator`; its explicit launcher is `scripts/run_distributed_cluster.py` (ports 5051 and 5052). `deployment/render/render.yaml` does not declare this gateway. Android's Kotlin node bridge constructs a Python gateway `/nodes/register` request, and Android remote execution discovers/contacts LAN gateway services. It therefore does not share the NestJS registry/dispatch contract.

NestJS device requests use a bearer JWT, `x-device-id`, and registered/revoked device checks. Python node calls use a shared cluster token and timestamp/nonce, plus capability allowlists, replay/duplicate caches, node assignment checks and Android receipt HMAC verification. HMAC and queue state are not proof of safe secret provisioning or durable replay defense. `scripts/run_distributed_cluster.py` contains a source-level fallback shared token; `packages/swarm/nodes/gateway.py:141-145` includes the supplied token, configured expected token, and complete headers in a registration failure log. These are **critical security risks** even though the actual local token values were never read or emitted.

The checked-in target API documents TLS + Ed25519, key enrollment/rotation/revocation and task/receipt binding, but no Ed25519 signing/verification code was found in the active Kotlin/Python task receipt implementation. Ed25519 is therefore **DOCUMENTATION ONLY / NOT IMPLEMENTED** in the reviewed paths. Do not treat the target contract as current security behavior.

## Stability scorecard

Ratings are qualitative architecture risk, not a probability or numerical confidence score.

| Dimension | Rating | Evidence / what remains unknown |
|---|---|---|
| Desktop startup reliability | **High risk** | Electron process observed locally; startup launches audio daemons. No clean startup/restart test; local host identity mismatch. |
| Conversational functionality | **High risk** | NestJS, Python and desktop-local routes compete; only source and prior user evidence, no current end-to-end test. |
| Voice reliability | **Critical risk** | Several capture engines/services, auto-start, and fix lacking physical acceptance. Backend voice service also separate. |
| Model routing | **High risk** | Three independent routers and direct-client provider calls; local Ollama unavailable on observed host; cloud reachability unknown. |
| Memory persistence | **High risk** | Prisma, in-memory layers and local JSON stores are competing; stream path omits durable history path. |
| Android integration | **High risk** | Package 1.0.2 installed; native voice/node code exists. Current launch, registration, receipt acceptance and continuity not verified. Earlier receipts failed HMAC. |
| PC-A integration | **Unknown** | Not reached or interrogated during this assessment. |
| PC-B integration | **High risk / uncertain identity** | Static PC-B identity hostname differs from observed host. Ollama endpoint unavailable. Current registry/heartbeat unknown. |
| Device fabric | **Critical risk** | NestJS and Python duplicate state/protocol; in-memory registries/queues; Android targets Python. |
| Agent execution | **High risk** | NestJS and Python runtimes coexist; test/source presence only. |
| Security | **Critical risk** | Good boundaries exist in source, but shared fallback token and secret-bearing log formatting; Ed25519 target is not code. |
| Database reliability | **Unknown / high risk** | Prisma fails startup on connection error; readiness and health perform DB work; current production connectivity unknown. |
| Deployment reliability | **Unknown / high risk** | Render config exists; live deployed revision/config unavailable; prior deployment cancellation is user-supplied context. |
| Testing and observability | **High risk** | Large mixed test corpus and scripts; no test/build run or CI result inspected; desktop test script is a placeholder. |

## High-priority risks and unknowns

1. **Inconsistent security secrets:** source-level default cluster token and error-log interpolation expose secret material if those paths run. Rotate affected shared credentials using an audited plan before any deployment; do not log token/header contents.
2. **Registry/task authority split:** Android/Python and Render/NestJS are not demonstrated to share state, assignment validation, or terminal status.
3. **Volatile orchestration:** NestJS and Python node lists, queues, replay caches and task completion state are in-memory.
4. **Voice starts active:** current desktop source initializes wake and continuous Whisper on launch; no persisted disabled preference is present in the inspected startup path.
5. **Identity drift:** static node metadata and local host name disagree; PC-A and PC-B files share one hostname.
6. **Conversation persistence divergence:** streaming route does not use the same stored-history path as `/ai/chat`.
7. **Runtime truth unavailable:** current Render revision, service variables, routes, migration application, Supabase reachability, online PC-A, and node heartbeats remain unknown.
8. **Uncommitted worktree contamination:** broad pre-existing dirty changes mean an unisolated build would incorporate unrelated edits.

## Phase 0 checklist

- [x] Inspect repository structure, manifests, backend, clients, packages, tests, deployment and migrations.
- [x] Record current Git baseline and preserve pre-existing changes.
- [x] Read-only local hardware snapshot and one Ollama reachability check.
- [x] Read-only Android package metadata snapshot.
- [x] Identify major component owners and competing implementations.
- [ ] Verify Render service revision, runtime env presence and actual deployed route behavior.
- [ ] Verify Supabase reachability, Prisma migration state and production DB error using authorized dashboard/log access.
- [ ] Verify PC-A availability and hardware/agent/Ollama state without repeated retries.
- [ ] Reconcile PC-B hostname/node identity and observe actual heartbeat/registration.
- [ ] Verify current Android launch/voice/node registration without dispatching tasks.
- [ ] Run a governed integration suite and physical acceptance only after isolation and security findings are addressed.
- [ ] Choose and implement a single node/task/auth authority; Ed25519 target remains unimplemented.

**Phase 0 is not complete.** The remaining blockers are specifically production Render/Supabase read access, PC-A availability, verified PC-B identity/service status, and a non-invasive way to observe Android registration/heartbeat and successful authenticated receipts. Do not begin Phase 1 implementation until those facts and the critical security risks are resolved.
