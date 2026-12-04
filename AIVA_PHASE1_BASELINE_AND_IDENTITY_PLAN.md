# AIVA Phase 1 Baseline and Identity Plan

**Prepared:** 2026-12-01  
**Repository:** `C:\Users\bhara\AIVA`  
**Purpose:** Preserve the verified starting state and define the smallest safe Phase 1 identity/authentication work. This is an inspection and plan; no application source, credentials, identities, or services were changed.

## 1. Worktree baseline

Both existing worktrees are on the same base commit, `2a48b32bc9e1ead86843eca56d621556e647f667`.

| Worktree | Branch / HEAD | Worktree changes | Assessment |
|---|---|---|---|
| `C:\Users\bhara\AIVA` | `main` / `2a48b32bc9e1ead86843eca56d621556e647f667` | 202 tracked/untracked status entries at inspection; 34 tracked modified paths in `git diff --stat`, with extensive untracked reports, runtime data, packages and tests | Not a safe place for Phase 1 source edits. Preserve all entries. |
| `C:\Users\bhara\AIVA-wake-verify` | detached / same HEAD | 11 status entries: six tracked modified desktop paths and untracked wake tests/control/preferences | Not suitable for Phase 1 edits because it contains overlapping changes to `main.js` and generated renderer files. Preserve it as the wake-verification worktree. |

Both directories are registered worktrees. No repository `AGENTS.md` guidance was found in the inspected file list. No reset, clean, stash, restore, branch switch, or file move was performed.

### Change overlap and integrity checks

- The original worktree has unrelated desktop, Android, Python conversation/memory/swarm/tooling changes, runtime data, and many untracked reports and packages. The large `kokoro-service.py` edit and Android bundle change are unrelated to Phase 1 and must not be brought into it.
- Wake worktree tracked modifications include `apps/desktop/main.js`, `apps/desktop/speech-listener.ps1`, `apps/desktop/src/App.tsx`, `apps/desktop/src/types.d.ts`, `apps/desktop/wake-gate.js`, and renderer output. Its untracked additions include `apps/desktop/test/`, `wake-listening-control.js`, and `wake-preferences.js`.
- The wake and original versions of `wake-gate.js` and `speech-listener.ps1` have matching SHA-256 hashes, while `main.js` differs between worktrees. Thus copying or merging `main.js` wholesale would mix separate lifecycle work.
- Original-worktree identity and token fallback files are ignored local artifacts. They were not read into this report, copied, or modified. The wake worktree contains an ignored `.aiva_node_identity.json`; it remains untouched.

SHA-256 of selected source files at baseline (hashes are integrity markers, not credential values):

| Path | Original worktree | Wake-verification worktree |
|---|---|---|
| `apps/desktop/main.js` | `1D586A134147B6231C3162E9D2E5D48032C5757E5009D5C58706BA4946278F5E` | `9CF7C74C82D86B3908DD798FE4A089BE84222854F53596CE005986D2F8EA607E` |
| `apps/desktop/wake-gate.js` | `DD3A2A16F3F262A3B407377C1BDF5E8261FA595C39283767935D54C8E7436443` | `DD3A2A16F3F262A3B407377C1BDF5E8261FA595C39283767935D54C8E7436443` |
| `apps/desktop/speech-listener.ps1` | `C32DBFC09B36D2698759F83BD39645544350B807ADC5C0B23179C08841B0CA66` | `C32DBFC09B36D2698759F83BD39645544350B807ADC5C0B23179C08841B0CA66` |
| `apps/mobile/src/services/remote/fabric-discovery.ts` | `4BA3F604BE7ACB2016ABD22E46E81F5AD77DDF3B17AABDE535C3CFEC85CBB5C9` | Not present in the wake worktree change set |

The original `main.js` contains wake-gate changes that overlap the wake worktree. Phase 1 should not edit either dirty copy. A separate clean worktree at the verified base is the appropriate place for any focused Phase 1 implementation.

After verifying the base and confirming the suggested destination did not already exist, a clean isolated worktree was created at `C:\Users\bhara\AIVA-phase1-auth`, branch `codex/phase1-auth`, HEAD `2a48b32bc9e1ead86843eca56d621556e647f667`. It was clean at creation. Subsequent Phase 1 source changes are limited to that worktree. The original and wake-verification source files were not edited by this implementation.

## 2. Proposed identity mapping

| Physical endpoint | Proposed mapping | Evidence | Confidence / status |
|---|---|---|---|
| Accessible HP Pavilion x360 host `Cosmic_004` | PC-B / `CPU_LOCAL_NODE` | Hardware inventory and multiple historical project documents identify this machine as PC-B. Prior inventory observed Intel i5-1335U, 16 GB RAM, Intel Iris Xe. | Likely; owner confirmation still required before assigning or registering identity. |
| PC-A | PC-A / `psking004`, primary compute endpoint | The latest owner-supplied master implementation prompt identifies PC-A as hostname `psking004`, Intel 13th-generation CPU, NVIDIA RTX 3050. | Owner-confirmed mapping. Current reachability/runtime remains unverified. |
| Android I2405 | ANDROID | Prior read-only physical-device inspection found package `com.aiva.personal.ai`, Android 16. | Device observed; current registration and heartbeat not verified. |

### Identity-file conflict and remaining verification

The tracked `.aiva_node_identity.json` identifies PC-A / `AI_POWER_NODE` with hostname `psking004`; ignored `.aiva_pc_b_identity.json` identifies PC-B / `CPU_LOCAL_NODE` but also claims hostname `psking004`. The latest owner-supplied master prompt confirms the physical map: PC-A is `psking004` with RTX 3050; PC-B is `Cosmic_004`, HP Pavilion x360 with Iris Xe. Therefore the PC-B identity file's hostname is stale or incorrect. This resolves the physical endpoint assignment but does not prove which device IDs are currently registered in production.

`apps/desktop/main.js:787-833` loads the persistent user-data identity first, otherwise selects a workspace identity file using a hardware-derived role. The role is inferred from NVIDIA/CUDA detection in `detectHardware()` around lines 700-746. The loader does not validate the saved hostname or hardware against the current host before accepting the identity. It also generates a default node label from the same inferred role. This can perpetuate a wrong mapping; no identity is changed by this plan.

**Remaining verification before identity repair or registration:** inspect the currently registered device records through an approved read-only backend/account view and compare the existing device IDs. Do not rewrite IDs, register a duplicate, or modify either identity file until the ID-to-registration relationship is established. Current PC-A reachability remains unverified.

## 3. Authentication and diagnostics source baseline

| Area | Current source behavior | Phase 1 impact |
|---|---|---|
| Startup | `apps/desktop/main.js:2672-2703` loads an identity and token store, creates the UI, then starts background registration only when an access token exists. Voice services start independently. No explicit auth lifecycle state is exposed to the renderer. | Add a state machine with explicit `INITIALIZING`, `UNAUTHENTICATED`, `AUTHENTICATING`, `AUTHENTICATED`, `DEVICE_REGISTERING`, `DEVICE_READY`, `AUTH_ERROR`, and `REVOKED` states. Never equate a loaded token with a ready device. |
| Token storage | `main.js:838-855` reads user-data `tokens.json`, then falls back to a workspace token file and copies that value into user data. Token values were not inspected. | Remove implicit workspace credential import from the implementation plan; retain user login and app-private storage. Never log values. Assess migration behavior without deleting existing files. |
| Request construction | `main.js:877-888` sends `Authorization` only if an access token is in memory and always supplies the selected device ID or a generic fallback. | Protected requests must fail locally while auth/device state is not ready; do not send a placeholder device ID. |
| Refresh | `main.js:900-958` attempts refresh after HTTP 401 only when a refresh token exists. A failed refresh does not establish an explicit terminal auth state, and repeated callers can retry independently. | Serialize refresh, transition to `AUTH_ERROR` on definitive failure, and stop protected polling until login/recovery. Avoid token logging. |
| Device registration | `registerDeviceAndFabric()` at `main.js:967-1047` registers the user device then fabric node; it treats some 400/409 responses as already registered. It starts heartbeat/worker after success. | Represent auth and device readiness separately; verify existing registration semantics before changing conflict handling. Registration must not begin until identity mapping is confirmed. |
| Diagnostics endpoint | `getDiagnosticStatusReport()` at `main.js:1812-1854` calls protected `GET /ai/fabric/nodes`. `apps/desktop/src/App.tsx:660-675` calls it on mount and every 10 seconds, without a readiness condition. | Poll only in `DEVICE_READY`, use one timer, bounded retry/backoff, suspend on logout/auth failure, resume after successful registration. Keep `DeviceAuthGuard` enabled. |
| Login/logout | `main.js:1780-1805` persists login tokens then awaits device/fabric registration, but reports login success without checking the registration boolean. No logout IPC path was located in inspected desktop source. | Make login outcome distinguish authenticated from device-ready. Add a real logout lifecycle only after reviewing existing account/revocation contract; do not invent server-side revocation behavior. |

The exact diagnostics 401 caller remains unproven at runtime. Render logs show the missing/malformed Authorization-header branch of `DeviceAuthGuard`; that error is distinct from the guard's invalid/expired-token error. The local ten-second Electron poll is a strong source match, not a demonstrated caller.

## 4. Smallest safe Phase 1 implementation plan

1. Use a new, clean worktree at base `2a48b32bc9e1ead86843eca56d621556e647f667`; do not merge either existing dirty worktree.
2. Implement/test a small authentication lifecycle controller in isolation, with token values kept in the Electron main process and only redacted state sent over IPC.
3. Gate `/ai/fabric/nodes` diagnostics polling and other protected fabric polling on `DEVICE_READY`; add one timer, stop on logout/auth failure, and bounded backoff.
4. Ensure startup registration is awaited as a state transition and that login does not claim device readiness when registration fails.
5. Do not change identity files or perform registration/runtime tests until the owner confirms the physical mapping. Unit tests can use synthetic identities and mocked backend responses.
6. Preserve the existing `DeviceAuthGuard`; add focused tests for unauthenticated startup, successful registration, logout/poll suspension, refresh recovery/failure, invalid credentials and duplicate-timer prevention.
7. Report exact code changes and test evidence before any build, physical install, service change, or deployment.

## 5. Decisions and limitations

- **Owner confirmation outstanding:** Is `Cosmic_004` PC-B, and what is the current PC-A hostname/device? This is needed before assigning or registering identities.
- **Logout contract unresolved:** No desktop logout path was located. The server-side revocation semantics should be inspected before introducing logout behavior.
- **Deployment not implied:** Render runs commit `0464d08fd2642e24b377aa016184a5a218d67f14`; local base `2a48b32...` is not deployed. No deployment is planned here.
- **Runtime limits:** PC-A was unavailable. No live authenticated conversation, device re-registration, or test task was run in this baseline review.

## Evidence status

- **VERIFIED:** Both worktree paths, branches/HEADs, dirty status summaries, source overlap, selected file hashes, and local source call chains listed above.
- **VERIFIED from prior physical observations:** Cosmic_004 hardware snapshot, PC-B-like desktop process snapshot, Android package/version snapshot, and prior service port observations; these are historical and time-specific.
- **UNVERIFIED:** Physical ownership of the conflicting identity files, current PC-A status, current authenticated device registration, successful authenticated chat, and live deployed migration compatibility.

No implementation, build, install, launch, registration, database operation, deployment, or Git commit/push was performed while preparing this baseline.
