# AIVA Recovery 07.1.2 — Security Review

## Threat Model & Security Posture Analysis

### 1. Attack Vectors & Threat Mitigation

| Threat Vector | Description | Mitigation Strategy | Verdict |
|---|---|---|---|
| **Unauthenticated Verification Probing** | Adversary attempts to port-scan or query `/verify` on node agents to discover running processes. | Every request to `POST /verify` requires valid `X-AIVA-Node-Token` and an unexpired `X-AIVA-Timestamp` (within 300s window). | **MITIGATED** |
| **Path Traversal via Verification Query** | Adversary sends `{"verification_type": "file", "parameters": {"file_path": "../../../Windows/System32/config/SAM"}}` | Strict workspace path resolution using `NodeSecurityManager.sanitize_path()`. Rejects any path resolving outside `C:\AIVA_Workspace` with 403 Forbidden. | **MITIGATED** |
| **Executor Spoofing / Self-Attestation** | Compromised or buggy executor returns fake PID or claims `process_detected: true`. | The executor receipt is never accepted as proof. Verification is performed independently via the kernel process table. | **MITIGATED** |
| **PID Reuse & Stale Process Exploitation** | Malicious node agent attempts to pass verification by referencing an already running system process (e.g. system `svchost.exe` or `python.exe`). | 1. Strict process name checking (`notepad.exe` != `python.exe`).<br>2. Temporal check: Process `create_time` must not precede `task.issued_at` by more than 10.0 seconds. | **MITIGATED** |
| **Information Disclosure / Memory Leaking** | Query responses leaking sensitive process environment variables or memory contents. | Only minimal, non-sensitive process metadata is returned: `process_exists`, `live_process_name`, `process_status`, and `create_time`. No command line arguments, memory dumps, or file contents are returned. | **MITIGATED** |
| **Denial of Service (DoS) via Heavy Inspection** | Flooding `/verify` with invalid PIDs or deep recursive filesystem queries. | Queries are strictly bounded: PID lookup is single-target O(1) in the OS kernel; file queries only stat a single sanitized file and compute hash up to 10MB limit. Request timeouts are enforced (5.0s max). | **MITIGATED** |

---

### 2. Authentication Enforcement (`NodeSecurityManager`)

Both `NodeAgentHTTPHandler` and `PCANodeAgentHandler` enforce authentication on `/verify`:

```python
if path == "/verify":
    token = self.headers.get("X-AIVA-Node-Token")
    ts_str = self.headers.get("X-AIVA-Timestamp")
    if not self.server.agent.security.verify_token(token, ts_str):
        self._send_json({"error": "Unauthorized: invalid or missing node token"}, status=403)
        return
```

---

### 3. Separation of Concerns Audit
The architectural division between **Adjudication** and **Evidence** guarantees that even if a node agent were compromised, it cannot mark a task as `VERIFIED`. The `TaskVerifier` on the central orchestrator independently compares the cryptographic hash, temporal bounds, and process name against the signed `TaskRequest` submitted by the user or supervisory agent.
