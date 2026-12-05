# AIVA Three-Device Network Recovery Report

Date: 2026-12-04. Environment: cloud sandbox (no access to PC-A, PC-B, Android or the Render deployment).

## A. Executive Summary
Static inspection of the existing repo plus targeted fixes. Three confirmed defects fixed in source:
1. Android client embedded hardcoded access/refresh JWTs in `aiva-client.ts`. Removed. Tokens now come only from native secure storage or developer env vars.
2. Android fabric discovery hardcoded stale LAN IPs and silently "fell back" to an unreachable one. Rewritten: candidates only from env config + last-known-good; returns `''` when nothing answers `/health`; Android then runs standalone via cloud backend. Startup guard added in `apps/mobile/app/index.tsx`.
3. Scheduler invented model names (`qwen3.5:latest`, `qwen3:4b`) for nodes that advertised none. Nodes without models are now ineligible for Ollama routing.

Overall status: **PARTIAL**.

## B. Device Status
| Device | Registration | Connectivity | Heartbeat | AI capability | Physical verification |
|---|---|---|---|---|---|
| PC-A `device_pc_a_df25104ec306` | Not tested here | Not tested here | Unit-tested logic only | Routing honours advertised models only | NOT performed |
| PC-B `device_pc_b_ecb0dc3e073b` | Not tested here | Not tested here | Unit-tested logic only | Uses local model only if it advertises one; otherwise cloud | NOT performed |
| Android (`device_android_iqoo_neo_10`, existing id kept) | Not tested here | Not tested here | Not tested here | Cloud `/ai/chat` -> Gemini; never localhost Ollama (verified in source) | NOT performed |

## C. Network Architecture (from source)
- Android -> `POST {EXPO_PUBLIC_AIVA_API_URL}/ai/chat` (Bearer JWT, `x-device-id`) -> NestJS `AIController` -> `ModelRouterService` / `ComputeSchedulerService`.
- Nodes <-> backend: `/ai/fabric/register`, `/heartbeat`, `/work/poll`, `/work/complete`, `/work/fail` (cloud-mediated, no LAN IP needed).
- Separate LAN path: Android -> PC-B gateway `:5051` and voice daemon `:5050`. Now configured by env, not hardcoded. This LAN gateway is a different protocol from the NestJS `/ai/fabric/*` API (not unified in this change).

## D. Conversation Experience
Not verified end-to-end. No authenticated chat sent. Cross-device continuity depends on backend memory/conversation store in `aiva.service.ts`; not exercised here.

## E. AI Routing
- Android: scheduler returns cloud Gemini unless HEAVY/CODING and PC-A is online, not loaded (<85% GPU) and advertises a model.
- PC-A: preferred for heavy work/private work when online with models and GPU <90%; load shedding to OpenRouter.
- PC-B: light inference only when online and advertises a model. Benchmark gating is NOT implemented (remaining item).
- Nothing is routed to a node without advertised models.

## F. Tests and Evidence
All unit tests in a sandbox, no physical devices, no real AI inference.
- `tsx src/ai/nodes/distributed-independence.spec.ts`: 15/15 pass
- `tsx src/ai/nodes/lan-discovery.spec.ts`: 6/6 pass
- `tsx src/ai/router/model-router.spec.ts`: 18/18 pass (live Gemini test skipped, no key; provider calls failed on sandbox network)
- NEW `tsx src/ai/nodes/scheduler-model-honesty.spec.ts`: 4/4 pass
- `tsc --noEmit` clean for changed backend files. Mobile code not type-checked/built here.

## G. Completed Work
- `apps/mobile/src/services/api/aiva-client.ts` (JWT constants removed)
- `apps/mobile/src/services/remote/fabric-discovery.ts` (no hardcoded IPs, honest unreachable)
- `apps/mobile/app/index.tsx` (skip node registration when gateway unreachable)
- `backend/src/ai/nodes/compute-scheduler.service.ts` (no invented models)
- `backend/src/ai/nodes/scheduler-model-honesty.spec.ts` + `backend/package.json` test script

## H. Remaining Problems
1. **Exposed JWTs in git history** (earlier commits, plus fixture files in `tests/` and `backend/data/tasks/checkpoints/`). Root cause: committed credentials. Needs: owner must revoke/rotate server-side (change JWT secret or invalidate sessions). History not rewritten. Requires user intervention.
2. **Android needs a login/registration flow to obtain tokens** now that fallback seeds are gone. If none exists in the app, Android will get 401 until tokens are provisioned (env var for dev or secure-store). Needs app owner decision + device test.
3. **Render `/health` returned inconsistent 200/403** (earlier report). Cause unknown. Needs Render dashboard access.
4. **Android LAN gateway (:5051) vs NestJS `/ai/fabric/*` protocol mismatch.** Needs design decision; physical device to verify.
5. **PC-B benchmark gating** for local Qwen not implemented. Needs benchmark data on PC-B.
6. **Physical tests** (PC-A/PC-B/Android connectivity, disconnect/recovery, cross-device conversation) not performed. Need physical access.
7. Repo tracks runtime artifacts (`.aiva_security/`, `.aiva_snapshots/`); not touched.

## I. Git
See final commit on `main` (hash and push status reported in chat).

## J. Final Assessment
**PARTIAL**

---
# PHASE 2 — Secure Integration, Authentication & End-to-End Conversation
Date: 2026-12-05. Environment: cloud sandbox. No physical devices, no Render dashboard, no live database, no Ollama.
Labels: VERIFIED (executed, evidence below) / IMPLEMENTED (code, not run live) / PARTIAL / NOT TESTED / BLOCKED.

## P2-A. Baseline audit
- `dd5e57a` (Phase 1) is on `origin/main` — VERIFIED via `git fetch` (origin/main = dd5e57a at start).
- Confirmed defects found in audit:
  1. `DeviceAuthGuard` trusted client header `x-device-id`; token's `deviceId` claim never compared (device impersonation).
  2. Access validation did not check `type`, issuer or audience; refresh did not check `type`, device binding optional (omitted header skipped device check and minted a device-less token).
  3. `/ai/fabric/register|heartbeat|telemetry` trusted `body.deviceId`/`body.nodeId` (any device could register/keep-alive/poison another node).
  4. Android stored tokens in plain `SharedPreferences`; no login UI existed; LAN probe sent the bearer token to arbitrary LAN IPs.
  5. `/health` was public and ran DB + 3 provider probes, returning raw error messages, model names and DB error codes; `/health/providers` public.
  6. Conversation: Android sent fabricated `session_<ts>` ids; context query returned the OLDEST 10 messages; no ownership check; no idempotency.
  7. PC-A/PC-B agents hardcoded advertised models; PC-A claimed CUDA without checking; PC-B had no benchmark gating.
  8. Tracked files contain JWTs (see P2-B).

## P2-B. Credential remediation (status: PARTIAL, needs owner action)
Inventory of tracked JWTs (metadata only, values not printed): 2 access + 2 refresh tokens, all device-bound, in `index.android.bundle` and two task checkpoint JSONs, plus git history (`277773b`, `dd5e57a^`).
- Access tokens expired 2026-11-07/08. **Refresh tokens expire 2026-12-07 and 2026-12-08 — still usable until then on the currently deployed backend.**
- Done: untracked those 3 files + ignored them (history NOT rewritten, tokens remain in old commits).
- Effect of new code once deployed: tokens without `iss`/`aud` are rejected (unless `AUTH_ALLOW_LEGACY_TOKENS=true`, default off), so all exposed tokens die on deploy. IMPLEMENTED; NOT verified on Render.
- Revocation: NOT VERIFIED. Owner steps: (1) deploy this commit; (2) revoke the Android/PC devices via `POST /auth/devices/:id/revoke` or rotate `JWT_REFRESH_SECRET` and `JWT_SECRET` in Render (all devices must log in again; node agents prompt for password); (3) log in again on each device; (4) rebuild the Android bundle (old bundle embedded tokens). Do not set `AUTH_ALLOW_LEGACY_TOKENS=true`.
- JWT signing config: HS256, separate access/refresh secrets, 1h/30d TTL, now `iss=aiva-backend`, `aud=aiva-clients`. Refresh-token rotation with reuse detection needs a token-id table: NOT implemented (remaining).

## P2-C. Authentication design (IMPLEMENTED, unit-VERIFIED)
- Tokens always carry `deviceId`; issuance without a device throws.
- `validateToken`: signature, expiry, issuer, audience, `type=access`, `deviceId` present.
- `DeviceAuthGuard`: token `deviceId` must equal `x-device-id`, then DB check (registered, owned by user, not revoked).
- `refreshToken`: `type=refresh`, issuer/audience, header device mandatory and equal to token's bound device, device not revoked.
- Fabric endpoints bind identity to `req.deviceId`: register/heartbeat require body.deviceId == authenticated device; telemetry resolves the node from the authenticated device; work poll/complete/fail already used `req.deviceId`.
- Android: Keystore-backed AES-256-GCM vault (`AndroidKeyStoreManager`) for tokens, legacy plaintext prefs purged, `clearTokens`, fail-closed `sendChatMessage` when signed out, session wiped on refresh 401/403, owner login screen + auth gate, no `EXPO_PUBLIC_*` tokens, LAN probe carries no credentials. Kotlin/Android changes: IMPLEMENTED, NOT compiled (no Android toolchain here); TypeScript: VERIFIED (`tsc --noEmit` 0 errors).

## P2-D. Network architecture and contracts
Single source of truth for presence = `ComputeNodeService` (in-memory registry on the backend, keyed by authenticated `deviceId`, status derived from heartbeat age; stale => OFFLINE; unknown device heartbeat returns `success:false` and agents re-register).
| Flow | Endpoint | Auth | Notes |
|---|---|---|---|
| Login + device registration | `POST /auth/login` {email,password,device} | none (rate-limit recommended) | returns device-bound tokens |
| Refresh | `POST /auth/refresh` + `x-device-id` | refresh token | fail-closed |
| Node registration | `POST /ai/fabric/register` | Bearer + x-device-id | body.deviceId must equal token device; advertises models, GPU, benchmark |
| Heartbeat | `POST /ai/fabric/heartbeat` | same | own device only |
| Telemetry | `POST /ai/fabric/telemetry` | same | own node only |
| Work | `/ai/fabric/work/poll|complete|fail` | same | claim bound to device |
| Chat | `POST /ai/chat` (+`x-request-id`) | same | idempotent per (user, request id) for 5 min |
- Gateway (:5051) and voice daemon (:5050) remain separate LAN services. They are reachable only through env-configured URLs (`EXPO_PUBLIC_AIVA_*_URL`, non-secret) and the Android client no longer authenticates to them with the user bearer token. A documented authenticated adapter between the gateway and `/ai/fabric/*` is NOT implemented — BLOCKED on a design decision and PC-B access. The supported cross-device path today is Android → backend → fabric work queue → PC agents.
- Offline-device behavior: Android always uses `/ai/chat` → backend scheduler → PC-A / PC-B (if eligible) else cloud (Gemini/OpenRouter). Backend down ⇒ Android returns an explicit offline message, no fake success.

## P2-E. Health / Render (IMPLEMENTED; Render NOT accessed)
`GET /health` liveness (no deps, `{status,timestamp}`); `GET /health/ready` DB check, HTTP 503 when down, boolean only; `GET /health/details` and `/health/providers` require `DeviceAuthGuard`. Root cause of the earlier 200/403: NOT DETERMINED. Hypotheses to check on Render: (a) free-plan cold start / health probe timing out because the old `/health` ran DB + three provider probes; (b) 403 from an edge/proxy or the CORS callback rejecting an `Origin` (a browser-origin request not in `CORS_ORIGIN` yields an error); (c) a different route being hit. Verification steps: `curl -i https://<host>/health` (expect 200 `{"status":"ok"}`), `curl -i https://<host>/health/ready`, `curl -i https://<host>/health/details` (expect 401), then Render → Logs for 403 sources. Keep `healthCheckPath: /health`.

## P2-F. Scheduler (IMPLEMENTED, unit-VERIFIED)
- Only nodes that are available AND advertise ≥1 model are eligible; model name always taken from the node (never invented).
- PC-B (CPU) receives local inference only with a node-measured benchmark: tokens/s ≥ `CPU_NODE_MIN_TOKENS_PER_SEC` (default 4), age ≤ `CPU_NODE_BENCHMARK_MAX_AGE_HOURS` (default 24), model advertised; benchmarked model is the one used. Benchmarks for unadvertised models are discarded at registration. Re-registration on reconnect re-validates everything.
- Agents (`scripts/aiva-pc-a-agent.js`, `aiva-pc-b-agent.js`, new `scripts/lib/node-capabilities.js`): models from Ollama `/api/tags`, tokens/s from a real generation, CUDA/VRAM from `nvidia-smi`; no CUDA claimed unless detected. IMPLEMENTED; NOT run on the PCs.
- The benchmark is self-reported by the node (trusted because the node is authenticated as the owner's device); the backend validates shape only.

## P2-G. Conversation continuity (IMPLEMENTED, unit-VERIFIED against an in-memory fake DB; live DB NOT TESTED)
- `MemoryService.resolveConversation`: honours a client id only if it is a UUID owned by the user; otherwise returns the user's latest conversation — all devices converge on one server-side history. `AIVAService.chat` resolves before use and returns the canonical id; Android adopts it. No migration required.
- Context window fixed to the newest 10 messages in chronological order, scoped to the user.
- Fast-path responses no longer fabricate `conv_default`.
- Duplicate protection: same `x-request-id` for the same user within 5 min returns the original promise (no second execution/messages); failures are removed so retry works. In-memory (single backend instance); a multi-instance deployment would need a DB/Redis key.
- Execution metadata (`model`, `provider`, `target`) is returned in the chat response; persisting the executing node per message in `Message.metadata` for the direct path was already present (model/provider). Per-message node id is not added (remaining).

## P2-H. Tests and evidence (sandbox, unit level, no network/AI)
```
auth.service.spec                 13/13   (new: device spoof, token type, iss/aud, legacy flag, refresh fail-closed, device-less issuance)
fabric-auth.spec                   7/7    (new: register/heartbeat/telemetry identity binding)
health.controller.spec             4/4    (new: liveness minimal, 503 readiness, auth on details)
conversation-continuity.spec       4/4    (new: shared conversation across android/pc-a/pc-b, ownership, newest window)
distributed-independence.spec     15/15   (PC-B registrations updated to include a benchmark: contract change)
scheduler-model-honesty.spec       9/9    (new: model honesty + PC-B benchmark gating)
lan-discovery.spec                 6/6
model-router.spec                 18/18   (live-provider cases skipped: no keys/network)
apps/mobile: tsc --noEmit          0 errors
scripts: node --check              OK
```
Note: existing auth tests were rewritten to the new contract (tokens now require device binding, issuer, audience); this is a deliberate security change, not a test weakening, and 6 new tests assert the rejections. `prisma generate` could not run in the sandbox (binaries.prisma.sh blocked), so backend `tsc` shows Prisma-client-missing errors only (pre-existing, environmental); no other type errors in touched files. Not run: Android production build, Kotlin compile, DB migration validation (no schema change made), integration tests against Postgres/Redis, any physical device.

## P2-I. Scenario matrix
| Scenario | Status |
|---|---|
| PC-A offline → PC-B (if benchmarked) or cloud | unit-VERIFIED |
| Both PCs offline → Android cloud | unit-VERIFIED (scheduler); live NOT TESTED |
| Node advertises no models | unit-VERIFIED |
| Invalid/expired/refresh-as-access token | unit-VERIFIED |
| Device impersonation | unit-VERIFIED |
| Duplicate request | IMPLEMENTED (service wrapper), NOT unit-tested (needs full AIVAService wiring) |
| Reconnect revalidates capabilities | IMPLEMENTED (register replaces record), NOT TESTED live |
| Backend unavailable → no fake success | IMPLEMENTED (Android returns offline), NOT TESTED live |
| Android offline / PC independence | NOT TESTED |

## P2-J. Physical validation — NOT TESTED (devices not accessible). Procedure (PowerShell)
```powershell
# After deploying this commit and rotating secrets (see P2-B)
$B = "https://aiva-yitg.onrender.com"
curl.exe -i "$B/health"; curl.exe -i "$B/health/ready"; curl.exe -i "$B/health/details"   # 200, 200, 401
# PC-A (RTX 3050 box)
ollama list; nvidia-smi
cd <repo>; node scripts/aiva-pc-a-agent.js     # enter owner email/password; expect model list + GPU line, "registered", heartbeats
# PC-B
ollama list; node scripts/aiva-pc-b-agent.js   # expect "benchmark: N tok/s"; if N < 4 PC-B correctly gets no local work
# Any logged-in PC (token from agent token file; do not paste into chat):
$h=@{Authorization="Bearer $env:AIVA_TOKEN";"x-device-id"="device_pc_a_df25104ec306"}
Invoke-RestMethod "$B/ai/fabric/nodes" -Headers $h   # real status, models, benchmark
# Cross-device conversation: Android (sign in) "my name is Cosmic" -> PC-A client "what is my name?" -> Android again
# Spoof test (must be 403): same token, header x-device-id: device_pc_b_ecb0dc3e073b
```

## P2-K. Remaining problems
1. Rotate/revoke exposed refresh tokens before 2026-12-07 (owner, Render access).
2. Deploy and verify on Render; determine the 403 root cause (Render dashboard/logs).
3. Android: compile Kotlin, build APK, test Keystore vault + login on the iQOO device (physical).
4. Refresh-token rotation/reuse detection; `AIVA_ALLOW_REGISTER` hardening and login rate limiting.
5. Gateway :5051 adapter into fabric (design + PC-B access).
6. Node registry is in-memory: backend restart drops presence until agents re-register (they do on failed heartbeat); persisting presence/dedupe keys needed for multi-instance.
7. Per-message executing-node persistence; live integration tests against Postgres/Redis/Ollama.
8. Git history still contains the old tokens (no rewrite performed by design).
