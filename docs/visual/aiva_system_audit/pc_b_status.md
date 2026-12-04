# PC-B Reality Audit: Runtime Daemons, Desktop Control & Disconnects

**Audit Date:** November 20, 2026  
**Target Node:** PC-B (`BHARATH-PC` / `10.16.177.59`)  
**Operating System:** Windows 11  
**Verdict:** **PARTIALLY OPERATIONAL (VOICE/AUDIO DAEMON ACTIVE; DESKTOP UI OFFLINE; SWARM UNWIRED)**

---

## 1. Executive Summary

PC-B serves as the current operational nucleus of AIVA, hosting the speech transcription, speech synthesis, local LLM inference, and desktop command execution endpoints.

A physical runtime audit shows:
1. **The Kokoro/Whisper Audio Daemon is active and responsive on port 5050** (`python.exe`, PID 5092). It handles PCM audio uploads, Whisper STT transcription, Kokoro TTS audio generation, and basic `/api/remote-exec` requests.
2. **Local Ollama is running and responsive on port 11434** (`ollama.exe`, PID 14068) with `qwen2.5-coder:7b` loaded.
3. **The Electron Desktop Application (`apps/desktop/main.js`) is completely offline.** No Electron process is running on PC-B.
4. **Desktop Automation works for basic process launching and window focus**, verified physically by launching Notepad (`notepad.exe`, PID 36276) via `packages/agent/desktop_controller.py`.
5. **No Swarm Worker or Coordinator is running on PC-B.** The machine does not poll task queues, does not execute agent workflows, and does not synchronize state with PC-A or the cloud.

---

## 2. Process & Port Audit

### A. Active Listening Ports on PC-B

| Port | Bound Address | Process Name | PID | Service / Role | Health / Response |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **5050** | `0.0.0.0:5050` | `python.exe` | 5092 | `kokoro-service.py` (Whisper, Kokoro, REST) | **Active** (HTTP 200 on health probe) |
| **11434** | `127.0.0.1:11434` | `ollama.exe` | 14068 | Ollama Local LLM (`qwen2.5-coder:7b`) | **Active** (Responds to local completion API) |
| **3000** | — | — | — | Web Frontend (`apps/web`) | **Offline** |
| **4000** | — | — | — | Local Backend (`backend/`) | **Offline** (Running remotely on Render) |

---

### B. Process Inspection
```powershell
PS C:\Users\bhara\AIVA> Get-Process -Name electron -ErrorAction SilentlyContinue
# Result: Null (Electron is not running)

PS C:\Users\bhara\AIVA> Get-Process -Name ollama -ErrorAction SilentlyContinue
# Result: PID 14068, 14240 (Active)

PS C:\Users\bhara\AIVA> Get-NetTCPConnection -LocalPort 5050
# Result: Listening on 0.0.0.0:5050, OwningProcess 5092 (python.exe)
```

---

## 3. Desktop Automation Engine Audit (`desktop_controller.py`)

### A. Capabilities & Implementation
`packages/agent/desktop_controller.py` implements desktop control using:
- `subprocess.Popen` / `os.startfile` for application launching.
- `pyautogui` for mouse clicks and keyboard typing.
- `pygetwindow` for window title enumeration and focus restoration.

### B. Physical Verification Test
A live verification call was dispatched to `/api/remote-exec`:
```json
{
  "command": "open notepad",
  "target": "pc-b"
}
```
**Verification Evidence:**
- Process inspection confirmed `notepad.exe` launched with **PID 36276**.
- `pygetwindow` located the window titled `"Untitled - Notepad"`.
- Return status: `SUCCESS`.

### C. Architectural Limitations:
- **No Accessibility Tree or Computer Vision Integration:** The controller does not parse UI hierarchies (UIAutomation / MSAA) or run OmniParser / visual grounding. It relies purely on window titles and blind coordinate clicks.
- **Single-Turn Synchronous Execution:** The controller executes an immediate action and exits. It cannot manage long-running multi-step UI workflows (e.g., navigating complex multi-page software dialogs).

---

## 4. Disconnect From AIVA Swarm

PC-B hosts the `kokoro-service.py` server, but this server has no integration with:
1. `packages/swarm/orchestrator/swarm_engine.py`: Swarm engine is never instantiated by `kokoro-service.py`.
2. `packages/sse/engine.py`: Node scoring and dynamic task distribution are ignored; all local commands execute immediately on PC-B.
3. `backend/` (NestJS): Database records of tasks, audit logs, and agent sessions are not recorded.

**Summary:** PC-B acts as a standalone utility server for audio processing and simple desktop command execution, not as an intelligent swarm coordinator.

---

## 5. Reality Classification

- **Audio Pipeline (Whisper + Kokoro):** **FULLY OPERATIONAL**
- **Local LLM (Ollama):** **FULLY OPERATIONAL**
- **Desktop Automation (Process Launch):** **PARTIALLY OPERATIONAL (Blind execution)**
- **Electron Desktop Interface:** **CODE ONLY (OFFLINE)**
- **Swarm Integration:** **DISCONNECTED**
