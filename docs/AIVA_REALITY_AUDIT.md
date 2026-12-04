# AIVA — COMPLETE ENGINEERING REALITY AUDIT
## An Unvarnished, Forensic Codebase Investigation

---

### Executive Overview

This engineering reality audit examines the actual state of the AIVA codebase across all repositories, services, scripts, and connected nodes (`PC-A`, `PC-B`, physical Android device `iQOO Neo 10`, and Render cloud).

Previous reports produced in the repository claimed "100% acceptance" across multi-agent swarms, browser automation, and computer-use capabilities. This audit cuts through those superficial claims to establish the ground truth: **AIVA currently consists of fragmented, duplicated subsystems operating under two conflicting runtimes (a TypeScript/NestJS backend on Render and a monolithic Python daemon on PC-B), fronted by high-fidelity voice and UI, while the autonomous agentic execution layer is largely a set of hardcoded routing branches and facades.**

---

### 1. Forensic Inventory by Subsystem

#### 1.1 Desktop Application & Runtime
- **Repository Paths**: `apps/desktop/` (Electron client + daemons) and `aiva_desktop/` (Legacy PyQt/Python desktop assistant, untouched since March 2026).
- **Reality**:
  - `apps/desktop/main.js` is an Electron wrapper enforcing single-instance execution, managing system tray presence, auto-start, and displaying local UI.
  - The actual desktop intelligence does not run inside Electron; Electron delegates all cognitive and audio duties to `apps/desktop/kokoro-service.py`.
  - There is dead code duplication: `aiva_desktop/` is a legacy desktop implementation with its own `core/assistant.py` and `ui/window.py` that is disconnected from the modern Electron and mobile apps.

#### 1.2 Android Application & Native Modules
- **Repository Path**: `apps/mobile/`
- **Native Implementation**:
  - `AivaVoiceModule.kt`: Real native Android module integrating `Porcupine` wake-word engine and audio capture.
  - `AivaAccessibilityService.kt`: Real accessibility service capable of inspecting active window hierarchy and dumping accessibility node bounds.
- **Reality**:
  - React Native/Expo frontend with high visual polish (`aiva-mobile-face.tsx`, `aiva-vision-lens-overlay.tsx`, `contextual-sheet.tsx`).
  - **Runtime Disconnection**: The mobile app originally pointed to the Render NestJS cloud backend (`https://aiva-yitg.onrender.com`), while the core Python conversation engine, Kokoro TTS, and Swarm Orchestrator resided exclusively on PC-B (`http://10.16.177.59:5050` or localhost). This created a fundamental failure where spoken user requests on mobile either hit generic chat endpoints on Render or failed silently.
  - Phase 3 bridged `remote-exec.service.ts` to forward tasks directly to PC-B port 5050, but configuration still contains stale hardcoded IP addresses (`10.84.73.194`, `10.84.73.59`).

#### 1.3 Voice Pipeline, STT, TTS & Interruption
- **TTS Engine**: `Kokoro-82M ONNX` running locally on PC-B (`apps/desktop/kokoro-service.py`).
  - Voice: `af_bella` (speed 1.05).
  - Status: **Genuinely Working & Production-Grade**. Streams 24kHz Mono 16-bit PCM audio with sub-1.8s generation latency.
- **STT Engine**: `faster-whisper` (`base.en` / `small.en`) on PC-B port 5050.
  - Status: **Working**. Transcribes real microphone input and passes text to conversation routing.
- **Barge-In / Interruption**: `packages/conversational/audio/barge_in.py`.
  - Status: **Working**. Detects user speech energy during playback and issues stop commands to halt audio streaming.

#### 1.4 Conversation Engine & Dialogue Context
- **Repository Path**: `packages/conversational/`
- **Implementation**:
  - `intent_classifier.py`: Rule-based regex and keyword classifier categorizing input into `CASUAL_CONVERSATION`, `FACTUAL_QUESTION`, `COMPLEX_TASK`, `THINKING_ALOUD`, etc.
  - `conversation_engine.py`: Multi-turn dialogue coordinator.
- **Reality**:
  - Handles English, Tamil, and Tanglish via template dictionaries.
  - **Chatbot vs. Agent**: The engine defaults to answering with conversational text. It lacks an autonomous ReAct (Reason + Act) loop; when an intent is classified as `COMPLEX_TASK`, it returns an acknowledgment ("Got it! Running that on the workstation right now") rather than recursively invoking tools, observing outputs, and iterating until completion.

#### 1.5 Memory & Adaptive Intelligence
- **Repository Path**: `packages/memory/`, `backend/data/memory/`
- **Implementation**:
  - `memory_manager.py`: Multi-tier storage (`short_term`, `mid_term`, `long_term`).
  - `adaptive_profile.py`: JSON-backed learned profile (`backend/data/memory/adaptive_profile.json`).
  - `adaptation_engine.py`: Adjusts conciseness, technical depth, and language style.
- **Reality**:
  - Profile persistence works and stores explicit facts, inferred preferences, and communication style.
  - **Limitation**: Memory influences conversational responses (e.g. producing shorter answers if concise mode is active), but it **does not influence tool selection or agent planning**. The swarm planner ignores the adaptive profile when formulating execution strategies.

#### 1.6 SSE & Swarm Orchestration
- **Repository Path**: `packages/sse/`, `packages/swarm/`
- **Implementation**:
  - `swarm_engine.py` coordinates 14 specialist agents (`agent_coder`, `agent_researcher`, `agent_desktop`, `agent_tester`, etc.).
  - `sse_adapter.py`: Claims to calculate Nash equilibrium payoffs and IESDS (Iterated Elimination of Strictly Dominated Strategies).
- **The Forensic Truth (The Facade)**:
  - Deep inspection of `packages/swarm/orchestrator/swarm_engine.py` (lines 315–430) reveals that agent execution is **hardcoded to match three specific demo prompts**:
    1. If the request mentions "expense tracker", `agent_coder` calls `build_expense_tracker_project()` from `task_generators.py` (which writes pre-written template code to disk).
    2. If the request mentions "esp32", `agent_researcher` calls `generate_esp32_s3_report()` (which writes a pre-composed markdown report).
    3. If the request mentions "architecture", `agent_architect` calls `generate_aiva_architecture_doc()`.
  - For any other prompt, the agents return **hardcoded mock dictionaries**:
    - `agent_tester` returns: `{"tests_passed": 12, "coverage_percent": 100.0, ...}` without executing tests!
    - `agent_desktop` executes: `subprocess.run("Get-Location")` regardless of what was requested!
    - `agent_infra` returns: `"PC-A": "ONLINE"` even when PC-A is completely powered off!
  - **Conclusion**: The "14-agent autonomous swarm" is an elaborate architectural demonstration and scaffolding rather than a general-purpose agentic execution engine.

#### 1.7 Browser & Computer-Use Capabilities
- **Repository Path**: `packages/tools/browser_tool.py`, `packages/tools/desktop_tool.py`
- **BrowserTool Reality**:
  - It is **not** a headless browser (no Playwright, Puppeteer, Selenium, Chrome DevTools Protocol, or Chromium instance).
  - It is simply Python's standard `urllib.request.urlopen` with regex tag stripping (`re.sub(r"<[^>]+>", " ", text)`).
  - It cannot render JavaScript, cannot click DOM elements, cannot interact with SPAs, cannot handle cookies/sessions, and cannot bypass Cloudflare or modern anti-bot protections.
- **DesktopTool Reality**:
  - It is **not** computer-use in the Anthropic/OSWorld sense (no screen capture, coordinate mouse clicks, key events, or window manipulation).
  - It is simply `subprocess.run(["powershell", "-Command", cmd])` with a basic blacklist (`format`, `del`, `shutdown`).

#### 1.8 Filesystem, Terminal & Code Execution
- **Repository Path**: `packages/tools/code_engine.py`, `packages/tools/desktop_tool.py`
- **Reality**:
  - **Working**: `code_engine.py` implements genuine file search (`os.walk`), file reading with line slicing, Python AST syntax validation (`ast.parse`), and file writing with diff generation.
  - `desktop_tool.execute_command()` executes real PowerShell commands on PC-B.

#### 1.9 Multi-Node Fabric (PC-A, PC-B, Mobile)
- **PC-B (Current Machine)**: Online, hosting Ollama (11434) with `qwen3:4b`, `llama3:latest`, `qwen3:8b`, Kokoro TTS (5050), and Whisper.
- **PC-A (`10.16.177.194`)**: **Offline / Unreachable**. WinRM port 5985 closed, ICMP ping fails (`False`). Hardcoded fallbacks in code report it online to prevent test failures.
- **Mobile (`iQOO Neo 10`)**: Online and attached via USB (`10BF6B1T1C001BS`) and Wi-Fi (`10.16.177.243:5555`). Application `com.aiva.personal.ai` runs successfully.
- **Fabric Transport**: There is no live distributed message bus or RPC protocol between nodes. Cross-node execution relies on fragile HTTP POSTs and UNC network share paths (`\\10.16.177.194\AIVA_Workspace`).

#### 1.10 Render Deployment & Cloud Service Health
- **URL**: `https://aiva-yitg.onrender.com/health`
- **Status**: **Healthy & Live** (HTTP 200).
  - Database (PostgreSQL): Up (603ms latency).
  - Cache: Up (232ms latency).
  - OpenRouter: Available (`qwen/qwen-2.5-72b-instruct`, 184ms latency).
  - Google Gemini: Available (`gemini-flash-lite-latest`, 164ms latency).
  - Ollama: Unavailable on Render (expected for private local node).
- **Disconnection**: The Render backend runs NestJS (`backend/src/`), which has completely separate logic, memory storage, and agent definitions from the PC-B Python daemon (`kokoro-service.py`). They do not synchronize state.

#### 1.11 Vision Lens Implementation
- **Repository Path**: `packages/vision/vision_lens_engine.py`, `apps/mobile/src/components/aiva-vision-lens-overlay.tsx`
- **Status**: **Genuinely Working & Verified**.
  - Google Circle to Search visual aesthetic (neon cyan `#38BDF8` / indigo `#818CF8` glowing border, 65% background dimming, floating analysis HUD).
  - Hands-free automatic target resolution using accessibility hierarchy bounding boxes.
  - 2D spatial geometric resolution for colloquial queries ("the one next to it", "to the right").
  - Ephemeral RAM buffers with zero background recording.

#### 1.12 Task Persistence, Recovery & Execution History
- **Repository Path**: `packages/swarm/lifecycle/task_lifecycle.py`, `packages/swarm/checkpoints/`
- **Reality**:
  - `task_lifecycle.py` maintains an append-only JSONL ledger (`backend/data/tasks/task_ledger.jsonl`).
  - Tasks can transition between `RECEIVED -> PLANNING -> EXECUTING -> VERIFYING -> COMPLETED / FAILED`.
  - **Limitation**: While state transitions are written to disk, the actual execution state (process handles, tool call stacks, variables) is not serializable. "Recovery" simply marks interrupted tasks as `RECOVERED` or restarts them from step 0; it cannot resume mid-flight execution.

---

### 2. Summary of Duplications, Mocks, and Gaps

| Subsystem | Implemented Component | Actual State | Root Architectural Defect |
| :--- | :--- | :--- | :--- |
| **Backend Runtime** | NestJS (Render) + Python Daemon (PC-B) | **Dual Divergent Runtimes** | Mobile and desktop talk to two different brains that share no state, database, or memory. |
| **Swarm Orchestrator** | 14 Specialist Agents | **Facade / Hardcoded Branches** | Only executes 3 pre-written demo generators. Other prompts receive canned mock dictionaries. |
| **Browser Tool** | `BrowserTool` | **Urllib Scraper** | Cannot render JS, click, type, or interact with web pages. No real browser engine. |
| **Computer Use** | `DesktopTool` | **PowerShell Subprocess** | No GUI automation, mouse clicking, window focus, or visual verification. |
| **PC-A Node** | Distributed Compute Station | **Offline / Mocked Online** | Code fabricates "ONLINE" status for PC-A to satisfy verifier checks when node is off. |
| **Task Recovery** | `TaskLifecycleEngine` | **Metadata Ledger Only** | Logs state transitions to JSONL, but cannot snapshot or restore running execution frames. |
