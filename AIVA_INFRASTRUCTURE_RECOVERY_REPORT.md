# AIVA Infrastructure Recovery Report

**Investigation date:** 2026-12-01  
**Scope:** Read-only diagnosis across `C:\Users\bhara\AIVA`, `C:\Users\bhara\AIVA-wake-verify`, the currently accessible Windows host, the attached Android device, and public backend health access.  
**Disposition:** No source, identity, database, environment, deployment, or Git state was changed. No build, install, restart, task dispatch, or conversation was performed.

## Executive finding

The best-supported mapping is that the accessible Windows host `Cosmic_004` is PC-B, but the identity files contradict that mapping: they assign both PC-A and PC-B to `psking004`. PC-A is unavailable at its historically documented WinRM address. PC-B has residual AIVA voice services active (Kokoro and Whisper), while the Electron AIVA app itself is not running and the Python task gateway port is closed.

The Android app is installed but not running. Its repository startup code requests microphone permission and starts wake listening when granted; therefore the source does not implement wake-disabled-by-default behavior. The same startup code attempts node registration, heartbeat, and task polling through a Python gateway, but the gateway URL cache points to old addresses and no gateway is available on the inspected PC-B host.

The Render health route has returned both HTTP 200 and HTTP 403 in read-only requests. The successful response exposed Cloudflare and Render-origin headers, while the 403 response did not expose enough metadata to attribute it. The Render dashboard requires sign-in and no authenticated account session was available. Deployed commit, database, Redis, provider, and authenticated conversation status remain unknown.

## Worktree state and preservation

Both worktrees are at base commit `2a48b32bc9e1ead86843eca56d621556e647f667`.

| Worktree | Observed status | Handling |
|---|---:|---|
| `C:\Users\bhara\AIVA` | 741 pre-existing changed/untracked entries before this report set | Preserved. This report set adds only four new files. |
| `C:\Users\bhara\AIVA-wake-verify` | 12 changed/untracked entries | Preserved and left untouched. |

No files were merged, copied, staged, reset, stashed, deleted, or moved. The four requested reports are created only in the original repository root.

## Device status

| Endpoint | Classification | Evidence and limitation |
|---|---|---|
| PC-A | **UNAVAILABLE** | Historical docs identify PC-A as the compute workstation at `10.16.177.194`; one TCP probe to port 5985 timed out. The physical machine hostname and hardware could not be inspected. |
| PC-B | **PROBABLE IDENTITY; PARTIAL RUNTIME** | Current host is `Cosmic_004`, HP Pavilion x360 14-ek1xxx, i5-1335U, 16 GiB RAM, Intel Iris Xe. Multiple project records label `Cosmic_004` as PC-B. Two AIVA-related Python processes run Kokoro and Whisper; local port 5050 returned HTTP 200. AIVA Electron was not running, Ollama was unavailable, and port 5051 was closed. The identity files prevent a definitive device binding. |
| Android | **INSTALLED; INACTIVE** | Connected device model I2405, Android 16; package `com.aiva.personal.ai`, version 1.0.2/versionCode 3. RECORD_AUDIO is granted for user 0. No AIVA process or foreground service was present. No app launch was performed. |

## Render / HTTP 403 diagnosis

The public `/health` endpoint returned HTTP 403 in the most recent read-only request. A preceding request in this investigation returned HTTP 200 and had `Server: cloudflare` plus `X-Render-Origin-Server: Render`. The 403 response did not provide usable response headers or body metadata. These observations establish inconsistent public reachability, not the origin of the denial.

The repository manifest [render.yaml](C:/Users/bhara/AIVA/deployment/render/render.yaml) declares a Render service named `aiva-private-backend`, starts the NestJS backend, and uses `/health` as its health check. This is deployment intent, not proof of the currently deployed service or revision. The Render dashboard showed the sign-in page; account-level service details were unavailable.

The source [health.controller.ts](C:/Users/bhara/AIVA/backend/src/modules/health/health.controller.ts) declares `/health`, `/health/ready`, and `/health/providers` without a controller-level `DeviceAuthGuard`. The `/ai/*` controller does use `DeviceAuthGuard`. Therefore the observed `/health` 403 is not explained by the documented `/ai` controller guard. The health controller is not configured with an explicit auth guard in source, and the global guard found in [app.module.ts](C:/Users/bhara/AIVA/backend/src/app.module.ts) is the throttler. A deployed-code mismatch, upstream access policy, proxy behavior, or another runtime layer remains possible; none can be singled out with current evidence.

The single successful 200 response did not expose a parseable health object through the available client. Consequently it does not prove PostgreSQL, Redis, readiness, or provider health.

## Database, Redis, and model providers

- **Supabase/PostgreSQL:** **UNKNOWN**. No authorized Supabase dashboard or database diagnostic access was available. The local schema points to `DATABASE_URL` and `DIRECT_URL`; their deployed values and reachability were not inspected. The repository contains migrations `20261002000000_init` and `20261002000001_project_tracker`; this does not prove they are applied to the live database. Prior user-supplied evidence reported those migrations as successful, but it is not a current live check.
- **Prisma model drift:** **UNKNOWN**. `backend/prisma/schema.prisma` contains the current models and two local migration directories; no live `_prisma_migrations` query was performed.
- **Redis:** **UNKNOWN** at runtime. Backend source uses `ioredis` with `REDIS_URL`, or `REDIS_HOST`/`REDIS_PORT` fallback, and pings on module init. No live configuration or Redis probe was available. No active backend use of `UPSTASH_REDIS_REST_URL` was established by the inspected backend source.
- **Model routing:** **UNKNOWN** in the deployed process. Source defaults in [model-router.service.ts](C:/Users/bhara/AIVA/backend/src/ai/router/model-router.service.ts) are `local-first` and OpenRouter preference. The Render manifest declares environment-key references but does not expose effective runtime values. Prior production settings supplied by the user indicated `local-first`, OpenRouter, and `OLLAMA_BASE_URL` at localhost; those settings were not independently verified and conflict with earlier manifest descriptions of cloud-first behavior.
- **Provider availability:** **UNKNOWN** on Render. The health source would probe Ollama, OpenRouter, and Gemini if the health controller were reachable. On the inspected PC-B host, Ollama was not reachable at localhost:11434 and no model tags could be listed.

## Conversation and fabric architecture

The desktop source defaults to `https://aiva-yitg.onrender.com` and posts to `/ai/chat` after attempting local Ollama first. Android’s [aiva-client.ts](C:/Users/bhara/AIVA/apps/mobile/src/services/api/aiva-client.ts) defaults to the same cloud host and posts to `/ai/chat`. Environment overrides may change either runtime URL, so identical effective routing is **not proven**. No authenticated message was sent.

NestJS source owns a complete candidate cloud API: `/ai/chat`, `/ai/stream`, and `/ai/fabric/*` routes in [ai.controller.ts](C:/Users/bhara/AIVA/backend/src/ai/ai.controller.ts). `AIVAService` calls `MemoryService`, `MemoryOrchestrator`, and `ModelRouterService`, and writes messages through the conversation memory service. Python also contains conversation, memory, swarm, and gateway implementations; the local Kokoro daemon is not evidence that those components are the deployed conversation authority.

The Android client starts node registration, heartbeat, and polling through its Python gateway integration. [fabric-discovery.ts](C:/Users/bhara/AIVA/apps/mobile/src/services/remote/fabric-discovery.ts) caches `10.168.140.59:5051` initially and falls back to `10.16.177.59:5051`. The current host address is `10.198.70.59`; port 5051 was closed locally. Android’s gateway protocol (`/nodes/register`, `/nodes/heartbeat`, `/nodes/tasks/poll`, `/nodes/tasks/receipt`) is distinct from the NestJS `/ai/fabric/*` protocol. Actual production task/receipt authority remains unknown.

## Security issue discovered

The Android API client source contains hard-coded access and refresh token fallback constants in `apps/mobile/src/services/api/aiva-client.ts`. Their values are intentionally omitted here. Treat these bundled credentials as exposed: they must not be used for the safe conversation probe. The recovery plan calls for revocation/rotation through account controls and removal of the fallback in a separately authorized implementation change. No token was used or disclosed in this report.

## Account access required

Manual read-only access is required to determine current Render service metadata, deployed commit, environment-key presence/effective non-secret routing values, health/readiness logs, Prisma connection diagnostics, and Redis/provider status. Authorized Supabase dashboard access is required to check project status, database reachability, migration rows, and schema compatibility. Do not share secrets in chat; inspect values within the provider dashboard and report only presence, endpoint class/region/project identity as appropriate, and status.

## Phase 0 decision

Phase 0 is **not complete**. Device identity is not fully reconciled, PC-A is unavailable, Android has no runtime registration/heartbeat evidence, the Render 403 is unattributed, and database/Redis/provider status is unknown. Continue only with read-only account and device access before Phase 1.
