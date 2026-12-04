# AIVA Architectural Recovery Roadmap: From Simulated Demos to Distributed Reality

**Audit Date:** November 20, 2026  
**Auditor:** Antigravity System Forensics  
**Strategic Focus:** Systematic elimination of mocked layers, transport failures, and architectural fractures.

---

## 1. The 5 Core Architectural Blockers

Based on forensic auditing of source code, physical network routes, active ports, and execution runtimes, AIVA cannot achieve distributed autonomous capability until the following five blockers are resolved:

```
[ BLOCKER 1: MOCKED SWARM ] ──> 14 "agents" are procedural elif blocks returning static strings.
[ BLOCKER 2: BROKEN PC-A ]  ──> WinRM ServerNotTrusted, missing SMB, closed Ollama, silent failure.
[ BLOCKER 3: FAKE BROWSER ] ──> urllib.request + regex scraper cannot execute JavaScript or use web apps.
[ BLOCKER 4: POINT-TO-POINT]──> Android bypasses Swarm/Cloud; talks only to PC-B port 5050.
[ BLOCKER 5: BLIND EXEC ]   ──> Commands are fired with fire-and-forget Popen; zero verified results.
```

---

## 2. 7-Stage Staged Recovery Plan

```mermaid
flowchart TD
    S1[Stage 1: Transport & PC-A Node Repair] --> S2[Stage 2: Central Gateway & Unified Routing]
    S2 --> S3[Stage 3: Real Headless Browser Engine Playwright]
    S3 --> S4[Stage 4: Autonomous Swarm Worker Migration]
    S4 --> S5[Stage 5: Accessible Desktop Grounding & Verification]
    S5 --> S6[Stage 6: Persistent Distributed Memory]
    S6 --> S7[Stage 7: Physical Multi-Device Acceptance Test]
```

---

### Stage 1: Network Transport & PC-A Compute Node Repair
- **Objective:** Establish genuine, verified remote execution and file sharing between PC-B and PC-A.
- **Key Deliverables:**
  1. Configure WinRM `TrustedHosts` on PC-B and PC-A for peer workgroup authentication:
     ```powershell
     Set-Item WSMan:\localhost\Client\TrustedHosts -Value "10.16.177.194" -Force
     ```
  2. Secure remote execution using explicit credential exchange or local HTTPS WinRM listener.
  3. Create and permission physical SMB share `\\10.16.177.194\AIVA_Workspace` on PC-A.
  4. Launch and bind Ollama service on PC-A (`0.0.0.0:11434`) and verify model pulling (`llama3.2` / `qwen2.5-coder`).
  5. Replace blind `subprocess.Popen` in `kokoro-service.py` with blocking, exit-code verified execution reporting actual `stdout`/`stderr`.
- **Exit Criteria:** `Invoke-Command -ComputerName 10.16.177.194 { hostname }` returns `psking004` without errors; SMB read/write test succeeds.

---

### Stage 2: Central Gateway & Unified Routing Architecture
- **Objective:** Eliminate the fractured point-to-point Android $\rightarrow$ PC-B bypass.
- **Key Deliverables:**
  1. Connect Android voice client to the central gateway (NestJS backend or unified coordinator daemon) rather than directly to a single PC's IP.
  2. Implement dynamic device discovery (mDNS / SSDP) instead of hardcoding `10.16.177.59:5050`.
  3. Integrate the Strategic Systems Engine (SSE) into the live request pipeline so tasks are dynamically evaluated for execution on Android, PC-B, PC-A, or Cloud.
- **Exit Criteria:** Android client sends a command; gateway logs the task, invokes SSE routing, and dispatches to the optimal node.

---

### Stage 3: Real Headless Browser Automation Engine
- **Objective:** Replace the broken `urllib.request` + regex scraper with a true autonomous browser controller.
- **Key Deliverables:**
  1. Install and integrate `playwright` (Python or Node.js) into `packages/agent/`.
  2. Implement headless Chromium instance capable of executing JavaScript, rendering DOM trees, and handling Single Page Applications.
  3. Implement semantic element selectors (text, CSS, role, accessibility ref) rather than regex string matching on raw HTML.
  4. Implement screenshot capture and DOM snapshot streaming for multi-modal agent inspection.
- **Exit Criteria:** Browser agent can autonomously navigate to a JavaScript-rendered web application (e.g., GitHub, YouTube), perform a search, and return verified results.

---

### Stage 4: Autonomous Swarm Worker Migration
- **Objective:** Eliminate `packages/tools/task_generators.py` hardcoded strings and turn the 14 specialist agents into real LLM-backed workers.
- **Key Deliverables:**
  1. Refactor `packages/swarm/orchestrator/swarm_engine.py` to use an event-driven task queue (Redis / QStash / Celery).
  2. Convert specialist agents (`agent_coder`, `agent_researcher`, `agent_architect`, `agent_tester`) to dynamic LLM agents powered by local Ollama (`qwen2.5-coder`) or OpenRouter/Gemini.
  3. Implement real tool bindings: researcher uses real web search / browser tool; coder reads and writes real files; tester executes actual test runners (`pytest`, `jest`) and parses stdout.
- **Exit Criteria:** Requesting an architecture doc or research report produces a dynamically generated, contextual document rather than a static pre-canned template.

---

### Stage 5: Accessible Desktop Grounding & Dynamic Computer Control
- **Objective:** Upgrade desktop automation from blind coordinate clicking to accessible, verified computer control.
- **Key Deliverables:**
  1. Integrate Windows UIAutomation / MSAA into `desktop_controller.py` to inspect the live accessibility tree of open windows.
  2. Add active post-execution verification: when launching an app, poll `pygetwindow` until the window is confirmed visible and focused.
  3. Implement graceful fallback between PC-B and PC-A when an application is not installed on the primary target.
- **Exit Criteria:** Voice command "Open VS Code and split editor" successfully launches VS Code, verifies window focus, and triggers shortcut.

---

### Stage 6: Distributed State & Persistent Memory Synchronization
- **Objective:** Unify conversation memory, task logs, and execution states across all nodes.
- **Key Deliverables:**
  1. Connect `packages/memory/` to a shared persistent database (PostgreSQL on Cloud or local SQLite synchronized via SMB/HTTP).
  2. Maintain active multi-turn conversation sessions across Android, PC-B, and PC-A.
  3. Implement cross-device notifications: task started on PC-A sends audio notification on Android when complete.
- **Exit Criteria:** Starting a task via voice on Android produces real-time progress on desktop and a verbal summary on Android upon completion.

---

### Stage 7: Physical Multi-Device Acceptance Test
- **Objective:** Validate the entire distributed system under real physical operating conditions without mocks or synthetic bypasses.
- **Key Deliverables:**
  1. Execute full conversational workflow on physical Vivo iQOO Neo 10 (Android 15).
  2. Verify voice transcription via local Whisper.
  3. Verify SSE routes heavy coding task to PC-A and desktop command to PC-B.
  4. Confirm PC-A executes task via WinRM and writes real files to shared SMB workspace.
  5. Confirm PC-B launches desktop application with verified UI handle.
  6. Confirm Kokoro speaks final summary back to Android.
- **Exit Criteria:** 100% of physical acceptance tests pass with verified logs, live audio confirmation, and real file system artifacts.
