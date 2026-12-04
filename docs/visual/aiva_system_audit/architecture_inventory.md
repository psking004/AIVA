# AIVA Architecture Inventory & Component Status

**Audit Date:** November 20, 2026  
**Auditor:** Antigravity System Forensics  
**Audit Mode:** Read-Only Forensic Audit (Zero Code/Config Modifications)

---

## 1. Executive Taxonomy

To eliminate ambiguity between aspirational documentation, simulated test scripts, and physical execution reality, this audit classifies every AIVA component under five strict operational categories:

- **Fully Operational**: Component is installed, running as an active process/service, actively handling real traffic, and delivering verified physical output.
- **Partially Operational**: Component executes partially or in isolation, but suffers from broken upstream/downstream integrations, degraded capabilities, or unverified output.
- **Broken**: Component exists in code and configuration, but fails upon physical execution due to network transport, authentication, runtime crashes, or misconfiguration.
- **Mocked / Simulated**: Component returns static hardcoded strings, pre-canned templates, or simulated test results rather than performing dynamic autonomous computation or agentic tool use.
- **Code Only / Unwired**: Component exists as source code in the repository, but has no active runtime process, no entry point wired into the user execution path, or is completely unreferenced by the live system.

---

## 2. Comprehensive Component Matrix

| Component | Source Files / Repository Location | Entry Point / Protocol | Active Runtime Process | Operational Status | Forensic Evidence & Verification |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Swarm Orchestrator** | `packages/swarm/orchestrator/swarm_engine.py` | Python CLI / API | None (Not running as a background service) | **Mocked / Simulated** | Script executes procedural `elif` blocks calling `packages/tools/task_generators.py` hardcoded strings. |
| **Strategic Systems Engine (SSE)** | `packages/sse/engine.py`, `packages/sse/` | Python library | None | **Code Only / Mocked** | Contains mathematical utility functions (scoring, node latency calculations), but produces hardcoded route decisions without dynamic system probing. |
| **14 Specialist Agents** | `packages/swarm/orchestrator/swarm_engine.py`, `packages/swarm/agents/` | Internal function calls | None (No independent worker processes) | **Mocked / Simulated** | All 14 agents (`agent_coder`, `agent_researcher`, etc.) are procedural functions that emit static markdown templates or fake test counts (`tests_passed: 12`). |
| **Task Verification Engine** | `packages/swarm/orchestrator/swarm_engine.py` (`_verify_execution`) | Internal function | None | **Mocked / Simulated** | Asserts whether an output file exists or returns a static string without verifying semantic correctness or physical execution. |
| **PC-A Compute Node** | Physical Node (`10.16.177.194` / `psking004`) | WinRM (5985), SMB (445), Ollama (11434) | Node is UP (Ping 6ms) | **Broken** | WinRM fails with `ServerNotTrusted` (`PSSessionStateBroken`). SMB share `AIVA_Workspace` does not exist. Ollama port 11434 is CLOSED. Execution calls fail silently. |
| **PC-B Desktop Controller** | `packages/agent/desktop_controller.py` | Python / REST (Port 5050) | In-process in `kokoro-service.py` | **Partially Operational** | Capable of launching local processes (verified: launched Notepad PID 36276) and basic window manipulation via `pyautogui`, but completely uncoupled from Swarm. |
| **PC-B Electron App** | `apps/desktop/main.js` | Electron Main / Renderer | **NOT RUNNING** | **Code Only** | `Get-Process electron` returned no running processes on PC-B. Desktop UI is completely offline. |
| **PC-B Voice / STT / TTS Daemon** | `C:\Users\bhara\AIVA\kokoro-service.py` | HTTP REST (Port 5050) | `python.exe` (PID 5092) | **Partially Operational** | Actively handles Whisper STT, Kokoro TTS, and `/api/remote-exec`. However, downstream execution to PC-A is fired into a blind `subprocess.Popen` with zero return code checks. |
| **PC-B Local LLM (Ollama)** | Port 11434 (`localhost:11434`) | HTTP REST | `ollama.exe` (PID 14068) | **Fully Operational** | `qwen2.5-coder:7b` is loaded and responds locally on PC-B. |
| **Browser Control Engine** | `packages/agent/browser_controller.py`, `packages/tools/browser_tool.py` | Python module | None | **Broken / Mocked** | Claims browser automation, but uses `urllib.request.urlopen()` and regex parsing. Cannot execute JavaScript, handle SPAs, or control real browser windows. |
| **Android Voice Front-End** | `apps/mobile/android/app/src/main/java/.../AivaVoiceModule.kt` | Native Kotlin / JNI | Foreground Android App | **Partially Operational** | Captures 16kHz PCM audio via `AudioRecord`, uploads to PC-B Whisper port 5050, and triggers VAD. Native Android SpeechRecognizer fails with code 7 (ERROR_NO_MATCH). |
| **Android Intent Router** | `apps/mobile/app/index.tsx`, `services/remoteExecService.ts` | React Native / TypeScript | Foreground Android App | **Partially Operational** | Directs application launches locally via Android Package Manager, or sends PC commands directly to PC-B port 5050 via REST, completely bypassing Swarm and backend. |
| **Cloud Backend (NestJS)** | `backend/src/main.ts`, deployed on Render (`https://aiva-yitg.onrender.com`) | HTTPS / REST / WS | Cloud Container | **Partially Operational** | Render `/health` reports `db: up`, `cache: up`, `openrouter: available`. However, neither the mobile app nor the PC-B daemon routes live voice interactions through it. |
| **Shared Memory / State** | `packages/memory/` | SQLite / In-memory | None | **Code Only** | In-memory message history resets upon restart; cross-device state is not synchronized across PC-A, PC-B, and Android. |

---

## 3. Disconnects & Architectural Fractures

The forensic inventory proves that AIVA does not operate as a single unified distributed system. Instead, the project is fractured into three completely disconnected silos:

```
[ Android Device (Vivo) ]
      │ (Audio Upload / Direct REST Execution)
      ▼
[ PC-B Daemon (Port 5050) ] ────(Failed WinRM)────x [ PC-A (10.16.177.194) ]
      │ (Local Subprocess / Ollama)
      ▼
[ Local Desktop Apps ]

─────────────────────────────────────────────────────────────
[ ISOLATED / UNCONNECTED ARCHITECTURAL ARTIFACTS ]
• Swarm Engine & 14 Specialist Agents (Static Template Generators)
• Strategic Systems Engine (SSE) (Offline Scoring Functions)
• Cloud Backend on Render (Healthy, but bypassed by voice flow)
• Electron Desktop App (Unlaunched, offline)
• Browser Control Tool (Static HTTP scraper, no DOM / JS execution)
─────────────────────────────────────────────────────────────
```

1. **Android & PC-B form a 2-node point-to-point remote control loop**:
   The mobile app talks directly to `http://10.16.177.59:5050/api/remote-exec`. It does not send tasks to the Swarm, does not consult the SSE, and does not synchronize with the NestJS backend.
2. **The Swarm exists only as an isolated Python script suite**:
   `swarm_engine.py` is invoked ad-hoc for generating synthetic reports. It has no live socket listeners, no task queues, and no connection to the mobile or desktop frontends.
3. **PC-A is completely isolated due to broken WinRM transport**:
   Although PC-A is powered on and connected to the local Wi-Fi, zero execution commands succeed because WinRM authentication fails immediately on invocation.
