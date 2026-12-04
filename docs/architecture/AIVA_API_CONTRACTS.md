# AIVA Unified API Contracts

**Status:** Proposed contracts. Existing endpoints are listed for migration mapping, not asserted as already conformant.

PC-A, PC-B, and Android use the same conversation/session APIs. PC-A and PC-B are full desktop clients; their endpoint/voice capabilities are not implied by their compute role. Audio capture and playback stay on each client and route through the OS audio stack.

## Existing API surface

- `POST /ai/chat`: authenticated `ChatRequestDto` with `message`, optional `conversationId`, strategy/provider/model. Calls `AIVAService.chat` (`backend/src/ai/ai.controller.ts`).
- `POST /ai/stream`: SSE but currently forwards only the current user message to `ModelRouterService.streamChat`; it records turns separately and does not use the same context path.
- `GET /ai/status`, `GET /ai/memory/stats`: provider and memory introspection.
- `POST /ai/fabric/register`, `/fabric/heartbeat`, `/fabric/schedule`, `/fabric/telemetry`, `/fabric/work/poll`, `/fabric/work/complete`, `/fabric/work/fail`: Nest compute fabric endpoints.
- Python gateway has `/nodes/tasks/poll`, `/nodes/tasks/receipt`, `/tasks/dispatch`; Android polls outbound and returns signed receipts (`packages/swarm/nodes/gateway.py`).

## Proposed conversation API

All requests require existing device authentication. The server derives `userId` from identity; clients cannot choose another owner. `conversationId` is optional only on create. `requestId` is an idempotency key; `turnId` is stable across reconnect/retry.

### `POST /v1/conversations`

Request: `{ "clientDeviceId": "...", "title": null }`  
Response: `{ "conversationId": "uuid", "createdAt": "RFC3339", "lastSequence": 0 }`

### `GET /v1/conversations/{conversationId}`

Returns owner-scoped metadata and cursor. `GET /v1/conversations/{id}/turns?before={cursor}&limit=50` returns ordered persisted turns with source device and status. Authorization is checked against the authenticated owner on every request.

### `POST /v1/conversations/{conversationId}/turns:stream`

Request:

```json
{
  "requestId": "uuid",
  "turnId": "uuid",
  "message": { "text": "...", "language": "en-US" },
  "clientDeviceId": "device-id",
  "responseMode": "text",
  "audioSessionId": null,
  "routing": {
    "policy": "default|local-first|local-only|cloud-first",
    "requestedProvider": "auto|ollama|gemini|openrouter",
    "requestedModel": "optional-provider-model-id",
    "allowCloud": true
  },
  "contextCursor": 42
}
```

This POST contract is for text turns and uses SSE (`text/event-stream`) with `Cache-Control: no-cache`, no intermediary buffering, and heartbeats. Voice turns use the duplex WebSocket contract below. Every event includes `conversationId`, `turnId`, monotonic `sequence`, and server timestamp; voice events also include `audioSessionId`.

| Event | Payload | Meaning |
|---|---|---|
| `turn.accepted` | `{requestId, turnId}` | Idempotent acceptance and durable user-turn write. |
| `context.status` | `{sources[], cursor}` | Context/history retrieval progress; source identifiers only, no secrets. |
| `tool.proposed` | `{toolCallId, toolId, risk, approvalRequired}` | A proposed action; high-risk tools wait for approval. |
| `tool.status` | `{toolCallId, state, nodeId?}` | Queued/running/completed/failed. |
| `response.delta` | `{text, index}` | Incremental assistant text. |
| `audio.delta` | `{utteranceId, codec, sampleRate, channels, chunkIndex}` plus ordered binary audio frame | Incremental speech data on the voice WebSocket only, after streaming TTS is implemented. |
| `response.completed` | `{assistantTurnId, fullText, provider, model, nodeId?, usage?, latency}` | Terminal successful response and persisted result. |
| `response.cancelled` | `{reason}` | Cancellation acknowledged; partial output remains marked partial. |
| `response.error` | `{code, retryable, safeMessage}` | Stable machine-readable error. |
| `audio.route` | `{inputDeviceId, outputDeviceId, inputFormat, outputFormat, state, reason}` | OS route changed, endpoint disconnected, fallback selected, or route recovered. |
| `audio.state` | `{microphoneState, playbackState, permission, muted}` | Current capture/playback state; no implicit permission grant. |
| `route.selected` | `{requestedProvider, requestedModel, effectiveProvider, effectiveModel, nodeId?, fallback, policyId}` | Effective backend-approved route. Sensitive policy details are not exposed. |

`routing.requestedProvider` and `routing.requestedModel` are client preferences, not authorization. `allowCloud=false` is a hard client constraint; server privacy policy may be stricter. The backend validates requested provider/model against the owner policy, availability, capability, and data-egress rules. A disallowed explicit request returns `ROUTE_NOT_ALLOWED`; it is not silently redirected. `auto` may select/fail over only among policy-approved routes. Provider selection and secrets remain server-side.

Use one terminal event only. A reconnect with the same `turnId` returns the existing status and resumable events using `Last-Event-ID` or `afterSequence`; it must not rerun a tool. A disconnected consumer does not implicitly cancel the operation.

### Streaming STT and transcript submission

Voice capture and STT run locally by default. The client connects to `WSS /v1/conversations/{conversationId}/turns/{turnId}/live` using authenticated headers (never credentials in the URL), and sends sequenced JSON control/transcript frames. Raw microphone audio is not uploaded by this default contract. A remote STT adapter may receive audio only under an explicit, policy-approved audio-egress choice and a separately versioned media-frame contract.

Client frames:

- `turn.start`: `{audioSessionId, requestId, language, baseContextCursor}`; creates or resumes this exact turn idempotently.
- `transcript.partial`: `{utteranceId, eventSequence, text, confidence?, startedAt, observedAt}`; display-only, replaceable and never eligible for tool calling or model context.
- `transcript.final`: `{utteranceId, eventSequence, text, language, confidence?, startedAt, endedAt}`; exactly one final transcript is accepted per utterance and becomes the immutable user message for the turn.
- `audio.route`: `{inputDeviceId, outputDeviceId, inputFormat, outputFormat, state, reason}`; reports an OS route change while preserving the same session/turn IDs.
- `turn.cancel`: `{reason}`; equivalent to the authenticated cancel endpoint.

The server acknowledges each accepted event sequence, rejects stale/duplicate finals without creating a second turn, and begins context retrieval/model work only after `transcript.final`. Server-to-client events use the event table above; `response.delta` and `audio.delta` are ordered on the same live connection. Each `audio.delta` has metadata followed by a bounded binary frame on the WebSocket and is associated with the envelope's `audioSessionId`, `turnId`, and `utteranceId`. Partial transcripts are not persisted as conversation turns unless a separate, explicit diagnostic-retention policy is enabled.

### Cancellation and approval

- `POST /v1/conversations/{id}/turns/{turnId}:cancel` stops generation and propagates an abort signal to provider, tool orchestration, and speech playback. It cannot undo a committed external side effect; those are separate approved tasks.
- `POST /v1/tool-calls/{toolCallId}:approve` and `:deny` bind approval to exact action, parameters hash, target, expiry, and requesting turn. Any changed parameters require new approval.
- `POST /v1/tasks/{taskId}:cancel` is best-effort; terminal states are immutable and external operations report whether already committed.

### Audio device/session endpoints

- `GET /v1/devices/{clientDeviceId}/audio-capabilities` returns the client's OS-reported available formats and feature flags, not a universal claim about Bluetooth/AirPods.
- `POST /v1/conversations/{conversationId}/audio-sessions` creates an audio session for a client-generated `turnId` before voice capture begins. Request fields: `turnId`, `utteranceId`, `clientDeviceId`, input/output device IDs, input/output sample rates and formats, channel layout, language, initial session/microphone/playback/cancellation states, and `requestId` as an idempotency key.
- Initial states are `created`, microphone `permitted|muted|unavailable`, playback `idle`, cancellation `none`; permission is observed, never granted by this API. The create response is `{audioSessionId, conversationId, turnId, utteranceId, clientDeviceId, state, createdAt, expiresAt, lastSequence}`. `audioSessionId` is server-generated and unique; retries with the same `requestId` return the same ID.
- Lifecycle: `created → capturing → processing → playing → completed`; device loss moves to `recovering`, cancellation to `cancelled`, and unrecoverable failure to `failed`. A route switch updates the existing session. A WebSocket reconnect resumes by `audioSessionId`, `turnId`, and `afterSequence`; it does not create another session/turn. Close on terminal turn, explicit abandonment, or expiry.
- `PATCH /v1/conversations/{conversationId}/audio-sessions/{audioSessionId}` updates route/state on device change or disconnect. It must match the bound `turnId` and authenticated client. It cannot change conversation owner or create/replay a turn.

Device enumeration/selection remains local to the Windows Core Audio/WASAPI adapter or Android audio APIs. The API stores user preference and session observability; it does not pair devices, grant OS permissions, or override default routing. Headset button support is advertised only when surfaced by the OS.

### Offline conversation persistence and synchronization

When the API is unreachable, a client may create a conversation locally with a UUIDv7 `conversationId`; it creates UUIDv7 `turnId` and `requestId` values before accepting each turn. Store pending user and assistant turns in an encrypted, app-private durable journal with `clientDeviceId`, monotonically increasing per-device `clientSequence`, `parentTurnId`/base `contextCursor`, client timestamp, offline provider/model, and explicit `offline`/`completed`/`interrupted` status. Do not execute cloud-only tools offline. Local tools remain subject to their existing authorization boundary.

On reconnect, `POST /v1/sync/conversations` uploads journal entries in client-sequence order. The server deduplicates by conversation/turn/request IDs, assigns canonical server sequence numbers, preserves device order and parent links, and returns per-entry acceptance/conflict status plus the new cursor. Repeating a sync is idempotent; an offline assistant response is imported as the completed result and is not regenerated. Concurrent offline branches from different devices are preserved as separate causal branches and surfaced for resolution; wall-clock timestamps alone do not determine authoritative order. A newly connected device sees offline turns only after sync. Credentials, secrets, and unsynchronized journal content are never sent to an unapproved provider.

Sync response shape: `{syncBatchId, conversationId, accepted:[{turnId, serverSequence, status}], conflicts:[{turnId, parentTurnId, reason}], nextCursor}`. Conflicts preserve original entries and are not silently merged or reordered; a user-visible resolution or branch continuation is required before ambiguous references are treated as shared context.

## Proposed node/task API

Use `/v1/nodes/register`, `/v1/nodes/{id}/heartbeat`, `/v1/nodes/{id}/capabilities`, `/v1/tasks`, `/v1/nodes/{id}/tasks:poll`, `/v1/tasks/{id}/receipts`, and `/v1/tasks/{id}`. **Selected profile:** TLS-protected HTTPS/WebSocket transport plus Ed25519 application signatures for node authentication; do not offer mTLS as an alternative profile. The node registry binds each `nodeId` to an active `keyId` and public key. Enrollment uses an authenticated, expiring one-time challenge; the node signs it with its installation private key. Private keys remain in OS-protected storage.

Key rotation registers a next public key through an authenticated signature by the currently active key. During a bounded overlap, the server accepts only the old or explicitly registered next `keyId`; after acknowledgement, old key is retired. Revocation immediately rejects that key ID. Lost-key recovery requires owner-authorized re-enrollment and does not reuse a revoked key.

For `protocolVersion=2`, canonicalize signed JSON with RFC 8785 JCS, encode UTF-8, and sign the canonical bytes with Ed25519. The server signs each task; task signature binds `taskId`, `requestId`, assigned `nodeId`, capability, action, canonical parameters digest, issue/expiry/deadline, risk/approval binding, nonce, and protocol version. The executing node verifies the server signature and assignment before execution. Its receipt signature binds those same task identifiers and capability/action plus node ID, terminal status, timestamps, result/evidence digest, receipt nonce, and protocol version. The gateway verifies the receipt with the registered node public key, checks nonce/replay and freshness, and confirms assignment before `TaskVerifier` accepts it. Changing task ID, node, action, parameters, or receipt payload invalidates the signature.

Existing HMAC receipts remain supported only by an explicit legacy protocol version during a bounded migration window; never use permissive fallback verification. Retire that version after all deployed agents have migrated and cross-language tests pass.

Task object: `{taskId, requestId, assignedNodeId, capability, action, parameters, riskTier, approvalId?, issuedAt, expiresAt, deadline, nonce, keyId, protocolVersion, signature}`. Receipt: `{taskId, requestId, nodeId, capability, action, status, startedAt, completedAt, result, evidence, nonce, keyId, protocolVersion, signature}`. The verifier checks assignment, freshness, task/receipt binding, signature, nonce/replay, capability result, and terminal transition.

## Compatibility and migration

Initially keep existing `/ai/chat` and fabric endpoints as adapters. Clients migrate behind feature flags. New stream and node APIs must use current `DeviceAuthGuard`/node-auth semantics and correlation IDs. Do not expose provider secrets to clients. **Security follow-up:** `apps/mobile/src/services/api/aiva-client.ts` contains static fallback bearer credentials in source; remove that pattern through a separately planned credential rotation/provisioning change before relying on this API as a production security boundary.
