# AIVA SYSTEM-LEVEL FAILURE AUDIT — SYSTEM ARCHITECTURE
**Audit Phase**: Recovery 03 — System-Level Failure Audit  
**Target Root**: `c:\Users\bhara\AIVA`  
**Execution Node**: PC-B Workstation (`10.16.177.59:5050`) & Android Device (`Vivo iQOO Neo 10 / I2405`, `10.16.177.243:5555`)  
**Status**: COMPLETE PHYSICAL AUDIT  

---

## 1. Executive Summary & Objective

This document establishes the verified, unvarnished system architecture of the AIVA multi-device personal assistant platform. Over six months of development across Phases 1 through 4, multiple overlapping abstraction layers, fallback routes, mock fallbacks, and conflicting intent routing mechanisms were introduced.

This architectural audit inspects **27 distinct subsystems**, mapping their physical source locations, operational connectivity, real vs. mocked status, and architectural conflicts.

```mermaid
flowchart TD
    subgraph Mobile ["Mobile Client (Android Vivo iQOO Neo 10)"]
        A[Microphone Hardware] -->|AudioRecord 16kHz| B[AivaWakeWordForegroundService]
        B -->|Hotword 'Hey Aiva'| C[AivaVoiceModule Native Bridge]
        C -->|Device Event 'onAivaWake'| D[React Native UI: index.tsx]
        D -->|Text / Intent| E[remote-exec.service.ts]
        D -->|Local Action| C
        A -->|Speech Input| F[Google SpeechRecognizer / SODA]
        F -->|Partial & Final Transcripts| D
    end

    subgraph Fabric ["Node Fabric & Routing"]
        E -->|HTTP POST /api/remote-exec| G[Desktop Kokoro Daemon (PC-B:5050)]
        D -->|Fallback / Parallel| H[Cloud AI Engine / Gemini API]
    end

    subgraph PC_B ["Workstation Node (PC-B: Windows 11)"]
        G -->|Security Gateway / Regex Check| I[DesktopComputerController]
        I -->|Subprocess Launch| J[Local Windows Desktop Apps]
        G -->|Dialogue Utterance| K[ConversationEngine (Python)]
        K -->|Memory Retrieval / Sync| L[SQLite & Vector Memory]
        G -->|Kokoro TTS Pipeline| M[Synthesized Audio WAV]
        I -->|WinRM Remote Execution| N[Compute Node PC-A: Windows 11]
    end
```

---

## 2. 27-Subsystem Architectural Inventory & Operational Status

| # | Subsystem | Physical Location | Implementation Type | Operational Status | Verified Failure / Architectural Disconnect |
|---|---|---|---|---|---|
| 1 | **Wake-Word Foreground Service** | `apps/mobile/android/.../AivaWakeWordForegroundService.kt` | Native Android Service | **DEGRADED** | Locks `AudioRecord(16000Hz, MONO)`. Contends with STT; un-debounced triggers cause duplicate activations. |
| 2 | **Audio Session Manager** | `apps/mobile/android/.../AivaVoiceModule.kt` | Native Module / AudioManager | **DEGRADED** | `abandonAudioFocusRequest` not invoked synchronously before STT starts, causing recognition cancellations. |
| 3 | **Speech-to-Text (STT)** | `apps/mobile/android/.../AivaVoiceModule.kt` (`Google SpeechRecognizer`) | Native OS Service (`SODA` / Cloud) | **FRAGILE** | Throws `CANCELLED` (Code 8) or `NO_SPEECH_DETECTED` (Code 7) if background noise or mic handover takes >1.2s. |
| 4 | **Text-to-Speech Engine** | `apps/desktop/kokoro-service.py` & Native Android TTS fallback | Hybrid (Local PyTorch Kokoro + Native TTS) | **FUNCTIONAL** | Kokoro generates pristine 24kHz audio on PC-B; Android native TTS acts as low-latency mobile fallback. |
| 5 | **React Native Orchestrator** | `apps/mobile/app/index.tsx` | React Native (Expo) | **CRITICAL BUG** | Hardcoded logic ignores remote target nodes, always attempts Android local app launch first, routes unrecognized strings to Chrome. |
| 6 | **Voice Command Parser** | `packages/shared/types/src/aiva-engine.ts` | TypeScript Rule-Engine | **CRITICAL BUG** | Hardcoded regex `text.includes('close')` intercepts ALL close commands (e.g. "close chrome on PC") and converts to `DISMISS_UI`. |
| 7 | **Remote Execution Service** | `apps/mobile/src/services/remote/remote-exec.service.ts` | TypeScript HTTP Client | **DEFECTIVE ROUTING** | Accurately extracts `targetNode: 'PC-B'`, but `index.tsx` bypasses this field during user command processing. |
| 8 | **LAN Node Discovery** | `apps/mobile/src/services/remote/fabric-discovery.ts` | TypeScript Ping/Probe | **LATENCY BOTTLENECK** | Sequentially probes hardcoded IPs (`10.16.177.59`, `10.84.73.59`). If packet drops, 2.5s timeout stalls the conversational turn. |
| 9 | **Desktop Kokoro API Daemon** | `apps/desktop/kokoro-service.py` | Python FastAPI / Uvicorn | **OPERATIONAL** | Runs on port 5050; exposes `/api/tts`, `/api/remote-exec`, `/api/fabric/node-info`. |
| 10 | **Desktop Computer Controller** | `apps/desktop/kokoro-service.py` (`DesktopComputerController`) | Python Subprocess Controller | **OPERATIONAL** | Successfully launches Windows apps (Calculator, Notepad, Chrome, VS Code) via `subprocess.Popen`. |
| 11 | **Security Gateway Gatekeeper** | `apps/desktop/kokoro-service.py` (`enforce_security_gate`) | Python Regex / Keyword Gate | **OVER-BLOCKING** | Blocks any payload containing `command` without a strict whitelist, rejecting valid shell and PowerShell requests with HTTP 403. |
| 12 | **PC-A WinRM Connector** | `packages/swarm/nodes/winrm_client.py` | Python WinRM Client | **DISCONNECTED** | PC-A is physically online (`10.16.177.194`), but health check uses a failing probe query, falsely marking it offline. |
| 13 | **Conversation Engine** | `packages/conversational/engine/conversation_engine.py` | Python Dialogue Pipeline | **BYPASSED** | Multi-turn memory and dialogue state exist, but mobile client frequently routes directly to Gemini cloud API, bypassing local engine. |
| 14 | **Intent Classifier** | `packages/conversational/core/intent_classifier.py` | Python Zero-Shot / Heuristic | **FUNCTIONAL** | Robust intent categorizer, but never invoked by mobile client which uses client-side regex in `aiva-engine.ts`. |
| 15 | **Barge-In Detector** | `packages/conversational/audio/barge_in.py` | Python VAD / RMS Energy | **DISCONNECTED** | Mobile client has its own local VAD and does not stream incoming mic audio to PC-B's barge-in processor. |
| 16 | **Contextual Sheet UI** | `apps/mobile/src/components/contextual-sheet.tsx` | React Native Component | **OPERATIONAL** | Displays action cards, fabric nodes, and status logs cleanly. |
| 17 | **Avatar Visual Face** | `apps/mobile/src/components/aiva-mobile-face.tsx` | React Native Skia / SVG | **OPERATIONAL** | Expressive eye animations, listening rings, and stateful avatar emotions operate correctly. |
| 18 | **Lip-Sync Subsystem** | `apps/mobile/src/services/voice/voice.service.ts` | Native TTS Audio Amplitude | **OPERATIONAL** | Calculates phoneme/amplitude envelopes during speech playback and drives mouth morphing. |
| 19 | **Hands-Free Vision Lens** | `apps/mobile/src/components/aiva-vision-lens-overlay.tsx` | CameraX + React Native | **INACTIVE STANDBY** | Available for vision queries, but not attached to the primary voice interaction loop. |
| 20 | **Persistent Memory Manager** | `packages/memory/memory_manager.py` | Python SQLite + Chroma/FAISS | **OPERATIONAL** | Stores session checkpoints and user entities in `backend/data/memory/`. |
| 21 | **Adaptive Context Assembler**| `packages/memory/context_assembler.py` | Python Dynamic Prompting | **FUNCTIONAL** | Assembles short-term dialogue and long-term user facts into LLM context window. |
| 22 | **Swarm Orchestrator** | `packages/swarm/orchestrator/swarm_engine.py` | Python Async Task Planner | **STANDALONE** | Executes multi-node swarms during batch test suites, but unused during interactive mobile voice turns. |
| 23 | **Truthfulness Verifier** | `packages/swarm/lifecycle/truthfulness_engine.py` | Python Evidence Checker | **STANDALONE** | Validates tool output claims; not integrated into single-shot conversational replies. |
| 24 | **Browser Computer Use Tool** | `packages/tools/desktop_tool.py` | Python Playwright / Automation | **OPERATIONAL** | Capable of browser manipulation, but never invoked from voice intent router. |
| 25 | **Code Execution Tool** | `packages/tools/code_engine.py` | Python Sandboxed Subprocess | **OPERATIONAL** | Tested in Phase 2; accessible via direct API calls. |
| 26 | **Document Engine** | `packages/tools/document_engine.py` | Python PDF/DOCX Parser | **OPERATIONAL** | Handles file indexing and document extraction. |
| 27 | **Fabric Health Monitor** | `apps/mobile/src/services/remote/fabric-health.ts` | TypeScript Periodic Heartbeat | **FLAWED** | Polls PC-B at 10s intervals. Drops state to "Offline" upon single packet timeout, causing UI flicker. |

---

## 3. Critical Architectural Conflicts Identified

1. **Dual Intent Engine Contradiction**:
   - Engine A (`packages/conversational/core/intent_classifier.py`): Sophisticated 12-class contextual semantic classifier with slot extraction.
   - Engine B (`packages/shared/types/src/aiva-engine.ts`): 50 lines of rudimentary string pattern matches (`text.includes('open')`, `text.includes('close')`).
   - **Conflict**: The mobile client invokes **Engine B exclusively**. As a result, subtle conversational commands are butchered by primitive string searches before any AI ever sees them.

2. **Android Local Hijacking of Cross-Node Commands**:
   - `remote-exec.service.ts` has a complete target node dispatch map (`chrome` -> `PC-B`, `calc` -> `PC-B`, etc.).
   - `index.tsx` line 492 intercepts the launch request, ignores `launchCmd.targetNode`, and executes `aivaVoiceService.launchApp(targetAppName)` directly on the phone.
   - When the phone searches for "chrome" or "browser", Android Package Manager finds `com.android.chrome` and opens it locally on the mobile phone, completely aborting remote execution on PC-B.

3. **Wake-Word Service vs. STT Microphone Contention**:
   - Both the native Kotlin foreground service (`AivaWakeWordForegroundService`) and Android's Google SpeechRecognizer service require access to the primary microphone audio stream.
   - Without an atomic, thread-safe handover protocol with mandatory stabilization delay, starting STT immediately after wake detection triggers an audio stream collision, leading to silent recognition aborts.
