# AIVA Recovery Execution Plan

**Status:** Planning only. This plan does not authorize source edits, account changes, identity changes, migrations, deployments, builds, installations, task dispatch, or conversation writes.

## Priority 0 — Obtain missing runtime truth

### Required access

1. **Render dashboard or authorized read-only API access:** service metadata, deployed revision, deployment logs, environment-key presence and non-secret effective configuration, health/readiness logs, and provider status. Do not transmit or paste credentials.
2. **Supabase dashboard read-only access:** project status, database connectivity, applied `_prisma_migrations`, and schema comparison. Do not run migrations or query user content.
3. **Redis provider read-only status:** provider identity and connection/health metadata; do not expose the URL or password.
4. **PC-A physical availability:** operator access to PC-A or an approved remote read-only session. Record actual hostname, hardware, Ollama models, AIVA services, and node ID.
5. **PC-B label confirmation:** operator confirms `Cosmic_004` is PC-B and reports the hostnames shown locally on both computers. Do not register either identity file.
6. **Android operator-visible status:** with explicit permission in a later task, open the app normally and capture package/service/backend status without task dispatch or private audio. Current task expressly did not launch it.

### Exit criteria

- Physical PC-A and PC-B labels bound to unique device IDs, or inaccessible devices explicitly remain unavailable.
- Current Render service, deployed Git SHA, health/readiness result, and database/Redis/provider status recorded from account evidence.
- Android gateway target and current registration/heartbeat state observed through the app/backend’s read-only status surface.
- No unresolved discrepancy is treated as a successful connection.

## Priority 1 — Secure and restore the conversation path

### Blockers

- Render health is inconsistent (HTTP 200 and 403); 403 source is unknown.
- Authenticated `/ai/chat` was not tested; current runtime auth state is unknown.
- Android and desktop share a source default host but may have overrides.
- Android client source contains hard-coded token fallbacks; treat them as exposed.
- The authoritative conversation-memory store is unclear because both NestJS and Python conversation/memory implementations exist.

### Minimal corrective sequence (only after separate implementation approval)

1. Revoke/rotate the exposed Android fallback credentials using the identity provider/account dashboard; do not place replacements in source or chat.
2. Remove hard-coded token fallbacks from `apps/mobile/src/services/api/aiva-client.ts` and use the existing secure login/token storage flow.
3. Confirm one authoritative backend conversation API and memory owner. Reuse NestJS `/ai/chat` and `/ai/stream` if account/runtime evidence confirms that is the intended deployed authority; avoid reimplementing the API in Python.
4. Align desktop `apps/desktop/main.js` and Android `apps/mobile/src/services/api/aiva-client.ts` to the confirmed endpoint and authentication contract, preserving supported local fallback.
5. Execute the safe one-message plan from `AIVA_CONVERSATION_CONNECTIVITY_REPORT.md` only after explicit authorization and a disposable persisted-conversation strategy.

### Verification criteria

- One authenticated non-sensitive test prompt succeeds from each client and uses the same intended service/revision.
- Request IDs and conversation IDs correlate across client and backend logs.
- No credential is logged or bundled; invalid/expired tokens fail closed.
- Persistence and memory retrieval are confirmed without conflating Python local memory and server memory.

## Priority 2 — Reconcile device identity and Android fabric

### Evidence-based blockers

- `.aiva_node_identity.json` and `.aiva_pc_b_identity.json` both say hostname `psking004` but assign different device IDs and roles.
- PC-A is inaccessible at the last documented address; do not infer it is the current machine.
- Android discovery caches old PC-B gateway addresses. The active candidate host is `10.198.70.59`; local port 5051 is closed.
- Android targets Python gateway paths, while NestJS exposes a separate `/ai/fabric/*` API. A single authoritative registry/task/receipt system is not established.

### Minimal corrective sequence (after identity confirmation and approval)

1. Have the operator identify both physical PCs and confirm local hostnames. Preserve both identity files until unique ownership is proven.
2. Decide whether the production node authority is NestJS or the Python gateway, using deployed evidence and Android protocol compatibility.
3. If Python remains the authority, correct Android discovery to use a supported, current addressing mechanism; do not embed the current DHCP address as a permanent identity.
4. If NestJS is the authority, define and approve a compatibility migration for Android registration/heartbeat/task/receipt before changing clients. Preserve HMAC, assignment checks, replay protection, and audit.
5. Register only after each device’s ownership and credentials are reconciled; never create a duplicate to work around a hostname mismatch.

### Verification criteria

- Each device has one stable ID bound to one physical endpoint.
- PC-A and PC-B can independently register and heartbeat; Android uses the selected single authority.
- Polling, assignment, signed receipts, replay rejection, and revocation are verified without shell execution or expanded device permissions.

## Priority 3 — Restore PC-B and independent local inference

### Observed state

- `Cosmic_004` has `kokoro-service.py` and `whisper-service.py` processes and a local HTTP 200 on port 5050.
- Electron AIVA is not running; no AIVA startup entry or matching Windows service was observed.
- Port 5051 is closed and Ollama port 11434 is unavailable.
- Existing desktop source defaults `OLLAMA_BASE_URL` to loopback and sends cloud chat to Render.

### Minimal corrective sequence (after PC role confirmation)

1. Inspect service supervisor/logs and the app’s documented start procedure; do not kill or restart the currently running voice processes as part of diagnosis.
2. Determine whether the Python processes are healthy children of an expected AIVA installation or orphaned processes, and whether the separate gateway is intentionally absent.
3. On authorized maintenance, restore the supported Ollama service/model set only if this device is intended to provide local inference; do not install models or restart services during Phase 0.
4. Add a documented startup/health status that distinguishes Electron, Kokoro, Whisper, Ollama, and task gateway.

### Verification criteria

- Each service status is independently observable and accurately reports unavailable dependencies.
- PC-B can have a text/voice conversation with PC-A and Android offline, using a confirmed local model or explicit reduced-capability state.

## Priority 4 — Android wake and lifecycle correction

### Source finding

`apps/mobile/app/index.tsx` requests `RECORD_AUDIO` and calls `wakeWordService.startListening('BALANCED')` when granted. The source therefore auto-starts wake listening on component startup, rather than waiting for a persisted explicit enable. The currently installed app process and foreground wake service were inactive; runtime startup behavior was not physically tested.

### Minimal corrective sequence (after source-change approval)

1. Add/reuse a persisted wake preference defaulting to disabled; do not request microphone permission or start the wake foreground service until explicit user enable.
2. Keep wake-only capture separate from command/conversation capture; stop the service when disabled and honor Android foreground-service constraints.
3. Align gateway URL/auth configuration after the authority decision above.

### Verification criteria

- Fresh install and upgrade default to no microphone/wake service.
- Explicit enable requires permission and starts one foreground service; disable stops it.
- Reboot, app restart, permission denial, backend outage, TTS, and service restart retain the approved state without private audio collection before activation.

## Priority 5 — Persistence and provider resilience

Only after database and authoritative memory ownership are verified:

1. Compare live Prisma migration table with the two repository migrations and current schema; do not migrate during diagnosis.
2. Confirm NestJS startup/readiness behavior against actual logs. Source attempts Prisma connect and logs failures; health performs a database query; readiness is database-only. Redis source initializes via ioredis and degrades with warnings if ping fails.
3. Confirm active provider keys by presence/status only and test provider health through read-only status endpoints, not by creating conversations.
4. Define local persistence and synchronization only where current code lacks it, using stable conversation/message IDs and idempotent sync; prepare a separate migration and rollback plan before database writes.

## Phase gates and risks

| Gate | Must pass before next phase | Main risk if skipped |
|---|---|---|
| G0: runtime truth | Identity, deployed revision, DB/cache, provider, route, and client ownership facts recorded | Reconfiguring the wrong node or troubleshooting stale code/config |
| G1: auth and conversation | Exposed token fallback addressed; authenticated nonpersistent/disposable test path approved | Credential disclosure or unwanted persisted user conversation |
| G2: fabric authority | One protocol and physical ID mapping selected | Duplicate nodes, incompatible registration, unverifiable receipts |
| G3: PC local independence | Desktop/voice/model services observable; PC-A and PC-B tested separately | One device silently required for ordinary conversation |
| G4: Android privacy/runtime | Wake disabled by default and controlled lifecycle verified physically | Unintended microphone capture and background-service failure |
| G5: persistence/sync | DB migration state and conflict semantics confirmed | Data loss, duplicate history, or unsafe schema change |

## Current stop point

Remain in read-only recovery planning until Render/Supabase access and PC-A availability/identity are supplied. No source edits, builds, installations, service restarts, migrations, deployments, registrations, or authenticated conversations are part of this report.
