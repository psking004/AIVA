# AIVA and PyGPT Architecture Comparison

**Assessment date:** 2026-12-01  
**External repository:** `https://github.com/szczyglis-dev/py-gpt`  
**Observed upstream master HEAD:** `a6766d0b2b7e839c2501f68575c1f00d7cfe012f` (read-only `git ls-remote`; source tree and selected files inspected at that snapshot).  
**License:** MIT, as declared by the repository. No code was copied or merged.

## Scope and evidence

This is a source architecture comparison, not a PyGPT build, runtime evaluation, or performance benchmark. The review inspected the PyGPT repository tree and source in its desktop chat stream controller, LLM provider base, Agents v2 runtime/contracts, audio capture, indexing controller, and model controller. It also reviewed repository package/build/test configuration. Links below pin source at the observed commit where possible.

## PyGPT architecture observations

| Concern | Source reviewed | Pattern observed | AIVA relevance |
|---|---|---|---|
| Desktop/conversation flow | [`controller/chat/stream.py`](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/controller/chat/stream.py), `controller/chat/chat.py`, `controller/chat/response.py` | Desktop controller separates streaming append/continuation, response lifecycle and view integration rather than putting the whole interaction into a single UI event handler. This is a within-one-desktop-app architecture, not a distributed chat protocol. | Adapt lifecycle separation and streaming event ownership; do not transplant controller code into Electron/NestJS. |
| Provider abstraction | [`provider/llms/base.py`](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/provider/llms/base.py), `controller/model/model.py`, `provider/api/*` | LLM wrappers share a base provider interface and model/config records while distinct APIs implement provider behavior. The base supports provider initialization/config and separate completion paths. | **Architecture worth adapting:** one typed provider interface behind AIVA's authoritative model router. AIVA currently routes independently in NestJS, Electron and Python swarm code. |
| Agents/orchestration | [`core/agents_v2/runtime.py`](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/core/agents_v2/runtime.py), [`core/agents_v2/contracts.py`](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/core/agents_v2/contracts.py), `core/agents_v2/execution/*`, `core/agents_v2/workers.py` | A versioned v2 agent runtime is organized behind explicit runtime input/output contracts and execution stages. The source tree also retains older/custom agent implementations. | Adapt explicit input/output contracts and isolate legacy versions. Do not import the existence of multiple modes as a reason to keep AIVA's duplicate Python/NestJS/desktop authorities. |
| Plugins and tools | `controller/plugins/*`, `core/agents_v2/tool_bridge.py`, `core/agents_v2/toolset.py`, `provider/plugins/*` and add-on examples | Plugin registration and tool exposure are mediated by application registries and per-mode configuration; extensibility is broad and can expose powerful local operations. | Adapt a single capability registry and explicit allow/approval policy. Do not adopt broad filesystem/command plugin reach into unattended AIVA nodes. |
| Memory/RAG | `controller/idx/indexer.py`, `controller/ctx/*`, `core/agents_v2/memory.py`, `core/agents_v2/context.py`, `core/agents/session_memory.py` | Chat context, session memory and index/RAG retrieval are separate concerns connected through controllers and agent context. The application offers multiple memory/index modes. | Adapt separation between conversation transcript, session context and retrieval index; AIVA still needs one durable owner and one synchronization contract. |
| Audio | [`core/audio/capture.py`](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/core/audio/capture.py), `core/audio/backend/*`, `core/audio/whisper.py`, `core/audio/output.py` | Capture, backend selection, playback and Whisper integration are distinct modules. The source tree has multiple audio backends and routes. | Adapt interface boundaries and lifecycle isolation. PyGPT's single desktop audio process does not solve AIVA's two-PC/mobile audio-device ownership or cross-device continuity. |
| Configuration/persistence | `pygpt_net/config.py`, `controller/config/*`, `controller/profiles/*`, `controller/model/*`, `controller/db/*` | User-facing configuration, model/profile selection and persistence have dedicated controllers. | Adapt typed configuration and profile ownership; AIVA must not let UI/provider settings override backend policy. |
| Packaging/testing | `pyproject.toml`, `.github/workflows/tests.yml`, `bin/build*.bat`, `bin/build*.sh`, `tests/**` | A Python/PySide desktop application carries its own dependency, CI test and platform packaging pipeline. The repository has a substantial test tree. | Use as a review pattern for stable unit/integration/packaging gates. Presence of CI/test definitions is not proof this report ran them or that they pass. |

## Classification of patterns

### A. Reusable implementation

No implementation is recommended for direct reuse during this assessment. Reuse would require a separate license/attribution review, dependency compatibility review and security review. The repository declares MIT; if code is ever copied, retain license notices and attribution and document the exact files/commit. No files were copied.

### B. Architecture worth adapting

1. A provider interface with provider-specific wrappers behind one router.
2. Explicit runtime input/output contracts for agent execution.
3. Separate context assembly, session memory, retrieval/indexing and transcript persistence contracts.
4. Isolated capture, STT, playback and audio backend interfaces with centralized lifecycle ownership.
5. Registry-mediated plugins/tools with mode-specific exposure and explicit security settings.
6. A dedicated CI/test and packaging pipeline, separated from claims of physical acceptance.

### C. Conceptual reference only

- A mature, feature-rich desktop workbench integrating chat, voice, tools, RAG, plugins and agent workflows.
- User-selectable model/profile and extension ecosystems.
- Workflow/event monitoring for agent runs.

These are product concepts. They do not establish fit for AIVA's multi-device identity, offline synchronization, PC-A/PC-B independence, remote task authentication or mobile foreground-service constraints.

### D. Not suitable for AIVA as a direct replacement

- Replacing Electron/React and Android with PyGPT's PySide6 single-desktop UI.
- Treating PyGPT's local plugin/command security controls as a substitute for AIVA's device task authorization, server-side approvals, replay protection or audit.
- Copying its conversation/session persistence into AIVA alongside Prisma and Python JSON memory.
- Adopting its multiple agent modes as justification for AIVA's existing duplicated conversation and orchestration runtimes.

## Comparative assessment

| Capability | AIVA working tree | PyGPT source architecture | Decision |
|---|---|---|---|
| Multi-endpoint apps | Electron desktop + Expo/Android clients | Cross-platform single desktop app | Keep AIVA clients; no wholesale desktop replacement. |
| Conversation authority | NestJS, Python conversation engine and desktop direct routing overlap | Desktop-integrated chat controller/runtime | AIVA needs one API contract and one logical conversation owner. |
| Provider routing | NestJS router plus desktop and Python routers | Provider abstractions registered behind PyGPT model selection | Adapt one provider abstraction; retain AIVA policy/quota enforcement. |
| Agent runtime | NestJS agents plus Python agent/swarm runtime plus desktop actions | Current Agents v2 plus legacy/custom modes | Consolidate AIVA's runtimes before adding agent features. |
| Memory | Prisma, in-memory Nest layers, Python JSON memory/sync, client buffers | Chat/session context plus indexed RAG/memory | Adapt boundaries; select one durable AIVA owner. |
| Voice | Multiple desktop/Android capture/STT/TTS paths and backend nominal pipeline | One desktop modular capture/audio subsystem | Reuse only lifecycle abstractions conceptually; physical multi-device tests remain AIVA-specific. |
| Distributed identity/tasks | AIVA-specific registries, queues and receipt security | Not the same tri-node protocol | PyGPT is not a drop-in node fabric. |

## Recommendation

**Continue consolidating AIVA's existing architecture.** Use PyGPT as a source-level design reference for provider abstraction, contract-based agent execution, modular audio boundaries, context/RAG separation, and test/packaging discipline. Do not replace the Windows Electron client or copy the desktop application wholesale. The highest-value work is resolving AIVA's competing authorities and security defects, not adding another application framework.

### Primary upstream references

- [PyGPT upstream repository](https://github.com/szczyglis-dev/py-gpt/tree/a6766d0b2b7e839c2501f68575c1f00d7cfe012f)
- [PyGPT MIT license](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/LICENSE)
- [Provider base](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/provider/llms/base.py)
- [Chat stream controller](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/controller/chat/stream.py)
- [Agents v2 runtime](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/core/agents_v2/runtime.py)
- [Audio capture](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/core/audio/capture.py)
- [Indexer controller](https://github.com/szczyglis-dev/py-gpt/blob/a6766d0b2b7e839c2501f68575c1f00d7cfe012f/src/pygpt_net/controller/idx/indexer.py)
