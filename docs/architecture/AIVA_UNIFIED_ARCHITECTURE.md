# AIVA Unified Architecture Blueprint

**Status:** Proposed consolidation blueprint; no implementation is authorized by this document.  
**Scope:** Single-owner assistant across PC-A, PC-B, Android, and cloud.  
**Decision labels:** **Existing and verified** means directly present in source (not necessarily live); **Existing but unverified** means implementation/configuration exists without current operational proof; **Proposed** is a target decision; **Blocked by missing information** requires a user or deployment decision.

## Relationship to existing architecture documents

This is the consolidated target architecture. It does not replace or erase [the root architecture specification](../../AIVA_ARCHITECTURE.md), [docs/AIVA_ARCHITECTURE.md](../AIVA_ARCHITECTURE.md), [docs/AIVA_2_ARCHITECTURE.md](../AIVA_2_ARCHITECTURE.md), [the node fabric design](../AIVA_PHASE_3_NODE_FABRIC.md), or the many recovery and validation reports. Those are historical design or evidence documents; conflicting operational claims must be revalidated against implementation and current runtime. The current repository has multiple overlapping implementations described below.

## Executive decisions

1. **Proposed:** NestJS `AIVAService` is the sole user-facing conversation/session authority for PC-A, PC-B, and Android. PC-A and PC-B are both first-class, independent Windows endpoints with chat UI, streaming, voice, history, tools, provider/model selection, and device-local audio settings. Electron's direct local-model path becomes an adapter into the same API; retain offline direct Ollama only as an explicit degraded mode.
2. **Proposed:** Prisma/PostgreSQL is authoritative for conversations, turn history, tasks, device identities, and audit metadata. Redis is an optional cache/lease/ephemeral coordination layer, never the only durable copy.
3. **Proposed:** Make NestJS `ModelRouterService` the only model-selection policy. Ollama remains a provider, but its node is discovered and selected by the fabric instead of assuming it is on the API host.
4. **Proposed:** Consolidate tool discovery and authorization behind one typed backend tool registry. Existing agents and node executors become adapters; execution stays on the node that owns the capability.
5. **Proposed:** Use a replicated/replaceable coordinator with durable dispatch records. PC-B may coordinate while available but must not be required for cloud chat, node identity, or recovery of queued work.
6. **Proposed:** Keep native Android actions in the existing Kotlin executor boundary. Model output can request an action but cannot bypass policy, user consent, allowlists, or receipt verification.

## Responsibility ownership

| Responsibility | Existing implementations and evidence | Authoritative target | Relationship / disposition |
|---|---|---|---|
| Conversation/session | Nest `AIVAService.chat` and `MemoryService`; separate Python `ConversationEngine`; Electron `processUserDirective` | NestJS conversation API | Integrate client adapters; gradually retire parallel user-facing logic after parity. Python conversational package may remain a tested offline adapter, not a second session authority. |
| Conversation history | Prisma message storage in `backend/src/ai/memory/memory.service.ts`; short-term in-memory buffer in `short-term.memory.ts`; Python dialogue buffer | Prisma/PostgreSQL | Keep persistent records; use bounded caches only as reconstructible acceleration. |
| Short-term context | Nest `MemoryOrchestrator`; Python `DialogueContextManager`; desktop app-local context | Server-side conversation context assembler | Integrate one context assembler; preserve platform-specific local context only for offline mode. |
| Long-term memory | Nest `LongTermMemory`; Python `packages/memory/{storage,retrieval,memory_manager}.py` | One typed memory service backed by Postgres; vector index behind adapter | Migrate records with provenance/versioning. Retire duplicate write paths only after export/import and retrieval parity. |
| Semantic memory / RAG | Nest `RAGService` persists JSON vectors; separate Python adaptive memory and retrieval | Nest memory service with a durable Postgres vector-capable store or equivalent approved store | Preserve embedding interfaces; move persistence off ephemeral host disk after data migration. |
| Model routing | Nest `ModelRouterService`; desktop Electron provider logic; Python swarm provider router | Nest `ModelRouterService` policy | Provider adapters stay; client-side routing is degraded/offline fallback only. |
| Tool registry | Nest `backend/src/ai/tools/registry.ts`; agent-local tool lists; Python `packages/tools`; node capability maps | Typed Nest registry with node executors | Integrate adapters and capability metadata; remove duplicated descriptions gradually. |
| Agent orchestration | Nest agent routing and specialist agents; Python `UnifiedAgentRuntime`, swarm engine, and task planner | Nest orchestration API; explicit bounded plans | Python agents can remain worker adapters; no second conversation authority. Retire mocked/duplicate routing only after parity. |
| Device/node registry | Nest `ComputeNodeService`; Python `NodeRegistry` and static `DistributedNodeManager`; Android identity manager; LAN discovery | One durable logical registry/API, with node-local identity keys | Replace hard-coded inventory with authenticated live registration. Python gateway can be an adapter/edge coordinator during migration. |
| Task execution | Nest fabric dispatch; Python `TaskOrchestrator`/PC agents; Kotlin `AndroidTaskExecutor` | Durable task lifecycle service plus native/node executors | Preserve execution boundaries; use versioned protocol and idempotent receipts. |
| Voice orchestration | Android `voice.service.ts`/Kotlin; desktop Whisper/Kokoro; Nest `VoicePipelineService`; Python barge-in | Client audio capture + shared conversation streaming API + client playback state | Nest voice service owns session semantics, not raw device microphone capture. Retire unused state-only or duplicate pipelines after proof. |
| Research/web | Nest `ResearchAgent`, `RAGService`, weather/search tools; Python `research_engine.py`, `browser_tool.py` | Nest research tools with source objects | Port/adapt useful Python tools behind registry; do not represent urllib fetch as interactive browser control. |
| Security/authorization | `DeviceAuthGuard`, NodeSecurityManager, TaskVerifier, Android allowlists/receipt HMAC, tool policies | Common policy contracts with component-specific cryptographic enforcement | Integrate audit identifiers and approval records; preserve each current boundary until replacement is verified. |

## Target topology

```mermaid
flowchart LR
  DA[PC-A Electron endpoint + Audio Device Manager] -->|authenticated HTTPS / SSE| API[NestJS conversation + policy API]
  DB[PC-B Electron endpoint + Audio Device Manager] -->|authenticated HTTPS / SSE| API
  M[React Native / Kotlin Android] -->|authenticated HTTPS / SSE| API
  API --> DB[(PostgreSQL / Prisma: durable source of truth)]
  API -. optional cache / lease .-> R[(Redis / Upstash)]
  API --> MR[ModelRouterService]
  MR --> G[Gemini]
  MR --> O[OpenRouter]
  MR --> F[Capability fabric]
  F --> A[PC-A: endpoint + Ollama / GPU agents]
  F --> B[PC-B: endpoint + coordinator / secondary workers]
  F --> N[Android: approved native actions]
  A <-->|outbound authenticated transport| F
  B <-->|outbound authenticated transport| F
  N <-->|outbound authenticated transport| F
```

This separates the public session API from the local task fabric. All clients establish outbound authenticated sessions or poll over TLS; no inbound port forwarding is required. PC-A and PC-B each run a full Windows endpoint and may also advertise compute/coordination capabilities. PC-B is one available coordinator, not the only owner of task truth. Audio routing stays under each OS; AIVA selects among OS-exposed devices but does not pair Bluetooth devices or bypass OS security.

## Runtime decision rules

- Conversation history/session identity is independent of the node selected for inference.
- Model routing returns provider, model, node, and fallback metadata; it must never silently change privacy classification.
- Tool execution is a separate task with an explicit capability, risk tier, approval state, target, and idempotency key.
- A model provider outage can fail over only to a provider allowed by the request's data policy.
- Every result returned to a user or agent is correlated to conversation, turn, tool/task, node, and audit IDs.
- **Proposed:** Audio session identity, device fields, lifecycle, switching, and reconnect semantics follow the normative [API Contracts](AIVA_API_CONTRACTS.md#audio-devicesession-endpoints); switching a headset or endpoint does not create a new conversation.
- **Proposed:** Interactive voice receives higher scheduler priority than bulk background work; audio-device or node failure does not discard persisted conversation context.
- **Proposed:** Online and offline turn identifiers, server ordering, offline journal synchronization, routing request/approval semantics, audio-session lifecycle, and node task/receipt authentication follow the single normative definitions in [API Contracts](AIVA_API_CONTRACTS.md). This blueprint does not redefine those wire contracts.

## Known constraints and blockers

- **Existing and verified:** `AIController` exposes `/ai/chat` and `/ai/stream`; `/ai/stream` currently sends only the latest user message to `ModelRouterService`, so it bypasses the same history/context-building path as `AIVAService.chat` (`backend/src/ai/ai.controller.ts`).
- **Existing and verified:** mobile `sendChatMessage` calls `/ai/chat`; Android neural speech depends on PC-B and its native code buffers the returned audio before playback (`apps/mobile/src/services/api/aiva-client.ts`, `apps/mobile/android/.../AivaVoiceModule.kt`).
- **Existing and verified:** Python task queues and node registry are in-memory (`packages/swarm/nodes/orchestrator.py`).
- **Existing but unverified:** Gemini/OpenRouter, Render, Supabase, and Upstash live configuration and service health.
- **Blocked by missing information:** whether the deployment uses one or both node registries today, authoritative device identity provisioning, current database/vector extensions, retention requirements, and exact privacy rules for cloud routing.
- **Existing but unverified:** Both physical Windows installations expose complete desktop chat and voice features. Source proves Electron and desktop speech-service code, not installation parity or physical Bluetooth/AirPods behavior.
- **Blocked by missing information:** Windows audio backend/library and device identifiers, AirPods codec/control behavior per Windows adapter, Android route behavior, headset-button exposure, and per-device mic permission/mute presentation.

## Non-goals

This blueprint does not authorize code changes, database migration, node enrollment, deployment, APK builds, permission expansion, or Recovery 08.3.5.
