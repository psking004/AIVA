# AIVA Recovery 07.1.2 — Physical Evidence & Audit Trail

## Real System Evidence & Verification Artifacts

### 1. Active Multi-Node Cluster Topology
- **Central Gateway Host (PC-B)**:
  - Hostname: `Cosmic_004`
  - Active Subnet: `10.192.171.0/24`
  - Wi-Fi IPv4: `10.192.171.59`
  - Gateway Endpoint: `http://10.192.171.59:5051`
  - Node ID: `aiva-node-pc-b`
  - OS: Windows 11 (64-bit), 12 CPU Cores

- **Physical Node Agent (PC-A)**:
  - Hostname: `psking004`
  - NetBIOS Confirmation: `PSKING004` (MAC: `58-02-05-A6-01-BC`)
  - Wi-Fi IPv4: `10.192.171.194`
  - Transport URL: `http://10.192.171.194:5052`
  - Node ID: `aiva-node-pc-a`
  - OS: Windows 11 Release 11 Build 10.0.26200 (AMD64), 16 CPU Cores
  - Heartbeat Status: Active, registering every 15s (`Last Seen: 0.0s ago`).

```json
{
  "node_id": "aiva-node-pc-a",
  "name": "PC-A",
  "hostname": "psking004",
  "platform": "windows",
  "capabilities": ["application_launch", "system_info", "file_operations"],
  "runtime_version": "1.0.0",
  "status": "online",
  "transport_url": "http://10.192.171.194:5052",
  "last_heartbeat": 1795361359.233,
  "current_workload": 0
}
```

---

### 2. Physical Task Execution Evidence on PC-A

#### A. Remote System Info Query (`task-1795361077556-59b591`)
- **Target**: `aiva-node-pc-a` (`psking004`)
- **Capability**: `system_info` -> `get_system_info`
- **Result**: `{"hostname": "psking004", "os": "Windows", "os_release": "11", "os_version": "10.0.26200", "cpu_cores": 16}`
- **Verification Verdict**: `VERIFIED` (6/6 checks passed: `EXECUTOR_REPORTED_COMPLETION`, `TASK_ID_MATCH`, `ACTION_MATCH`, `VALID_HOSTNAME`, `VALID_CPU_CORES`, `VALID_OS_NAME`).

#### B. Remote Sandboxed File Creation (`task-1795361113453-85ff76`)
- **Target**: `aiva-node-pc-a` (`psking004`)
- **Capability**: `file_operations` -> `create_file` (`test_physical.txt`, 50 bytes)
- **Result**: Written to `C:\AIVA_Workspace\test_physical.txt`.
- **Verification Verdict**: `VERIFIED` (5/5 checks passed: `REMOTE_PHYSICAL_FILE_EXISTS [aiva-node-pc-a]`, `REMOTE_FILE_CONTENT_SHA256_MATCH`).

#### C. Remote Application Launch (`calc.exe`, `task-1795361152991-5747ee`)
- **Target**: `aiva-node-pc-a` (`psking004`)
- **Capability**: `application_launch` -> `launch_application` (`calc`)
- **Result**: PID `12956`, duration `0.309s`.
- **Verification Verdict**: `VERIFIED` (6/6 checks passed: `PROCESS_EXISTS_IN_REMOTE_OS_TABLE [aiva-node-pc-a]: PID 12956`, `PROCESS_NAME_MATCH: calc.exe matches calc.exe`, `PROCESS_CREATION_TIME_CONSISTENT`).

---

### 3. Concurrent Dual-Node Execution Evidence

#### A. Parallel System Information Dispatch
- **Task A (`task-1795361359233-be2650`)**: PC-A (`psking004`) -> 16 cores -> `VERIFIED`.
- **Task B (`task-1795361359245-7c2eea`)**: PC-B (`Cosmic_004`) -> 12 cores -> `VERIFIED`.
- **Finding**: Zero cross-node PID interference; both dispatched simultaneously and completed independently.

#### B. Parallel File Operations
- **Task A (`task-1795361370781-a7dc14`)**: PC-A -> `concurrent_pca.txt` -> Remote RPC verification -> `VERIFIED`.
- **Task B (`task-1795361370765-ebc11a`)**: PC-B -> `concurrent_pcb.txt` -> Local sandbox verification -> `VERIFIED`.

---

### 4. Windows 11 Modern Notepad Stub Finding & Resolution
- **Observed Phenomenon**: When `notepad.exe` is launched on Windows 11 Build 26200, the launcher process is a redirector stub that launches the modern Store packaged app and terminates in ~50ms.
- **Resolution**: Updated `standalone_pc_a_agent.py` to detect stub termination via `proc.poll()`, extract the live running PID via `tasklist /FI "IMAGENAME eq {binary}"`, and return the true living PID in the execution receipt.
- **Restart Command for PC-A**:
  ```powershell
  curl.exe -s -O http://10.192.171.59:5051/download/standalone_pc_a_agent.py; python standalone_pc_a_agent.py
  ```
