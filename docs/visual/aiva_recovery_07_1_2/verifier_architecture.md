# AIVA Recovery 07.1.2 — Verifier Architecture

## Distributed Verification Architecture & Separation of Powers

### 1. Architectural Philosophy
In a distributed autonomous system, **execution** and **verification** must be strictly decoupled:
1. **The Executor is Not Trusted to Self-Certify**: An execution receipt (`status: completed`) is merely a claim made by the executor.
2. **Local System Isolation**: The central orchestrator cannot inspect operating system tables or local storage of a remote machine via local operating system APIs.
3. **Evidence Provider vs Adjudicator**:
   - The remote execution node acts as an **Evidence Provider**. It provides unvarnished, raw system observations (`live_process_detected`, `live_process_name`, `create_time`, `file_size`, `sha256`).
   - The central `TaskVerifier` acts as the **Adjudicator**. It holds the canonical `TaskRequest` contract, queries the evidence provider over an authenticated channel, evaluates contract compliance, and renders the formal `VerificationVerdict`.

```mermaid
sequenceDiagram
    autonumber
    participant Central as Task Orchestrator (PC-B)
    participant Verifier as TaskVerifier (PC-B)
    participant NodeA as Standalone Node Agent (PC-A)
    participant KernelA as Windows OS Kernel (PC-A)

    Central->>NodeA: POST /execute (TaskRequest: notepad)
    NodeA->>KernelA: subprocess.Popen(["notepad.exe"])
    KernelA-->>NodeA: Spawned PID 20376
    NodeA-->>Central: ExecutionReceipt (status: completed, pid: 20376)
    
    Central->>Verifier: verify_task_execution(task, receipt, transport_url)
    Verifier->>Verifier: Determine context: remote (aiva-node-pc-a)
    Verifier->>NodeA: POST /verify (query: process, pid: 20376)
    NodeA->>KernelA: psutil.Process(20376).name() & create_time()
    KernelA-->>NodeA: Process Info (notepad.exe, alive=True, t=1795...)
    NodeA-->>Verifier: NodeVerificationEvidence (raw data)
    
    Verifier->>Verifier: Evaluate Contract (PID alive, Name match, No PID reuse)
    Verifier-->>Central: VerificationVerdict (VERIFIED, status=VERIFIED)
```

---

### 2. Node Context Determination (`_is_local_node`)

The verifier automatically determines whether physical verification must run locally or via remote RPC query:

```python
def _is_local_node(self, node_id: str, node_transport_url: Optional[str]) -> bool:
    """Determines if the target node executes on the local host machine."""
    if node_id and node_id.lower() in ("aiva-node-pc-a", "pc-a", "pca"):
        return False
    if not node_transport_url:
        return True
    try:
        parsed = urllib.parse.urlparse(node_transport_url)
        host = (parsed.hostname or "").lower()
        port = parsed.port or 80
        local_hosts = ("127.0.0.1", "localhost", "0.0.0.0", platform.node().lower())
        if host not in local_hosts:
            return False
        if port not in (5052, 5062):
            return False
        if node_id and "pc-b" not in node_id.lower():
            return False
        return True
    except Exception:
        return False
```

---

### 3. Verification Contracts

#### A. Application Launch Contract
- `inspected_pid`: Must be a valid positive integer.
- `process_exists`: The remote node kernel must report that the PID is currently active and not in zombie status.
- `process_name_match`: The executable binary basename reported by the OS must match the requested application binary (e.g., `notepad.exe`).
- `pid_reuse_prevention`: The process start timestamp (`create_time`) must not precede the task issuance timestamp (`task.issued_at`) by more than the allowed clock drift tolerance (10.0 seconds). This prevents malicious nodes or stale processes from claiming an existing long-running process as newly launched.

#### B. File Operation Contract
- `file_exists`: The remote node filesystem must confirm the target file exists within the sanitized workspace boundary.
- `size_match`: The file size on disk must match the written byte count.
- `sha256_match`: The SHA-256 cryptographic digest of the file contents must match the expected content digest.
- `path_traversal_prevention`: Requests attempting to verify paths outside the allowed workspace (e.g. `../../Windows/System32`) are immediately rejected with security violations.
