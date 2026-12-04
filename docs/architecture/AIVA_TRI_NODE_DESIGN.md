# AIVA Tri-Node Design

**Target:** PC-A and PC-B are both independent Windows AIVA conversational endpoints and optional compute/coordination nodes; Android is an independent mobile conversational/action endpoint; cloud provides shared session and approved provider services. PC-B is optional for user chat and recoverable task execution. **Proposed decision:** endpoint role and worker role are separate capability sets.

## Current evidence versus target

| Concern | Current repository evidence | Target decision |
|---|---|---|
| Product endpoint role | Electron app and local speech service code exist, but no evidence establishes complete PC-A/PC-B install parity or physical voice operation on both. | PC-A and PC-B each have full chat/voice/history/tools/settings, can run without the other, and may also advertise their hardware capabilities. |
| Identity | Android has an installation identity manager; Python node protocol has `NodeIdentity`; `DistributedNodeManager` has hard-coded identities and hardware values. | Per-installation asymmetric node key protected by OS keystore/DPAPI; stable logical ID plus rotatable key ID; server-issued enrollment challenge. Never use default sample IDs/tokens as trust evidence. |
| Registration | Nest `ComputeNodeService` API and Python gateway registration coexist. | One durable registry API; other services adapt to it. Registration reports platform, version, endpoint mode, key ID, and signed capability manifest. |
| Capability advertisement | Node capabilities appear as lists, including inaccurate defaults. | Signed, live, TTL-bound declarations with capability ID/version, parameters schema, risk tier, resource needs, locality constraints, and executable adapter version. |
| Heartbeat/telemetry | Python registry marks nodes stale after 30 seconds; orchestrator probes on a loop; additional Nest heartbeat APIs exist. | Heartbeat includes monotonic sequence, timestamp, queue depth, CPU/RAM/GPU and thermal/power state where supported. Treat absent telemetry as unknown, never fabricated zero/load. |
| Transport | Python Android route uses authenticated outbound poll/receipt; PC agent route may use HTTP to node. Nest fabric and LAN discovery also exist. | Prefer outbound TLS websocket/long poll for all nodes; task receipt acknowledgements are explicit and resumable. LAN direct paths are opportunistic encrypted links, not required paths. |
| Queue/recovery | Python queues and pending receipts are in-memory. | Persist task state and outbox/inbox in PostgreSQL; Redis can lease/notify but is not sole truth. Deduplicate by task/request ID. Reconcile on node reconnect. |
| Peer-to-peer | No authoritative direct peer mesh established by inspected paths. | Peers discover through signed registry leases; optional direct QUIC/TLS connection where LAN allows, with cloud relay fallback. Devices never trust an unsigned discovery packet. |

## Node roles

### PC-A — primary local inference and intensive workloads

Run a complete Windows AIVA endpoint: chat, streamed responses, voice input/output, wake word where supported, follow-up, barge-in, stop/cancel, shared history/memory, tools, provider/model selection, and per-PC audio settings. Independently advertise actual CPU model, GPU model/VRAM, driver, Ollama endpoint/model list, available RAM, current load, and thermal/power condition. Serve models through a node agent bound to localhost or authenticated outbound tunnel; do not expose Ollama's unauthenticated API directly to LAN. Coding, vision, simulation, and large inference are separate capabilities with scoped workspaces and explicit resource budgets. **Existing but unverified:** desktop local Ollama provider and standalone PC-A agent. **Blocked by missing information:** current GPU driver, models installed, and physical audio/headset behavior.

### PC-B — coordination and secondary compute

Run the same complete Windows AIVA endpoint as PC-A, including chat, streaming, voice, wake word where supported, follow-up, interruption, shared history, tools, model/provider selection, and PC-specific audio settings. It may also host gateway adapters and low-cost CPU/speech tasks, but cannot be the sole durable queue or registry. It may be offline without interrupting cloud chat or invalidating tasks already persisted in PostgreSQL. **Existing and verified in source:** Python gateway/orchestrator and desktop voice code. **Existing but unverified:** full independent endpoint parity, current gateway availability, and built-in/Bluetooth/AirPods audio. The node manager's default GPU/CPU inventory is not valid observed telemetry.

### Android — independent mobile interaction and controlled actions

Use cloud chat directly when internet is available. When internet is unavailable, keep wake-word, local recognition where device service supports it, local TTS, and strictly local safe features. Android initiates all cloud/LAN connections outbound. Preserve Kotlin `AndroidTaskExecutor`, its risk tiers, allowlists, permission checks, task assignment validation, and signed receipts. A cloud/model response is never itself authorization to execute a device action.

### Audio routes on all endpoints

Each PC and Android installation owns an Audio Device Manager backed by its OS APIs. The manager enumerates devices, independently selects input/output, observes route changes, recovers from disconnection, exposes permission/mute/connection state, and preserves session IDs through device switching. It does not pair Bluetooth devices. AirPods support is validated separately on PC-A, PC-B, and Android because codec, microphone quality, and controls differ by OS and adapter.

## Scheduling and failover

1. Filter nodes by exact capability/version, authorization, online lease, privacy zone, and required approval.
2. Reject nodes with stale telemetry or incompatible model/tool versions.
3. Score remaining nodes by deadline/latency, queue depth, CPU/GPU memory, power/thermal limits, cost, and locality. Model inference, tool execution, and interactive voice have different latency classes.
4. Persist selected node and reason. Retry only idempotent work; on node loss, mark attempt `uncertain` until receipt reconciliation or safe retry policy permits a new attempt.
5. Fail over inference to approved providers only. Never route private task payload to cloud solely because local capacity is unavailable.
6. Cache only reconstructible session context on nodes. PostgreSQL owns task and conversation state.

## Security model

- The authoritative node-authentication profile, enrollment, Ed25519 key rotation/revocation, canonical signed payloads, task/receipt binding, replay checks, and explicit legacy-HMAC migration rules are defined in [API Contracts: Node authentication and task binding](AIVA_API_CONTRACTS.md#proposed-nodetask-api). This section does not introduce a second authentication profile.
- Node agents expose only registered capabilities. No arbitrary shell or filesystem endpoint is added by this architecture.
- Separate capability authorization from user approval. Record policy decision, approver, parameters hash, and outcome.
- Audit redacts secrets and sensitive result fields; telemetry has retention limits.

## Failure behavior

| Failure | Expected behavior |
|---|---|
| PC-A offline | PC-B remains a complete conversational endpoint; cloud chat and non-PC-A tools work; PC-A GPU/model tasks queue, use approved secondary/cloud route, or fail explicitly. |
| PC-B offline | PC-A remains a complete conversational endpoint; ordinary cloud chat and PC-A outbound link continue; task registry/queue stays durable and recoverable. Android may connect to another coordinator endpoint. |
| Both PCs offline | Android uses cloud AI if internet works; local wake/STT/TTS and safe mobile actions remain bounded. No PC desktop actions. |
| Android offline | PC nodes and desktop chat continue; no mobile action/voice session. Pending mobile tasks expire or wait according to explicit TTL. |
| Cloud AI unavailable | PC-A/PC-B Ollama can serve local inference if reachable and allowed; Android may use discovered LAN model, otherwise local-only voice affordances and transparent error. |
| Ollama unavailable | Approved cloud providers may serve inference; local-only requests return unavailable. |
| Redis unavailable | PostgreSQL-backed conversation/task operations continue; notification/lease operations degrade to polling. |
| Network interruption | Client reconnects with conversation cursor and turn ID; task retry obeys idempotency and expiry. |
| Concurrent workloads | Durable scheduler leases work, enforces per-node capacity/fairness, and records queue position. |

Interactive conversation, streaming STT/TTS, and barge-in receive higher latency priority than bulk coding/vision/background jobs. The scheduler reserves bounded capacity for active voice and preempts only work explicitly marked preemptible. Audio-device changes are local endpoint events, not node failover; node failover preserves conversation/turn IDs.

## Rollout prerequisites

Inventory current Nest and Python fabric deployments, resolve which is live authority, prove node key provisioning, validate model access from PC-A, and define cloud data policy. These are **Blocked by missing information** until deployment access and owner decisions are available.
