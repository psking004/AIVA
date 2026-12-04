# AIVA Recovery 07.1.2 — Remote Verification Protocol

## Wire Protocol & RPC Specification

### 1. Verification Endpoint: `POST /verify`

The `POST /verify` endpoint is implemented on both `NodeAgent` (`packages/swarm/nodes/node_agent.py`) and `StandaloneNodeAgent` (`packages/swarm/nodes/standalone_pc_a_agent.py`).

#### HTTP Request Specification
- **Method**: `POST`
- **Path**: `/verify`
- **Headers**:
  - `Content-Type`: `application/json`
  - `X-AIVA-Node-Token`: `<cluster-shared-secret-token>`
  - `X-AIVA-Timestamp`: `<unix-epoch-float>`
  - `Connection`: `close`

#### Request Payload Schema (`RemoteVerificationQuery`)
```json
{
  "task_id": "string",
  "verification_type": "process" | "file",
  "parameters": {
    "pid": 20376,
    "expected_process_name": "notepad.exe",
    "started_at": 1795189553.335
  },
  "timestamp": 1795189555.120
}
```

---

### 2. Physical Evidence Responses (`NodeVerificationEvidence`)

#### Successful Process Verification Response
```json
{
  "node_id": "aiva-node-pc-a",
  "task_id": "task-1795189553335-814338",
  "verification_type": "process",
  "success": true,
  "process_exists": true,
  "live_process_name": "notepad.exe",
  "process_status": "running",
  "create_time": 1795189553.840,
  "file_exists": null,
  "file_size": null,
  "file_hash_sha256": null,
  "error": null,
  "timestamp": 1795189555.250
}
```

#### Process Not Found / Terminated Response
```json
{
  "node_id": "aiva-node-pc-a",
  "task_id": "task-1795189553335-814338",
  "verification_type": "process",
  "success": true,
  "process_exists": false,
  "live_process_name": "",
  "process_status": "not_found",
  "create_time": 0.0,
  "error": null,
  "timestamp": 1795189555.250
}
```

#### File Verification Response
```json
{
  "node_id": "aiva-node-pc-a",
  "task_id": "task-1795189560000-112233",
  "verification_type": "file",
  "success": true,
  "process_exists": null,
  "file_exists": true,
  "file_size": 1024,
  "file_hash_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "error": null,
  "timestamp": 1795189560.500
}
```

---

### 3. Inspection Logic Implementation

On the node host (PC-A or PC-B), system inspection runs in a safe, read-only mode:

```python
def inspect_system_for_verification(self, query: RemoteVerificationQuery) -> NodeVerificationEvidence:
    """Performs read-only inspection of host OS process table or sandboxed workspace."""
    v_type = query.verification_type
    params = query.parameters
    
    if v_type == "process":
        pid = params.get("pid")
        if not pid or not isinstance(pid, int):
            return NodeVerificationEvidence(
                node_id=self.node_id, task_id=query.task_id, verification_type=v_type,
                success=False, error="Invalid or missing PID in verification query"
            )
        # Check psutil
        try:
            import psutil
            if psutil.pid_exists(pid):
                proc = psutil.Process(pid)
                if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                    return NodeVerificationEvidence(
                        node_id=self.node_id, task_id=query.task_id, verification_type=v_type,
                        success=True, process_exists=True, live_process_name=proc.name(),
                        process_status=proc.status(), create_time=proc.create_time()
                    )
        except Exception:
            pass
            
        # Fallback to Windows tasklist
        if os.name == "nt":
            # tasklist fallback...
```

If neither `psutil` nor `tasklist` finds the PID in the host process table, `process_exists=False` is returned cleanly with `success=True`, allowing `TaskVerifier` to record `PROCESS_NOT_FOUND_IN_REMOTE_OS_TABLE`.
