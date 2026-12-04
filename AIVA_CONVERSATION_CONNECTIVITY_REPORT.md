# AIVA Conversation Connectivity Report

**Investigation date:** 2026-12-01. No authenticated conversation was sent and no persistent conversation data was created.

## Client-to-backend path

| Client | Source path | Default conversation path | Runtime result |
|---|---|---|---|
| Windows desktop | `apps/desktop/main.js:189, 2312, 2399` | `AIVA_BACKEND_URL` or `https://aiva-yitg.onrender.com`; desktop tries local Ollama first, then `POST /ai/chat` | Desktop AIVA UI process was not running. Ollama was unreachable at `127.0.0.1:11434`. Render health was inconsistent (HTTP 200 once, HTTP 403 in other requests). Authenticated chat was not tested. |
| Android | `apps/mobile/src/services/api/aiva-client.ts:21-22, 264-271` | `EXPO_PUBLIC_AIVA_API_URL` or the same Render host; authenticated `POST /ai/chat` | App installed but process inactive. No authenticated conversation was sent. Effective app URL is unknown. |
| PC-B local services | `apps/desktop/kokoro-service.py` and `apps/desktop/whisper-service.py` processes observed | Local TTS/voice services on port 5050; not the documented shared chat route | Port 5050 accepted a local `/health` request with HTTP 200. Python task gateway port 5051 was closed. No local Ollama service was available. |

The two clients’ **source defaults point at the same cloud host**, but environment overrides and the installed Android bundle’s effective configuration were not read; same effective backend is therefore unverified. Android’s device-fabric integration is a separate path to a Python gateway on port 5051 and is not the same API protocol as NestJS `/ai/fabric/*`.

## Render 403 and endpoint availability

Read-only GETs to `https://aiva-yitg.onrender.com/health` returned one HTTP 200 response and HTTP 403 responses on other attempts. The successful response included `Server: cloudflare` and `X-Render-Origin-Server: Render`; the 403 did not expose useful origin headers/body. The dashboard is at a sign-in screen and no authenticated Render account session was available.

Source identifies `deployment/render/render.yaml` as a Render service declaration named `aiva-private-backend`, with the NestJS backend start command and `/health` check. It does not prove what revision is currently deployed. The health controller source has no explicit `DeviceAuthGuard`; the `/ai` controller is guarded. Thus the 403 from `/health` is not explained by the known `/ai` guard. Its source (Render access controls, upstream layer, deployment mismatch, or another runtime policy) remains undetermined.

The source exposes `GET /health`, `/health/ready`, `/health/providers`, `POST /ai/chat`, and `POST /ai/stream`. Only `/health` was requested, without authentication. Route existence in source does not prove deployed route availability. No authenticated chat request was attempted because no approved disposable conversation/account was provided and it could persist data.

## Conversation and memory ownership

- NestJS [AIController](C:/Users/bhara/AIVA/backend/src/ai/ai.controller.ts) defines `/ai/chat` and `/ai/stream` and uses `DeviceAuthGuard` at the controller level.
- [AIVAService](C:/Users/bhara/AIVA/backend/src/ai/aiva.service.ts) calls `MemoryService`, `MemoryOrchestrator`, and `ModelRouterService`; its code writes conversation messages and retrieves context.
- Python `packages/conversational`, `packages/memory`, and the PC-B Kokoro service provide a second local conversation/memory implementation. Which memory store is authoritative in production is unknown. Local process existence does not prove the full Python conversational route is active.
- Backend model router source defaults to `local-first` and OpenRouter preference. Gemini and Ollama providers are also implemented. Deployed effective strategy and provider status were not observable. Earlier settings provided by the user indicated OpenRouter/local-first with Render-localhost Ollama; treat those as historical user-supplied configuration, not a current live value.

## Android node path and likely incompatibility

`apps/mobile/app/index.tsx:136-144` calls gateway discovery, registration, heartbeat, and task-worker start during Android app startup. `apps/mobile/src/services/remote/fabric-discovery.ts` initializes a cached gateway address at `10.168.140.59:5051` and has fallback candidates from older networks, including `10.16.177.59:5051`. The accessible PC-B candidate `Cosmic_004` currently uses `10.198.70.59`; local PC-B port 5051 was closed. This is a concrete source/runtime compatibility risk, not proof of which URL the installed app used.

## Authentication concern

The Android API client source includes hard-coded access-token and refresh-token fallback constants. Values are intentionally not included. Do not use these constants for a probe. Treat the bundled credentials as exposed, revoke/rotate them using account controls, and move clients to the existing secure authentication flow before any authenticated test. This requires a separate authorized source/security change; none was made here.

## Safe authenticated test plan (not executed)

1. Obtain read-only Render access first and confirm service, deployment revision, `/health`, `/health/ready`, database, Redis, and provider diagnostics. Do not inspect or copy secret values.
2. Confirm client endpoint and current node/device authentication configuration without disclosing tokens. Revoke any exposed fallback credentials before testing.
3. Create or identify a dedicated disposable test account and a clearly labeled test conversation ID. Confirm the backend’s persistence/deletion behavior before sending any message.
4. Send exactly one non-sensitive synthetic prompt through the normal desktop and Android authenticated `/ai/chat` paths only after explicit authorization for the persistent test. Record request ID, HTTP result, response conversation ID, and whether memory persistence occurred; do not log credentials or private conversation content.
5. If the route fails, stop and capture status, request ID, and redacted server logs. Do not retry loops or switch providers without approval.

## Current conclusion

Cloud conversation success is **unknown**. The same default host is configured in source for desktop and Android, but live authentication, the deployed commit, current provider configuration, and database persistence are unverified. The local PC-B voice processes are running, but Ollama and the Android-facing task gateway are not available on the inspected host.
