# AIVA Android Recovery Report

**Inspection date:** 2026-12-01  
**Scope:** Read-only source tracing and previously recorded physical-device observations. No launch, install, task dispatch, permission change, or app-data change was performed.

## Installed device and runtime evidence

Prior read-only device inspection identified a physical Android I2405 running Android 16, package `com.aiva.personal.ai`, version 1.0.2 / versionCode 3. At that observation the AIVA process and foreground service were not active. `RECORD_AUDIO` permission was granted. The app was not launched in this investigation, so current process state, current heartbeat and actual backend connectivity are **unknown**. A granted permission does not mean a microphone is currently capturing.

## Startup and lifecycle source

`apps/mobile/app/index.tsx:134-148` starts Android node setup in an asynchronous startup effect: it resolves a gateway URL, reads registration status, registers when needed, then starts heartbeat and task worker. Errors are caught and logged. This local startup path does not establish that the installed build contains the same source revision or that registration succeeded at runtime.

The same screen's wake-word initialization around `apps/mobile/app/index.tsx:1007-1024` requests `RECORD_AUDIO` and starts `wakeWordService.startListening('BALANCED')` when permission is granted (including the granted-permission branch). Therefore local source does not default wake recognition to disabled. The installed app's wake service was not active in the prior process snapshot; runtime startup behavior remains unverified because the app was not opened under this task.

## Backend configuration and stale LAN addresses

Cloud chat uses `EXPO_PUBLIC_AIVA_API_URL` or defaults to `https://aiva-yitg.onrender.com` in `apps/mobile/src/services/api/aiva-client.ts:20-22`. The node/task gateway uses a different URL resolver, `apps/mobile/src/services/remote/fabric-discovery.ts`:

- Port 5050 candidate addresses are listed at lines 8-14.
- Port 5051 candidate addresses are listed at lines 18-23.
- Both cached URLs initialize to `10.168.140.59` at lines 26-27.
- `resolvePcbBaseUrl()` and `resolveGatewayUrl()` return those cached values immediately when `forceRefresh` is false (lines 29-31 and 72-74), which is how `index.tsx` calls the gateway resolver at line 136.
- The fallback values at lines 62-63 and 101-102 also use the old subnet address.

The recorded PC-B host IP was `10.198.70.59`, absent from these candidates. Port 5051 was closed in the prior observation. The resolver's default behavior therefore does not discover a changed PC-B IP during normal startup and points at a stale address. This is a concrete source-level blocker for Android's local gateway registration/heartbeat/task flow.

## Registration protocol mismatch

The deployed Render service is NestJS; the Android node lifecycle code targets the Python gateway protocol and local port 5051. The Python gateway source is `packages/swarm/nodes/gateway.py` and its runner is `scripts/run_distributed_cluster.py`. Render's actual node registry and work endpoints live in `backend/src/ai/ai.controller.ts` and are guarded by `DeviceAuthGuard`. No live bridge between the Android Python client and NestJS registration/heartbeat/task routes was verified. The installed app's registration result and authenticated heartbeat are consequently **unknown**, not assumed successful.

## Conversation path

Android `sendChatMessage()` in `apps/mobile/src/services/api/aiva-client.ts:264-281` posts to `/ai/chat` using the Render API client. The client attaches a bearer token when present, and the backend requires both valid bearer authentication and a registered device identity. Source includes asynchronous token loading which could race a first request. No authenticated chat was sent and no successful conversation is claimed.

This cloud chat path can operate independently of PC-B in architectural terms, provided Android has network access, valid user/device credentials and a registered device. Whether it currently works is unverified. The local gateway task path is separate and presently blocked by stale LAN configuration and the inactive/unconfirmed Python gateway.

## Smallest correction required (planning only)

First reconcile the node authority: either migrate Android registration/task integration to the deployed NestJS contract, or deliberately operate the Python gateway as an approved local adapter. Then replace fixed LAN discovery defaults with a validated configurable discovery/address mechanism and verify registration/heartbeat. Independently, set wake listening to explicit user opt-in if startup privacy requires it. These are recommendations only; no implementation was performed.

| Finding | Evidence | Confidence | Smallest safe corrective action |
|---|---|---|---|
| Installed package/version observed | Prior read-only physical-device inventory | High at observation time | Recheck only when authorized; no reinstall. |
| No app process/service in prior snapshot | Read-only process inventory | High, time-specific | None; do not infer current state. |
| Source requests wake listening after permission | `index.tsx:1007-1024` | High for local source | Make wake start explicitly user-controlled if approved. |
| Gateway defaults are stale | `fabric-discovery.ts:8-27,29-31,72-74,101-108`; current recorded PC-B IP differs | High for source behavior | Replace static defaults with an agreed reachable endpoint/discovery configuration. |
| Android node integration targets Python gateway, while NestJS is deployed authority | Source and Render service inventory | High | Choose and document a single registration/task protocol. |
| Android cloud chat success | No authenticated request permitted/performed | Unknown | Approve one disposable, persistent test conversation or inspect existing safe request evidence. |

No Android tasks were dispatched, and no app was opened or modified.
