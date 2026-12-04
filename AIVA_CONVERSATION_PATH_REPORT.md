# AIVA Conversation Path Report

**Inspection date:** 2026-12-01  
**Scope:** Local source tracing plus Render runtime health/log evidence. No authenticated conversation was sent because `/ai/chat` persists messages.

## Client-to-backend path

**Desktop:** `apps/desktop/main.js:189` defaults `BACKEND_URL` to `https://aiva-yitg.onrender.com` (override: `AIVA_BACKEND_URL`). The ordinary response path attempts local Ollama and then calls `apiRequest('/ai/chat')` around lines 2273-2413. `apiRequest()` conditionally adds the bearer token (`main.js:877-888`). The desktop can therefore attempt a cloud conversation without PC-B's local model only when a valid authenticated account/device context is loaded; this successful path was not exercised.

**Android:** `apps/mobile/src/services/api/aiva-client.ts:20-22` defaults the API URL to the same Render host, and `sendChatMessage()` posts `/ai/chat` at lines 264-281. The request interceptor attaches authorization when available. Token loading is asynchronous (`aiva-client.ts:37-40,54-61,106-129`), so first-request ordering deserves verification. Android's node/task gateway URL is separate from its chat URL.

Both clients target the same configured cloud host by default. Desktop environment override and the Android build-time environment can change effective URLs; the installed values were not independently inspected. Render records health and 401 node-list requests, but no `/ai/chat` or `/ai/stream` in the visible last-hour logs. No successful authenticated conversation is proven.

## Authentication and authorization

`backend/src/ai/ai.controller.ts:60` applies `DeviceAuthGuard` to the `AIController`, including `POST /ai/chat` and `POST /ai/stream` (lines 77 and 108). `backend/src/modules/auth/guards/device-auth.guard.ts:30-55` requires a Bearer JWT, validates it, requires `x-device-id`, and checks that the device is registered and not revoked. Missing/malformed bearer is 401; missing/unregistered/revoked device identity is rejected. Registration is not implied by a valid account token.

The Render 401 was specifically for `GET /ai/fabric/nodes` with a missing/invalid Authorization header. It does not establish that `/ai/chat` fails. Conversely, healthy readiness does not prove chat authorization works.

## Conversation, memory and persistence path

`AIController.chat()` extracts authenticated user ID, authorized device ID, client platform, request ID, requested strategy/provider/model, and calls `AIVAService.chat()` (`backend/src/ai/ai.controller.ts:77-105`). In `backend/src/ai/aiva.service.ts`, the service builds memory context (`getConversationContext` around line 316 and `MemoryOrchestrator.buildPrompt` around line 512), routes the request through `ModelRouterService` (around line 589), then persists user and assistant messages through `MemoryService` (around lines 455-480 and 693-719, depending on execution branch). This places conversation history and long-term memory in backend services and database, not on the endpoint device. The precise transaction and error behavior should be reviewed before describing persistence as atomic; source shows writes but this report does not prove the deployed database schema is current.

## Model selection and provider fallback

`backend/src/ai/router/model-router.service.ts` owns provider selection. Strategy and cloud preference are read from configuration (around lines 85-98); provider order defaults to OpenRouter then Gemini (around lines 188-196). The router supports local-first, cloud-first and explicit provider strategies. For Android client calls, source has a special cloud route: Gemini followed by OpenRouter fallback (lines 212-244), avoiding a PC/Ollama dependency for that branch. Standard local-first uses Ollama followed by configured cloud providers (around lines 270 onward).

Render's observed runtime health at report time showed `local-first`, preferred OpenRouter; Ollama was unavailable, while OpenRouter and Gemini health checks were available. These health checks support provider readiness but are not a successful model response. The deployed AIVA commit is `0464d08fd2642e24b377aa016184a5a218d67f14`, older than local HEAD `2a48b32bc9e1ead86843eca56d621556e647f667`; local router details may differ from production. Provider fallback in the local source cannot be assumed to describe the deployed binary without matching revisions.

## Independent operation and failure behavior

| Endpoint | Cloud conversation independence | Offline/local fallback evidence | Current blocker |
|---|---|---|---|
| PC-A | Architecturally, any authenticated client can call Render without PC-B; actual PC-A runtime and credentials were unavailable. | No current PC-A Ollama/model evidence. | PC-A is unavailable and no independent device test was performed. |
| PC-B | Desktop source tries its local Ollama then cloud. Render is not designed to require PC-B for ordinary chat. | Latest host observation had Ollama port 11434 closed; cloud requires network and valid bearer/device auth. | Identity conflict and unresolved runtime auth; no chat test. |
| Android | Cloud chat targets Render directly, independent of PC-B gateway. | No on-device LLM fallback identified; failures return offline/error results rather than demonstrating an offline model. | Cloud success untested; node/task path separately targets stale/unavailable local gateway. |

If network or cloud providers are unavailable, Android has no verified local model fallback. Desktop source attempts local Ollama, but that was unavailable on the observed PC-B and PC-A status is unknown. No durable offline conversation queue/synchronization behavior was established by this investigation.

## Runtime evidence and limits

Render's live `/health` returned healthy with PostgreSQL and Redis up; `/health/ready` returned ready. Runtime provider checks showed OpenRouter and Gemini available and Ollama unavailable at the observed time. The Render report records no authenticated chat request and no recent chat route logs. Prisma `_prisma_migrations` history and live schema compatibility remain unverified.

## Safe verification plan

1. Confirm the deployed commit and current readiness from the existing Render dashboard.
2. Use a designated disposable user/device with known registered identity; do not reuse personal conversation data.
3. Confirm the server will persist a synthetic message and agree on an allowed cleanup/retention plan before sending it.
4. Send exactly one authenticated synthetic chat from each endpoint only when explicitly authorized; capture request ID, response status/model and resulting conversation ID, redact credentials and message content.
5. Separately test offline behavior with network disabled only on a disposable device/session, verifying whether the UI preserves or drops the unsent turn.

No test conversation was sent. This report does not claim authenticated conversation works.
