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
