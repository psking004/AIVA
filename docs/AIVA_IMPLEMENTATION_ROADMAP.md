# AIVA — ARCHITECTURAL IMPLEMENTATION ROADMAP
## Strategic Phased Transformation: From Conversational Chatbot to Sovereign Agent

---

### 1. The Single Foundational Change

> **THE HIGHEST-LEVERAGE ARCHITECTURAL SHIFT**:
> **Replace the single-turn intent-template dispatch with an Autonomous ReAct (Reason + Act + Observe) Execution Loop powered by the CodeAct pattern.**

Currently, when a user asks AIVA to do something, AIVA classifies the utterance, picks a static text template, formats it for Kokoro TTS, and immediately exits the turn.

By implementing an autonomous ReAct loop:
1. The model receives the user's objective and available tool definitions.
2. The model emits a structured tool call or executable Python code block.
3. The runtime executes the tool in the workspace and captures `stdout`, `stderr`, and exit status.
4. The output is **fed back into the model's context**.
5. The model observes the result: if an error occurred, it self-corrects; if more steps are needed, it calls the next tool; when done, it synthesizes the final result into natural voice.

This single architectural change transforms AIVA from an assistant that *talks about work* into an agent that *actually does work*.

---

### 2. Prioritized Problem Ranking

| Rank | Defect / Architectural Problem | Impact | Dependency | Solution |
| :---: | :--- | :--- | :--- | :--- |
| **1** | **Open-Loop Single-Turn Dispatch** (No observation feedback loop) | **CRITICAL** | None | Implement an iterative ReAct / CodeAct execution loop where tool outputs feed back into context until task completion. |
| **2** | **Dual Divergent Runtimes** (NestJS Render vs. Python PC-B) | **CRITICAL** | None | Designate the local Python runtime as the primary sovereign brain for PC-B/Mobile, using Render purely as a private cloud sync/LLM relay. |
| **3** | **Mocked / Hardcoded Swarm Execution** in `swarm_engine.py` | **HIGH** | Rank 1 | Eliminate canned if-else branches; replace with real tool-augmented agents running Ollama (`qwen3:8b`) or OpenRouter models. |
| **4** | **Fake Browser Tool** (Urllib regex scraping vs. real headless browser) | **HIGH** | Rank 1 | Replace `BrowserTool` with a real **Playwright** or **Chrome DevTools Protocol (CDP)** engine supporting JS execution, clicking, and screenshots. |
| **5** | **Passive Vision Lens** (Observation without actuation) | **MEDIUM** | Rank 4 | Connect Vision Lens target bounding boxes to desktop/mobile input actuation (tap/click coordinates). |
| **6** | **Unsandboxed Host Execution** in `DesktopTool` | **HIGH** | None | Create a dedicated isolated sandbox directory with strict path boundary enforcement and least-privilege tokens. |
| **7** | **Static Memory Integration** | **LOW** | Rank 1 | Feed the user's Adaptive Profile into the system prompt of the ReAct loop so agent planning reflects learned preferences. |

---

### 3. Phased Implementation Roadmap

```mermaid
flowchart LR
    subgraph Phase 1: Core Foundation
        P1A["Unify Runtime on PC-B"] --> P1B["Implement Autonomous ReAct Loop"]
        P1B --> P1C["Context-Observation Feedback"]
    end

    subgraph Phase 2: Real Actuation
        P2A["Playwright Headless Browser"] --> P2B["CodeAct Sandbox Environment"]
        P2B --> P2C["Self-Correction on Error"]
    end

    subgraph Phase 3: Multimodal Actuation
        P3A["Vision Lens to Click Actuator"] --> P3B["Desktop GUI Coordinate Clicks"]
    end

    subgraph Phase 4: Resilient Swarm
        P4A["Dynamic Multi-Node Routing"] --> P4B["Adaptive Profile in Agent Planner"]
    end

    Phase 1 --> Phase 2 --> Phase 3 --> Phase 4
```

---

#### Phase 1: The Sovereign Autonomous ReAct Execution Loop (Immediate Foundation)
- **Objective**: Give AIVA the ability to take an instruction, invoke tools, read outputs, and self-correct.
- **Key Deliverables**:
  1. `packages/conversational/agent/react_loop.py`: Implements an iterative `step()` loop with a maximum iteration guard (e.g. 10 steps).
  2. Context-Observation Pipeline: Tool stdout/stderr returned as `{"role": "tool", "content": output}`.
  3. Integration into `kokoro-service.py`: When `/api/agent/plan/execute` is invoked, execute the real ReAct loop and stream status events to the mobile/desktop UI.
  4. Spoken Synthesis on Completion: Kokoro TTS delivers the final summary once the ReAct loop signals `DONE`.

#### Phase 2: Real Tool Actuation (Playwright & CodeAct Sandbox)
- **Objective**: Replace simulated tools with industrial-grade automation engines.
- **Key Deliverables**:
  1. `packages/tools/playwright_browser.py`: Real Chromium instance via Playwright Python. Capabilities: `navigate(url)`, `click(selector)`, `type(selector, text)`, `take_screenshot()`, `evaluate_js(code)`.
  2. `packages/tools/codeact_sandbox.py`: Isolated working directory (`C:\Users\bhara\AIVA\sandbox`) where the agent writes and executes Python/PowerShell scripts with real process isolation.
  3. Real Test Runner: Agent writes real unit tests, runs `pytest`, parses test failure stack traces, and edits the code until tests pass.

#### Phase 3: Actuated Vision Lens & Computer Use
- **Objective**: Bridge visual screen understanding with physical action.
- **Key Deliverables**:
  1. Visual-to-Input Bridge: When Vision Lens highlights a target bounding box (`bounds: {x, y, width, height}`), allow the user to say *"Click that"* or *"Fix that error"*, translating center coordinates `(x + width/2, y + height/2)` into an OS click via `pyautogui` or Android ADB tap.
  2. Fair-Play Enforcer: Maintain strict game-mode safeguards preventing automated inputs in competitive games.

#### Phase 4: Real Agent Swarm & Sovereign Multi-Node Fabric
- **Objective**: Transform the 14 specialist agents from hardcoded branches into real specialized prompts with dynamic node failover.
- **Key Deliverables**:
  1. Real Agent Prompt Templates: Coder, Researcher, and Tester get specialized system prompts and tool subsets.
  2. Dynamic Node Discovery: Real ping/port checks for PC-A; if PC-A is offline, automatically failover compute to local PC-B Ollama or Render OpenRouter without crashing or faking online state.
  3. Adaptive Intelligence in Planning: Inject `AdaptiveProfile` preferences (e.g., *"Prefers automated tests before changes"*) directly into the agent planning prompt.

---

### 4. Definition of Next Implementation Task

**Task**: **Build the Sovereign ReAct Autonomous Loop (`packages/conversational/agent/react_loop.py`)**.
- Wire it to `DesktopTool` and `CodeEngine`.
- Enable AIVA to execute a command, observe `stderr`, fix the syntax/logic error, and report the real outcome in voice.
- Eliminate the hardcoded mock branches in `_execute_agent_task`.
