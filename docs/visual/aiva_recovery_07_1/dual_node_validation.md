# AIVA Dual-Node Validation: PC-A & PC-B Execution Trace

**Milestone:** Recovery 07.1 — PC-A Node Activation & Dual-Node Validation  
**Date:** November 20, 2026  
**Auditor:** Antigravity System Forensics  
**Verification Target:** Task Gateway (`127.0.0.1:5051`), PC-B (`127.0.0.1:5052`), PC-A (`10.16.177.194:5052`)

---

## 1. Executive Summary

Recovery 07.1 evaluated the dual-node execution topology to ensure that:
1. Tasks explicitly dispatched to PC-B execute locally and return independently verified receipts.
2. Tasks explicitly dispatched to PC-A are routed strictly to PC-A, and never silently redirected to PC-B when PC-A is offline.
3. Dual-node registration, dynamic heartbeat polling, and stale-node detection operate continuously without blocking client requests.

---

## 2. PC-B Physical Hardware Validation Trace

The following physical tasks were dispatched to `aiva-node-pc-b` (`Cosmic_004` / `BHARATH-PC` / Windows 11) via the live Gateway CLI:

### A. Live System Diagnostic Task
```powershell
python packages/swarm/nodes/cli.py dispatch --target pc-b --capability system_info --action get_system_info
```
- **Task ID:** `task-1795188689728-e055b3`
- **Assigned Node:** `aiva-node-pc-b`
- **Execution Duration:** `0.031s`
- **Receipt Payload:**
  ```json
  {
    "hostname": "Cosmic_004",
    "os": "Windows",
    "os_release": "11",
    "os_version": "10.0.26200",
    "architecture": "AMD64",
    "cpu_cores": 12,
    "memory": {"total_mb": 16095.05, "available_mb": 2727.39, "percent_used": 83.1},
    "workspace_disk": {"drive": "C:", "total_gb": 952.71, "free_gb": 565.75}
  }
  ```
- **Independent Verification Result:**
  - `VALID_HOSTNAME: Cosmic_004`: **PASS**
  - `VALID_CPU_CORES: 12`: **PASS**
  - `VALID_OS_NAME: Windows`: **PASS**
  - **Verdict:** **`VERIFIED`** (Checks passed: 6, failed: 0).

---

### B. Live Application Launch Task (Notepad)
```powershell
python packages/swarm/nodes/cli.py dispatch --target pc-b --capability application_launch --action launch_application --params '{"application": "notepad"}'
```
- **Task ID:** `task-1795188695743-c1c8ee`
- **Assigned Node:** `aiva-node-pc-b`
- **Execution Duration:** `0.298s`
- **Execution Receipt:**
  ```json
  {
    "application": "notepad",
    "process_name": "notepad.exe",
    "pid": 39648,
    "executable_path": "C:\\WINDOWS\\system32\\notepad.exe"
  }
  ```
- **Independent Verifier OS Process Table Query:**
  - Query PID `39648`: **ALIVE (ACTIVE PROCESS)**
  - Process Name Match: `Notepad.exe` matches `notepad.exe`: **PASS**
  - **Verdict:** **`VERIFIED`** (Checks passed: 5, failed: 0).
- **Post-Verification Cleanup:** Process `39648` terminated cleanly.

---

### C. Controlled Workspace File Operations
- **Target Workspace:** `C:\AIVA_Workspace`

1. **`create_file` (Task ID: `task-1795188707892-a47ca6`):**
   - File: `recovery07_1_dual_node.txt`
   - Content: `"DUAL NODE VALIDATION ACTIVE"` (27 bytes)
   - SHA-256: `dd58025a32e8756b6c5128a7474a2d10845d273f99a36f28d6637f42193199d9`
   - Verifier: Confirmed physical disk presence and exact SHA-256 content match. **Verdict: `VERIFIED`**.
2. **`read_file` (Task ID: `task-1795188712343-c82c69`):**
   - Read content from disk, confirmed 27 bytes read match disk contents. **Verdict: `VERIFIED`**.
3. **`delete_file` (Task ID: `task-1795188717526-4b123d`):**
   - Unlinked file, verified `os.path.exists()` returned `False`. **Verdict: `VERIFIED`**.

---

## 3. Explicit Routing & Truthful Target Handling

A core requirement of Recovery 07.1 is that targeting an offline or non-responsive node must **never silently redirect to another machine**.

### Test Case: Dispatching to Offline PC-A
```powershell
python packages/swarm/nodes/cli.py dispatch --target pc-a --capability system_info --action get_system_info
```
- **Task ID:** `task-1795188864207-ef7673`
- **Target Specified:** `pc-a`
- **Gateway Response [HTTP 422]:**
  ```json
  {
    "task_id": "task-1795188864207-ef7673",
    "status": "failed",
    "state": "FAILED",
    "error": "ROUTING_FAILED: Explicit target node 'pc-a' is currently OFFLINE.",
    "receipt": null,
    "verification": null
  }
  ```
- **Integrity Proof:**
  - Zero execution occurred on PC-B.
  - Zero fake receipts were returned.
  - The failure accurately described node availability in real time.

---

## 4. Multi-Node Heartbeat & Stale Node Detection

The Task Gateway background poller continuously evaluates node health:
1. PC-B regularly receives heartbeat probes and reports `ONLINE` (`last_seen: 11.1s ago`).
2. When the PC-A test listener stopped heartbeating, the gateway's stale-node threshold ($30$s) triggered automatically.
3. Node status dynamically transitioned from `ONLINE` to `OFFLINE`.
4. Event `node.disconnected` was broadcast over the SSE stream.
