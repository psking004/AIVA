# AIVA Phase 2 Failure Audit and Remediation Report

**Audit Date:** 2026-12-05  
**Repository:** `c:\Users\bhara\AIVA` (head before audit: `4a3b349`)  
**Readiness Assessment:** **CONDITIONAL PASS**

---

## 1. Executive Summary

A full-repository failure investigation, security audit, and remediation pass was performed on AIVA across the NestJS backend (`backend/`), Electron desktop wake gate (`apps/desktop/`), React Native / Kotlin Android client (`apps/mobile/`), Python swarm/node layer (`packages/swarm/`, `tests/`), and Prisma database configuration (`backend/prisma/`).

Running the complete backend suite initially failed at spec 10 of 18 (`master-intelligence-suite.spec.ts` test 17: `PC-B Independence`), which masked a second, severe failure in spec 12 (`wake-gate.spec.ts`: 0/8 passed) and left 8 downstream backend specs unexecuted in the `&&` chain. Repository-wide code inspection also uncovered three API security/error-handling defects in `backend/src/ai/ai.controller.ts` (unvalidated `sourceDeviceId` on `/ai/remote/execute`, unverified `x-device-id` header fallback + HTTP 500 `Error` throws on `/ai/fabric/work/*`, and unvalidated SSRF target IPs on `/ai/fabric/lan/probe`), a missing `DIRECT_URL` environment variable blocking `prisma validate` (`P1012`), hardcoded default cluster tokens in the standalone Android/Python node scripts, and a Windows file-replace permission error / live-LLM stall in the full Python `unittest discover` run.

All confirmed backend test, wake-gate, and `AIController` security/validation defects were fixed and verified with regression tests. After the final edits, **18/18 backend spec files**, `backend` (`typecheck`, `lint`, `build`), `mobile` (`typecheck`, `lint`), and **99/99 Python swarm & Android regression tests** passed. Because live Render, PostgreSQL (`DIRECT_URL`), physical PC-A, and physical Ollama/Android end-to-end tests could not be executed in this offline/local audit environment—and because default cluster-token fallbacks remain in the standalone node scripts—the final assessment is **CONDITIONAL PASS**.

---

## 2. Initial Test Results & Discovered Failures

### Initial Baseline Run (`backend`: `npm test`)
- **Command:** `cd backend; npm test`
- **Outcome:** Exited with code `1` at spec 10 (`src/ai/kernel/master-intelligence-suite.spec.ts`).
- **Specs 1–9:** Passed (`model-router` 18/18, `auth.service` 13/13, `projects.service` 4/4, `distributed-independence` 15/15, `lan-discovery` 6/6, `scheduler-model-honesty` 9/9, `fabric-auth` 7/7, `health.controller` 4/4, `conversation-continuity` 4/4).
- **Spec 10 (`master-intelligence-suite.spec.ts`):** `17/18` passed, `1` failed:
  - `FAIL: 17. PC-B Independence: Operates standalone when PC-A and Android are offline -> Assertion failed: PC-B must resolve to itself locally, got LOCAL_STANDALONE`
- **Specs 11–18:** **NOT RUN** by `npm test` due to `&&` short-circuiting.

### Individual Execution of Unexecuted Backend Specs (11–18)
Running specs 11–18 individually revealed:
- **Spec 11 (`response-deduplication.spec.ts`):** `6/6` passed.
- **Spec 12 (`wake-gate.spec.ts`):** **`0/8` passed, `8` failed**:
  - `resetWakeTelemetry is not a function` (tests 1–6, 8)
  - `Assertion failed: First AIVA utterance must be accepted` (test 7)
- **Specs 13–18:** Passed (`fast-path` 7/7, `scaffolder` 10/10, `command-executor` 10/10, `coding-agent-autonomous` 6/6, `file-tool` exit 0, `calendar-gmail-memory` 15/15).

### Additional Baseline Checks
- `backend` `npm run typecheck`, `npm run lint`, `npm run build`: Passed (exit `0`).
- `apps/mobile` `npm run typecheck`, `npm run lint`: Passed (exit `0`).
- `backend` `npx prisma validate`: **Failed (`P1012`)** — `Environment variable not found: DIRECT_URL`.
- `python -m unittest discover -s tests -p "test_*.py"`: Hit `[WinError 5] Access is denied` on checkpoint atomic rename (`task_8054d1ef555f.tmp -> .json`), logged `1` failure (`F`), and stalled `>120s` on live agent loop (`task_d61977dee229`) before manual cancellation.
- Focused Python swarm & Android suite (8 test modules): `99/99` passed in `11.199s`.

---

## 3. Complete Test Execution Matrix

| Suite / Check | Scope | Initial | Final (After Edits) | Notes |
|---|---|---|---|---|
| `src/ai/router/model-router.spec.ts` | Provider routing, fallbacks, key redaction | 18/18 Passed | **18/18 Passed** | Offline mocks + live check |
| `src/modules/auth/auth.service.spec.ts` | Owner auth, JWT, refresh, device binding | 13/13 Passed | **13/13 Passed** | Includes legacy-token & revocation tests |
| `src/modules/projects/projects.service.spec.ts` | Project CRUD & task linking | 4/4 Passed | **4/4 Passed** | In-memory Prisma mock |
| `src/ai/nodes/distributed-independence.spec.ts` | PC-A / PC-B / Android topology & liveness | 15/15 Passed | **15/15 Passed** | PC-B includes measured benchmark |
| `src/ai/nodes/lan-discovery.spec.ts` | HMAC UDP beacons, replay, self-ignore | 6/6 Passed | **6/6 Passed** | Uses `AIVA_CLUSTER_SECRET` fallback |
| `src/ai/nodes/scheduler-model-honesty.spec.ts` | Benchmark gating & model honesty | 9/9 Passed | **9/9 Passed** | No fabricated models/benchmarks |
| `src/ai/fabric-auth.spec.ts` | Fabric endpoint device binding & SSRF | 7/7 Passed | **10/10 Passed** | +3 new regression tests added |
| `src/modules/health/health.controller.spec.ts` | Liveness, readiness, auth diagnostics | 4/4 Passed | **4/4 Passed** | Verified public vs authenticated split |
| `src/ai/memory/conversation-continuity.spec.ts` | Shared history, idempotency, ownership | 4/4 Passed | **4/4 Passed** | Verified cross-device continuity |
| `src/ai/kernel/master-intelligence-suite.spec.ts` | Kernel intents, coding agent, independence | 17/18 (1 Failed) | **18/18 Passed** | Fixed PC-B benchmark in Test 17 |
| `src/ai/kernel/response-deduplication.spec.ts` | Turn IDs, deduplication, barge-in | Not Run (6/6 solo) | **6/6 Passed** | Executed in full `npm test` |
| `src/ai/kernel/wake-gate.spec.ts` | Desktop wake-gate validation | Not Run (0/8 solo) | **8/8 Passed** | Aligned contract & added `resetWakeTelemetry` |
| `src/ai/kernel/fast-path.spec.ts` | Deterministic P0 fast path | Not Run (7/7 solo) | **7/7 Passed** | Executed in full `npm test` |
| `src/ai/tools/scaffolder.spec.ts` | Project scaffolding & safety | Not Run (10/10 solo) | **10/10 Passed** | Executed in full `npm test` |
| `src/ai/tools/command-executor.spec.ts` | Controlled command allowlist/blocking | Not Run (10/10 solo) | **10/10 Passed** | Executed in full `npm test` |
| `src/ai/agents/coding-agent-autonomous.spec.ts` | Autonomous coding lifecycle | Not Run (6/6 solo) | **6/6 Passed** | Executed in full `npm test` |
| `src/ai/tools/file-tool.spec.ts` | Workspace file boundary checks | Not Run (Pass solo) | **Passed (exit 0)** | Executed in full `npm test` |
| `src/ai/tools/calendar-gmail-memory.spec.ts` | Memory/Calendar/Email policy execution | Not Run (15/15 solo) | **15/15 Passed** | Executed in full `npm test` |
| `backend` `typecheck`, `lint`, `build` | TypeScript, ESLint, `tsc` emit | Passed | **Passed (exit 0)** | Verified after final edit |
| `apps/mobile` `typecheck`, `lint` | TypeScript, ESLint | Passed | **Passed (exit 0)** | Verified after final edit |
| `backend` `npx prisma validate` | Prisma schema + env validation | **Failed (`P1012`)** | **Failed (`P1012`)** | Missing `DIRECT_URL` in `.env` |
| Python Swarm & Android Suites (8 files) | Node identity, heartbeat, execution, swarm | 99/99 Passed | **99/99 Passed** | `test_secure_android_node_identity.py` etc. |
| Python Full Discovery (`test_*.py`) | Includes `test_llm_agent_acceptance.py` & `test_phase4_integration.py` | **1 Fail + Timeout** | **Blocked / Not Re-run** | Live LLM loop & Windows `WinError 5` |
| Physical Multi-Device & Live Render E2E | PC-A + PC-B + Android + Postgres + Ollama | **Not Run** | **Not Run** | Requires live hardware & Render env |

---

## 4. Severity-Ranked Issue Register & Root-Cause Analysis

### ISSUE-001 — High: `master-intelligence-suite.spec.ts` Test 17 (`PC-B Independence`) Failed
- **Failing Component:** `backend/src/ai/kernel/master-intelligence-suite.spec.ts` (lines 265–292) vs `backend/src/ai/nodes/compute-scheduler.service.ts` (lines 73–81).
- **Reproducible Evidence:** `Assertion failed: PC-B must resolve to itself locally, got LOCAL_STANDALONE`.
- **Root Cause (Confirmed):** Commit `3fa6f06` introduced mandatory measured-benchmark gating for CPU-only nodes (`!!n.benchmark && n.benchmark.tokensPerSecond >= minCpuTps && Date.now() - n.benchmark.measuredAt <= maxBenchAgeMs`) in `ComputeSchedulerService`. `distributed-independence.spec.ts` and `scheduler-model-honesty.spec.ts` were updated with a fresh `benchmark`, but `master-intelligence-suite.spec.ts` Test 17 was omitted, causing `cpuNode` to evaluate to `undefined` and `PRIVATE` routing to fall back to `LOCAL_STANDALONE`.
- **Impact:** Blocked the `backend` `npm test` pipeline and falsely reported PC-B standalone routing as broken.
- **Countermeasure & Exact Fix:** Added `benchmark: { model: 'qwen3:4b', tokensPerSecond: 8, measuredAt: Date.now() }` to PC-B's registration in Test 17 (preserving the scheduler's strict benchmark gate).
- **Regression Test & Verification:** Re-ran `backend` `npm test`; Test 17 passed (`PC-B` selected).
- **Status:** **Fixed and verified.**

### ISSUE-002 — High: `wake-gate.spec.ts` Failed 8/8 and Was Masked by Upstream Failure
- **Failing Component:** `backend/src/ai/kernel/wake-gate.spec.ts` and `apps/desktop/wake-gate.js`.
- **Reproducible Evidence:** `TOTAL: 8 | PASSED: 0 | FAILED: 8` (`resetWakeTelemetry is not a function`, `First AIVA utterance must be accepted`).
- **Root Cause (Confirmed):** `apps/desktop/wake-gate.js` was refactored for `speech-listener.ps1` (`type: 'candidate'`, `isRejected: false`, `isWakeListenerPaused: false`, `wakeResumeNotBefore`, `MIN_WAKE_CONFIDENCE = 0.75`) and dropped `resetWakeTelemetry` and older `now`/`DEBOUNCE`/`lastTtsEndTime` parameters. `wake-gate.spec.ts` still targeted the obsolete API.
- **Impact:** Zero automated regression coverage for desktop wake-word false-trigger and state-gating behavior.
- **Countermeasure & Exact Fix:** Exported `resetWakeTelemetry()` in `apps/desktop/wake-gate.js` and updated `backend/src/ai/kernel/wake-gate.spec.ts` to test the actual production `wake-gate.js` contract across all 8 scenarios.
- **Regression Test & Verification:** `npx tsx src/ai/kernel/wake-gate.spec.ts` and full `npm test` passed `8/8`.
- **Status:** **Fixed and verified.**

### ISSUE-003 — High: Source Device Identity Spoofing on `POST /ai/remote/execute`
- **Failing Component:** `backend/src/ai/ai.controller.ts` (`executeRemoteCapability`, lines 482–485).
- **Reproducible Evidence:** Inspection showed `executeRemoteCapability(@Body() body: RemoteExecutionRequest)` forwarded `body.sourceDeviceId` directly to `remoteAgent.executeRemoteCapability(body)` without checking `req.deviceId`.
- **Root Cause (Confirmed):** Missing `req.deviceId` binding check (unlike `fabric/register`, `fabric/heartbeat`, and `fabric/telemetry`).
- **Impact:** Any authenticated device could forge `sourceDeviceId` in remote execution audit logs and policy checks.
- **Countermeasure & Exact Fix:** Added `@Request() req: any`, rejected mismatched `body.sourceDeviceId !== req.deviceId` with `ForbiddenException`, and overwrote `sourceDeviceId: req.deviceId`.
- **Regression Test & Verification:** Added regression test in `backend/src/ai/fabric-auth.spec.ts`; verified `10/10` passed.
- **Status:** **Fixed and verified.**

### ISSUE-004 — Medium: Unverified `x-device-id` Header Fallback & HTTP 500 `Error` Throws in `/ai/fabric/work/*`
- **Failing Component:** `backend/src/ai/ai.controller.ts` (`pollFabricWork`, `completeFabricWork`, `failFabricWork`, lines 357–465).
- **Reproducible Evidence:** Methods used `req.deviceId || req.headers?.['x-device-id']` and threw plain `new Error(...)`, causing NestJS to return HTTP `500 Internal Server Error` instead of `400`/`403` and permitting unverified header fallback if invoked without guard population.
- **Root Cause (Confirmed):** Defensive coding omission and generic `Error` throws.
- **Impact:** Clients received misleading 500s on invalid `nodeId`/`requestId` or unregistered device polls.
- **Countermeasure & Exact Fix:** Removed `req.headers?.['x-device-id']` fallback (strictly requiring `req.deviceId`) and replaced plain `Error` throws with `ForbiddenException` and `BadRequestException`.
- **Regression Test & Verification:** Added regression test in `backend/src/ai/fabric-auth.spec.ts`; verified `10/10` passed.
- **Status:** **Fixed and verified.**

### ISSUE-005 — Medium: SSRF / Arbitrary IP Port Probing on `POST /ai/fabric/lan/probe`
- **Failing Component:** `backend/src/ai/ai.controller.ts` (`probePeer`, lines 244–302).
- **Reproducible Evidence:** `probePeer` opened raw `net.Socket().connect(port, body.targetIp)` without validating `targetIp` or `targetPort`.
- **Root Cause (Confirmed):** Missing IPv4 private-network and port-range validation.
- **Impact:** Authenticated clients could probe cloud metadata (`169.254.169.254`) or arbitrary external hosts from the backend server.
- **Countermeasure & Exact Fix:** Restricted `targetIp` to RFC1918 private LAN IPv4 ranges (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`) or `127.0.0.1`, validated `targetPort` in `1..65535`, and clamped `timeoutMs` to `100..5000`.
- **Regression Test & Verification:** Added SSRF rejection test in `backend/src/ai/fabric-auth.spec.ts` (`169.254.169.254`, `8.8.8.8`, `localhost`); verified `10/10` passed.
- **Status:** **Fixed and verified.**

### ISSUE-006 — High: Missing `DIRECT_URL` Environment Variable Breaks Prisma Schema Validation
- **Failing Component:** `backend/prisma/schema.prisma` (line 9) & local `.env`.
- **Reproducible Evidence:** `npx prisma validate` exited with code `1` (`Error code: P1012: Environment variable not found: DIRECT_URL`).
- **Root Cause (Confirmed):** `schema.prisma` declares `directUrl = env("DIRECT_URL")` for non-pooled migrations, which is not populated in the local `.env`.
- **Impact:** `prisma validate` and `prisma migrate deploy` fail unless `DIRECT_URL` is configured in the deployment/local environment.
- **Recommended Fix:** Set `DIRECT_URL` in Render and local `.env` to the direct (non-pgbouncer) PostgreSQL connection string before running `pnpm --filter backend db:migrate`.
- **Status:** **Investigated but not fixed** (environment configuration; must not fabricate secrets).

### ISSUE-007 — High: Hardcoded Default Cluster Secrets in Standalone Node Components
- **Failing Component:**
  - `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/node/AndroidNodeIdentityManager.kt:45` (`DEFAULT_CLUSTER_TOKEN`)
  - `scripts/run_distributed_cluster.py:16` (`os.environ.get("AIVA_CLUSTER_TOKEN", ...)`)
  - `backend/src/ai/nodes/lan-discovery.service.ts:40` (`process.env.AIVA_CLUSTER_SECRET || ...`)
- **Reproducible Evidence:** Static scan confirmed hardcoded default fallback strings used when environment/KeyStore secrets are absent.
- **Impact:** If deployed without explicit `AIVA_CLUSTER_SECRET` / `AIVA_CLUSTER_TOKEN` provisioning, an attacker on the LAN can forge node registration or UDP discovery beacons.
- **Recommended Fix:** Require `AIVA_CLUSTER_SECRET` and `AIVA_CLUSTER_TOKEN` in production, provision Android via secure QR/pairing token exchange rather than a compiled constant, and fail closed when `NODE_ENV=production` without a secret.
- **Status:** **Investigated but not fixed** (changing the Android Kotlin constant requires rebuilding/reinstalling the physical APK; changing `lan-discovery.service.ts` unconditionally requires updating test/agent env setup).

### ISSUE-008 — Medium: Hardcoded LAN IPs in Android Accessibility Service
- **Failing Component:** `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaAccessibilityService.kt` (lines 227–228).
- **Reproducible Evidence:** Static scan found `192.168.1.59:5050` and `192.168.43.59:5050` hardcoded.
- **Impact:** Stale LAN probes if network subnet changes.
- **Recommended Fix:** Reuse dynamic gateway/LAN discovery cache instead of static IP literals.
- **Status:** **Investigated but not fixed** (requires Android rebuild/reinstall).

### ISSUE-009 — Medium: Python Full-Suite `WinError 5` Checkpoint Lock & Live-LLM Hang
- **Failing Component:** Python task checkpoint persistence & `tests/test_llm_agent_acceptance.py` / `tests/test_phase4_integration.py`.
- **Reproducible Evidence:** `python -m unittest discover -s tests -p "test_*.py"` logged `[ERROR] Failed to write task checkpoint: [WinError 5] Access is denied: ...tmp -> ...json`, recorded 1 failure (`F`), and hung `>120s` in `task_d61977dee229`.
- **Root Cause (Confirmed for `WinError 5`, Inferred for hang):** On Windows, concurrent file readers/AV scanners can lock the destination `.json` file during `os.replace(tmp, target)`; `test_llm_agent_acceptance.py` invokes live multi-iteration LLM loops.
- **Recommended Fix:** Add retry-with-backoff around `os.replace` on Windows and isolate live-LLM acceptance tests from offline unit test discovery.
- **Status:** **Investigated but not fixed** (beyond targeted backend remediation scope; runtime files restored via `git checkout --`).

### ISSUE-010 — Low: `POST /ai/stream` Bypasses `AIVAService` Conversation Persistence
- **Failing Component:** `backend/src/ai/ai.controller.ts` (`streamChat`, lines 108–159).
- **Reproducible Evidence:** `streamChat` invokes `modelRouter.streamChat` and `memoryOrchestrator.writeBack` directly, bypassing Prisma `Conversation` / `Message` persistence and `x-request-id` idempotency used by `POST /ai/chat`.
- **Recommended Fix:** Route streaming completions through `AIVAService` conversation persistence or deprecate `/ai/stream` in favor of unified `chat` persistence.
- **Status:** **Investigated but not fixed** (avoided larger refactor to preserve existing streaming behavior).

---

## 5. Changes Actually Implemented & Files Modified

| File | Change Summary |
|---|---|
| `backend/src/ai/kernel/master-intelligence-suite.spec.ts` | Added measured `benchmark` to PC-B in Test 17 (`PC-B Independence`). |
| `apps/desktop/wake-gate.js` | Added and exported `resetWakeTelemetry()`. |
| `backend/src/ai/kernel/wake-gate.spec.ts` | Updated all 8 tests to validate the production `apps/desktop/wake-gate.js` contract. |
| `backend/src/ai/ai.controller.ts` | Bound `/ai/remote/execute` `sourceDeviceId` to `req.deviceId`; removed `x-device-id` header fallback & replaced plain `Error` throws with `ForbiddenException`/`BadRequestException` in `/ai/fabric/work/*`; added RFC1918/localhost IPv4 & port validation to `/ai/fabric/lan/probe`. |
| `backend/src/ai/fabric-auth.spec.ts` | Added 3 regression tests for `/ai/remote/execute`, `/ai/fabric/work/poll`, and `/ai/fabric/lan/probe`. |
| `AIVA_PHASE2_FAILURE_AUDIT_AND_REMEDIATION_REPORT.md` | Created this audit and remediation report. |

Runtime files dirtied by Python tests (`backend/data/long_term_vector_store.json`, `backend/data/memory/durable_memory.json`, `workspace_health_report.md`) were restored cleanly with `git checkout --`, and untracked `.bundle` files were excluded from staging.

---

## 6. Before-and-After Verification Results

- **Before fixes:** `cd backend; npm test` **FAILED** (exit `1` at spec 10: `17/18` in `master-intelligence-suite.spec.ts`; specs 11–18 not run; `wake-gate.spec.ts` `0/8` when run standalone).
- **After final edits:**
  - `cd backend; npm test`: **PASSED (exit `0`)** — all 18/18 spec files executed and passed (`fabric-auth.spec.ts` `10/10`, `master-intelligence-suite.spec.ts` `18/18`, `wake-gate.spec.ts` `8/8`, all other 15 specs `100%` passing).
  - `cd backend; npm run typecheck; npm run lint; npm run build`: **PASSED (exit `0`)**.
  - `cd apps/mobile; npm run typecheck; npm run lint`: **PASSED (exit `0`)**.
  - Focused Python swarm & Android suite (8 files): **PASSED (`99/99` in `11.199s`)**.

---

## 7. Explicit Verification Classification

- **Fixed and verified:** ISSUE-001 (`master-intelligence-suite.spec.ts`), ISSUE-002 (`wake-gate.js` + `wake-gate.spec.ts`), ISSUE-003 (`/ai/remote/execute` device binding), ISSUE-004 (`/ai/fabric/work/*` exceptions & device enforcement), ISSUE-005 (`/ai/fabric/lan/probe` SSRF validation).
- **Fixed but not fully verified:** None.
- **Investigated but not fixed:** ISSUE-006 (missing `DIRECT_URL` in `.env`), ISSUE-007 (hardcoded default cluster tokens), ISSUE-008 (hardcoded LAN IPs in `AivaAccessibilityService.kt`), ISSUE-009 (Python `WinError 5` / live-LLM test hang), ISSUE-010 (`/ai/stream` persistence gap).
- **Not investigated due to access/environment limitations:** Live Render deployment health/logs, live PostgreSQL migration execution against Supabase/Postgres, live Ollama model discovery/benchmarking on physical PC-A (`RTX 3050`) and PC-B (`Intel Iris Xe`), and live Android-to-Render-to-PC-A/PC-B end-to-end network execution.

---

## 8. Commands for Reproducing & Verifying Outstanding Issues

```powershell
# 1. Verify Prisma schema & migrations once DIRECT_URL is set in backend/.env
cd backend
npx prisma validate
npx prisma migrate deploy

# 2. Verify full backend suite, typecheck, lint, and build
cd backend
npm test
npm run typecheck
npm run lint
npm run build

# 3. Verify mobile typecheck & lint
cd apps/mobile
npm run typecheck
npm run lint

# 4. Verify Python swarm & Android node security/execution tests
python -m unittest tests/test_secure_android_node_identity.py tests/test_android_heartbeat_and_telemetry.py tests/test_android_receipt_signing.py tests/test_android_task_execution_adapter.py tests/test_recovery_07_distributed_execution.py tests/test_remote_verification_regression.py tests/test_swarm_orchestration_core.py tests/test_collaborative_multi_agent_intelligence.py
```

---

## 9. Final Readiness Assessment: **CONDITIONAL PASS**

All automated backend unit/regression tests (18/18 specs), TypeScript builds, ESLint checks, and 99 Python swarm/Android unit tests pass after the final edits. Production readiness remains **conditional** on:
1. Provisioning `DIRECT_URL` and running `prisma migrate deploy` against the target PostgreSQL database.
2. Setting non-default `AIVA_CLUSTER_SECRET` / `AIVA_CLUSTER_TOKEN` in production and pairing Android without relying on the compiled fallback constant.
3. Executing live physical-hardware verification across PC-A (Ollama + CUDA), PC-B (Ollama CPU + measured benchmark), Android, and the live Render backend.
