# AIVA Distributed Node Protocol & Task Contract

**Milestone:** Recovery 07 — Distributed Execution Core  
**Date:** November 20, 2026  
**Specification Version:** 1.0.0

---

## 1. Node Identity Specification

Nodes are identified by persistent, logical identities rather than volatile IP addresses. IP addresses are treated strictly as transport addresses.

```json
{
  "node_id": "aiva-node-pc-b",
  "name": "PC-B",
  "hostname": "BHARATH-PC",
  "platform": "windows",
  "runtime_version": "1.0.0",
  "status": "online",
  "transport_url": "http://10.16.177.59:5052",
  "last_heartbeat": 1795000123.45,
  "current_workload": 0,
  "capabilities": [
    "application_launch",
    "system_info",
    "file_operations"
  ]
}
```

---

## 2. Heartbeat & Discovery Protocol

### Node Registration:
Nodes advertise themselves by sending an authenticated HTTP POST to the Gateway:
- **Endpoint:** `POST /nodes/register`
- **Headers:** `Content-Type: application/json`, `X-AIVA-Node-Token: <cluster_token>`
- **Payload:** Complete `NodeIdentity` JSON.
- **Gateway Response:**
  ```json
  {
    "status": "registered",
    "node_id": "aiva-node-pc-a",
    "cluster_token": "aiva-cluster-secure-token-2026"
  }
  ```

### Heartbeat Probe:
The Gateway periodically probes nodes via HTTP POST:
- **Endpoint:** `POST /heartbeat`
- **Response:**
  ```json
  {
    "status": "acknowledged",
    "node_id": "aiva-node-pc-b",
    "current_workload": 0,
    "timestamp": 1795000140.12
  }
  ```
- **Stale Detection:** If no heartbeat is received within 30 seconds, the node status is marked `offline`.

---

## 3. Task Contract Specification

Every task dispatched to a node follows an explicit, immutable contract:

```json
{
  "task_id": "task-1795000150123-ab45cd",
  "request_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "issued_by": "aiva-orchestrator",
  "target_node": "aiva-node-pc-b",
  "capability": "application_launch",
  "action": "launch_application",
  "parameters": {
    "application": "notepad"
  },
  "timeout_seconds": 20,
  "issued_at": 1795000150.123
}
```

### Parameter Schemas by Capability:

#### 1. `application_launch`
- **Action:** `launch_application`
- **Parameters:**
  ```json
  {
    "application": "notepad"  // "notepad" or "calculator" / "calc"
  }
  ```

#### 2. `system_info`
- **Action:** `get_system_info`
- **Parameters:** `{}` (empty object)

#### 3. `file_operations`
- **Action:** `create_file`
  ```json
  {
    "file_path": "diagnostics/test.txt",
    "content": "AIVA Task Verification Payload"
  }
  ```
- **Action:** `read_file`
  ```json
  {
    "file_path": "diagnostics/test.txt"
  }
  ```
- **Action:** `delete_file`
  ```json
  {
    "file_path": "diagnostics/test.txt"
  }
  ```

---

## 4. Execution Receipt Specification

Upon completing execution, the node returns an immutable execution receipt:

```json
{
  "task_id": "task-1795000150123-ab45cd",
  "request_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
  "node_id": "aiva-node-pc-b",
  "action": "launch_application",
  "status": "completed",
  "started_at": 1795000150.150,
  "completed_at": 1795000150.380,
  "result": {
    "application": "notepad",
    "process_name": "notepad.exe",
    "pid": 35804,
    "executable_path": "C:\\Windows\\System32\\notepad.exe"
  },
  "evidence": {
    "process_detected": true,
    "pid": 35804,
    "confirmed_alive": true
  },
  "error": null
}
```

---

## 5. Independent Verification Verdict

The verifier outputs a decoupled verdict based on real physical system state:

```json
{
  "task_id": "task-1795000150123-ab45cd",
  "node_id": "aiva-node-pc-b",
  "verified": true,
  "status": "VERIFIED",
  "checks_passed": [
    "EXECUTOR_REPORTED_COMPLETION",
    "TASK_ID_MATCH",
    "ACTION_MATCH",
    "PROCESS_EXISTS_IN_OS_TABLE: PID 35804",
    "PROCESS_NAME_MATCH: notepad.exe matches notepad.exe"
  ],
  "checks_failed": [],
  "evidence": {
    "inspected_pid": 35804,
    "expected_process_name": "notepad.exe",
    "live_process_detected": true,
    "live_process_name": "Notepad.exe"
  },
  "timestamp": 1795000150.410,
  "audit_notes": "Verification complete for task-1795000150123-ab45cd. Checks passed: 5, checks failed: 0."
}
```

---

## 6. Server-Sent Events (SSE) Wire Format

Clients connecting to `GET /events` receive standard SSE event streams:

```
event: task.created
id: ev-1795000150123-abc123
data: {"event_id": "ev-1795000150123-abc123", "event_type": "task.created", "task_id": "task-1795000150123-ab45cd", "timestamp": 1795000150.123, "target_node": "pc-b", "state": "CREATED", "payload": {"capability": "application_launch", "action": "launch_application"}}

event: task.dispatched
id: ev-1795000150140-def456
data: {"event_id": "ev-1795000150140-def456", "event_type": "task.dispatched", "task_id": "task-1795000150123-ab45cd", "timestamp": 1795000150.140, "target_node": "aiva-node-pc-b", "state": "DISPATCHED", "payload": {"request_id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d"}}

event: task.verified
id: ev-1795000150420-ghi789
data: {"event_id": "ev-1795000150420-ghi789", "event_type": "task.verified", "task_id": "task-1795000150123-ab45cd", "timestamp": 1795000150.420, "target_node": "aiva-node-pc-b", "state": "VERIFIED", "payload": {"verdict": {"verified": true, "status": "VERIFIED"}}}
```
