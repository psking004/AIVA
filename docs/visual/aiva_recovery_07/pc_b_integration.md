# PC-B Node Integration & Port Coexistence Guide

**Target Machine:** PC-B (`BHARATH-PC` / `10.16.177.59`)  
**OS:** Windows 11  
**Milestone:** Recovery 07 — Distributed Execution Core

---

## 1. Architectural Coexistence Matrix

PC-B serves as the primary coordination node and local execution target. To prevent regression of existing speech infrastructure (Faster-Whisper, Kokoro TTS) or local LLM inference (Ollama), Recovery 07 establishes clean port separation:

| Port | Service Component | Process | Role | Status |
| :--- | :--- | :--- | :--- | :--- |
| **5050** | `apps/desktop/kokoro-service.py` | `python.exe` | Whisper STT, Kokoro TTS, Mobile Voice Bridge | **Active / Preserved** |
| **5051** | `TaskGateway` (`gateway.py`) | Thread / Process | Central Cluster Gateway, REST API & SSE Stream | **New in Recovery 07** |
| **5052** | `NodeAgent` (`node_agent.py`) | Thread / Process | PC-B Local Execution Adapters & Process Verifier | **New in Recovery 07** |
| **11434**| `ollama.exe` | Windows Service | Local LLM Inference (`qwen2.5-coder:7b`) | **Active / Preserved** |

---

## 2. Modular Non-Breaking Integration

### Preservation of Speech Pipeline:
1. **Whisper STT (`http://10.16.177.59:5050/api/stt`):** Unmodified. Android PCM audio streaming continues uninterrupted.
2. **Kokoro TTS (`http://10.16.177.59:5050/api/tts`):** Unmodified. Speech synthesis runs with identical latency.
3. **Android Mobile Remote Bridge (`http://10.16.177.59:5050/api/remote-exec`):** Upgraded. When Android submits a desktop or application command, port 5050 delegates the task to the Task Orchestrator on port 5051 instead of blind fire-and-forget shell execution.

### Clean Delegation Flow:
```
[ Android App ]
      │ (Voice Command: "Open Notepad on PC-B")
      ▼
[ Port 5050 (Whisper STT) ]
      │ (Transcript: "Open Notepad on PC-B")
      ▼
[ Port 5051 Task Gateway / Orchestrator ]
      │ (Routes to aiva-node-pc-b on port 5052)
      ▼
[ Port 5052 PC-B Node Agent ]
      │ (Launches notepad.exe -> PID 35804)
      ▼
[ Task Verifier ]
      │ (Confirms PID 35804 in OS process table)
      ▼
[ Spoken Acknowledgment back to Android ]
      ("Notepad opened and verified on PC-B with process ID 35804.")
```

---

## 3. Starting the Services on PC-B

### Option A: Unified Cluster Startup Script
A convenient startup script is provided at `scripts/run_distributed_cluster.py`:
```powershell
python scripts/run_distributed_cluster.py
```
This spawns:
- Gateway on port 5051.
- PC-B Node Agent on port 5052.
- Registers `aiva-node-pc-b` with the Gateway.
- Begins streaming live lifecycle events.

### Option B: Background Daemon Threads
The Gateway and PC-B Node Agent can be loaded directly as Python modules within any existing service:
```python
from packages.swarm.nodes import TaskGateway, NodeAgent

# Start PC-B Node Agent
agent = NodeAgent(node_id="aiva-node-pc-b", name="PC-B", port=5052, host="0.0.0.0")
agent.start(blocking=False)

# Start Task Gateway
gateway = TaskGateway(port=5051, host="0.0.0.0")
gateway.start(blocking=False)

# Register node
gateway.orchestrator.registry.register_node(agent.identity)
```

---

## 4. Verification Evidence

Running `python -m unittest tests/test_recovery_07_distributed_execution.py` confirmed:
1. `GET http://127.0.0.1:5051/health` returned HTTP 200 with online node count $\ge 1$.
2. Real Notepad process launched on PC-B with valid PID.
3. Process verified in Windows process table using `psutil`.
4. Workspace file created, verified, and deleted in `C:\AIVA_Workspace`.
5. Zero port conflicts with port 5050 or port 11434.
