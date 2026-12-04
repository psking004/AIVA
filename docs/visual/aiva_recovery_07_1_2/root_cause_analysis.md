# AIVA Recovery 07.1.2 — Root Cause Analysis

## Forensic Investigation: Failed Verification of Remote Task Dispatched to PC-A

### 1. Incident Overview
During the execution of Recovery 07.1, Task `task-1795189553335-814338` was dispatched from the central Gateway on PC-B (`Cosmic_004`) to PC-A (`psking004` at `http://10.16.177.194:5052`).
- **Action**: `launch_application`
- **Application**: `notepad`
- **Target Node**: `aiva-node-pc-a`

PC-A accepted the task, executed the application adapter, launched Notepad, and returned a valid, authenticated `ExecutionReceipt`:
```json
{
  "task_id": "task-1795189553335-814338",
  "node_id": "aiva-node-pc-a",
  "action": "launch_application",
  "status": "completed",
  "result": {
    "application": "notepad",
    "process_name": "notepad.exe",
    "pid": 20376
  },
  "evidence": {
    "process_detected": true,
    "pid": 20376
  }
}
```

However, the Task Orchestrator rendered a negative verification verdict:
- **Verdict**: `VERIFICATION_FAILED` (`verified: false`)
- **Checks Failed**: `["PROCESS_NOT_FOUND_IN_OS_TABLE: PID 20376"]`

---

### 2. Code Trace & Failure Mechanism

Tracing the execution flow in `packages/swarm/nodes/verifier.py` (Recovery 07 state):

```python
# TaskVerifier._verify_application_launch
pid = receipt.result.get("pid")
process_name = receipt.result.get("process_name")

evidence["inspected_pid"] = pid
evidence["expected_process_name"] = process_name

process_found = False
live_name = ""

# 1. psutil check
try:
    import psutil
    if psutil.pid_exists(pid):
        proc = psutil.Process(pid)
        if proc.is_running():
            process_found = True
            live_name = proc.name()
except Exception:
    pass

# 2. tasklist fallback check
if not process_found and os.name == "nt":
    out = subprocess.check_output(
        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
        text=True, timeout=3
    )
    if f'"{pid}"' in out:
        process_found = True
        ...
```

#### The Fundamental Architectural Flaw
1. **Machine Isolation**: `TaskVerifier` was executed synchronously by `TaskOrchestrator` on **PC-B (`Cosmic_004`)**.
2. **Local System Calls on Remote Targets**: When evaluating the receipt from PC-A, `TaskVerifier` directly invoked `psutil.pid_exists(20376)` and `tasklist /FI "PID eq 20376"` on **PC-B's local Windows OS kernel**.
3. **OS Process Table Boundary**: Process tables, process identifiers (PIDs), and virtual memory allocations are local to the physical OS kernel. Process ID 20376 existed exclusively in the memory space and kernel scheduling structures of PC-A (`psking004`). It did not exist in PC-B's local process table.
4. **Resulting Error**: PC-B queried itself for a PID spawned on PC-A. Because PID 20376 was not active on PC-B, `TaskVerifier` concluded that the process did not exist, falsely failing the task verification.
5. **Missing Remote Verification Protocol**: Prior to Recovery 07.1.2, neither `node_agent.py` nor `standalone_pc_a_agent.py` exposed an endpoint for remote inspection. The verifier had no communication channel to query physical evidence from a remote execution node.

---

### 3. Classification of the Failure
- **Architectural Category**: Network Boundary Blindness / System Call Locality Error.
- **Root Cause**: Attempting local inspection (`psutil`, `tasklist`, `os.path.exists`) across a physical network boundary.
- **Severity**: High (systemic). Every remote task executed on PC-A requiring process or filesystem verification was guaranteed to fail independent verification.

---

### 4. Resolution Strategy
1. **Formalize Remote Verification Protocol**: Introduce `POST /verify` endpoint on all node agents (PC-B and PC-A).
2. **Strict Separation of Evidence vs Verdict**:
   - The remote agent provides **read-only physical evidence** (is the process alive? what is its executable name? what is its start timestamp? does the file exist? what is its hash and size?).
   - The remote agent does **NOT** decide whether verification passed or failed.
   - The central `TaskVerifier` on PC-B remains the sole authority that compares the physical evidence against task requirements and renders the `VerificationVerdict`.
3. **Cryptographic & Contextual Integrity**:
   - Verification requests must bear `X-AIVA-Node-Token` and timestamp.
   - The verifier must verify that the target node reporting the process is the exact node to which the task was delegated.
   - PID reuse prevention: Verify process creation time matches the task timestamp.
