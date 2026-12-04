# AIVA 401 Root Cause Report

**Inspection date:** 2026-12-01  
**Scope:** Read-only local source inspection and verified Render evidence in [AIVA_RENDER_VERIFICATION_REPORT.md](AIVA_RENDER_VERIFICATION_REPORT.md). No requests were sent and no credentials were inspected or exposed.

## Finding

**Most likely caller: the Electron desktop renderer's diagnostics/presence polling loop. Confidence: medium-high as a source match; not proven as the deployed caller.** Render recorded repeated `GET /ai/fabric/nodes` requests about every ten seconds and the desktop UI polls diagnostics every ten seconds. The local diagnostics function requests that exact path. Render logs do not contain caller IP, user-agent, or a request ID, so source/runtime attribution cannot be conclusive.

## Exact local call chain

| Location | Evidence |
|---|---|
| `apps/desktop/src/App.tsx`, `updatePresence()` around lines 660-675 | Calls `window.electronAPI.getDiagnosticStatus()` immediately, then `setInterval(updatePresence, 10000)`. This is an intentional UI presence polling loop. |
| `apps/desktop/preload.js:89` | Exposes `getDiagnosticStatus` by invoking `get-diagnostic-status`. |
| `apps/desktop/main.js:2473` | IPC handler calls `getDiagnosticStatusReport()`. |
| `apps/desktop/main.js:1812-1834` | `getDiagnosticStatusReport()` calls `apiRequest('/ai/fabric/nodes', ...)`; failures are caught and displayed as backend unreachable. |
| `apps/desktop/main.js:877-888` | `apiRequest()` constructs the URL from `BACKEND_URL` and adds `Authorization: Bearer ...` only when `authTokens?.accessToken` is truthy. Otherwise it sends no Authorization header. |
| `apps/desktop/main.js:189` | Backend defaults to `https://aiva-yitg.onrender.com`, overridable by `AIVA_BACKEND_URL`. |
| `apps/desktop/main.js:838-855` | `loadTokens()` first reads the Electron user-data `tokens.json`; if absent, it attempts a workspace fallback file, saves the fallback into user data, or returns null. |
| `apps/desktop/main.js:2672-2703` | Startup loads tokens before creating the window and attempts device registration only when an access token exists. The renderer polling loop itself is not gated on authentication initialization/success. |

The same route string also exists as an unused client method in `apps/mobile/src/services/api/aiva-client.ts:393-395` and `packages/shared/api-client/src/index.ts:542-544`. Repository call-site search found no invocation of either method in TypeScript/TSX source. This makes them weaker candidates than Electron's actual polling call chain.

## Guard behavior and cause assessment

`backend/src/modules/auth/guards/device-auth.guard.ts:30-40` first checks for an Authorization header beginning with `Bearer `. Missing or malformed header produces the exact logged message `Missing or invalid Authorization header`. A syntactically present bearer token that fails validation produces a different message, `Invalid or expired authentication token`.

Therefore, the observed message is evidence of a missing/malformed header, not simply an expired JWT. In the desktop source, the direct explanation is `authTokens` or `accessToken` being absent when the request is made. Expiry could trigger a separate refresh flow, but it does not by itself explain this exact guard message if the client sends the bearer header.

On the inspected PC-B-like Windows host, the installed app's normal user-data token file was absent. A repository fallback token file existed and was found expired by checking only its expiry metadata; no token contents or claims were exposed. The installed application is version 0.1.0, and its in-memory auth state cannot be observed read-only. It is therefore unknown whether the packaged process loaded that fallback. If it did, an expired bearer would normally yield the guard's other error. **The exact runtime reason remains unproven.**

## Configuration and startup conclusions

- The endpoint's source default matches the Render AIVA URL. An environment override could change it, but the effective packaged value was not inspected; incorrect endpoint configuration is not supported by current evidence as the cause of the repeated Render route.
- Polling begins as part of UI mount and has no auth-ready condition. This can produce requests before login/token initialization or after startup with no stored credentials.
- Token refresh exists in `main.js` around lines 900-958 and is attempted on 401 only if refresh credentials are present. This does not remove the unauthenticated initial request.
- No deployed request metadata identifies a browser, desktop process, IP, user-agent, or request ID. Render confirms the route, cadence, and guard error only.

## Smallest safe corrective action

Keep `DeviceAuthGuard` intact. First instrument/inspect the existing desktop auth initialization state without logging token values, and suppress or defer this diagnostics poll until an authenticated session with a registered device is ready. Before changing code, correlate one naturally occurring request using safe server-side request metadata (caller IP/user-agent/request ID) or a local process trace. Do not place credentials in logs.

## Evidence classification

- **VERIFIED runtime:** Render accepted repeated requests to `GET /ai/fabric/nodes` without a valid Authorization header; they were rejected by `DeviceAuthGuard`. The events repeated about every ten seconds.
- **VERIFIED source:** Electron UI intentionally polls every ten seconds and diagnostics calls the same route; Authorization is conditional on access-token presence.
- **NOT VERIFIED:** Whether the Electron installation generated the Render events, its live in-memory token state, caller IP/user-agent, and whether any other external caller exists.
