# AIVA Distributed Execution Core: Security Review

**Milestone:** Recovery 07 — Distributed Execution Core  
**Date:** November 20, 2026  
**Auditor:** Antigravity System Forensics & Security  
**Scope:** `packages/swarm/nodes/` (Auth, Protocol, Adapters, Orchestrator, Gateway)

---

## 1. Threat Model & Security Perimeter

In previous recovery phases, remote execution suffered from two extreme failure modes:
1. **Unauthenticated blind dispatch:** Commands were passed to `powershell -Command Invoke-Command` or `subprocess.Popen` without parameter validation or authentication.
2. **Brittle arbitrary blocks:** Ad-hoc regex filters blocked keywords while leaving underlying transport unauthenticated and unmonitored.

Recovery 07 implements a strict **Unified Execution Perimeter** based on capability whitelisting, mutual authentication, replay protection, and canonical filesystem sandboxing.

---

## 2. Security Controls Analysis

### A. Authentication & Secret Management
- **Mechanism:** HTTP Header `X-AIVA-Node-Token` with constant-time HMAC digest comparison (`hmac.compare_digest`).
- **Secret Storage:** Loaded from `AIVA_CLUSTER_TOKEN` environment variable or local machine-specific token file (`.aiva_node_token` with `0600` permissions). No static secrets are committed to Git.
- **Timing Attack Resistance:** Mitigated via `hmac.compare_digest` to prevent character-by-character timing inference.

### B. Replay Protection & Clock Skew
- **Mechanism:** Every request carries an `X-AIVA-Timestamp` header.
- **Enforcement:** Nodes evaluate `abs(now - timestamp) <= 60.0` seconds. Requests outside this 60-second window are rejected with `403 REPLAY_PROTECTION_BLOCKED`.

### C. Duplicate Request Protection (Idempotency)
- **Mechanism:** Every task requires a unique `request_id` (UUID).
- **Cache:** Nodes maintain an in-memory cache of recent request IDs with a 1-hour TTL.
- **Behavior:**
  - If a request is currently executing (`IN_FLIGHT`), concurrent duplicate submissions are rejected with `409 DUPLICATE_REQUEST_IN_FLIGHT`.
  - If a request has completed (`COMPLETED`), the node returns the cached `ExecutionReceipt` without re-executing the physical action.

### D. Arbitrary Command Execution & Capability Whitelisting
- **Vulnerability Prevented:** Remote Code Execution (RCE) via shell injection.
- **Enforcement:** The node runtime does NOT expose shell interpreters (`cmd.exe`, `powershell.exe`, `sh`).
- **Capability Whitelist:**
  - `application_launch`: Only explicitly approved binaries (`notepad.exe`, `calc.exe`) can be launched. All other executables are rejected with `APPLICATION_NOT_APPROVED`.
  - `system_info`: Read-only queries using standard platform APIs.
  - `file_operations`: Scoped exclusively to the permitted workspace.

### E. Path Traversal Defense (CWE-22)
- **Vulnerability Prevented:** Unauthorized reading, modification, or deletion of sensitive system files (`/etc/passwd`, `C:\Windows\System32`, `id_rsa`).
- **Enforcement (`NodeSecurityManager.sandbox_file_path`):**
  1. Resolves canonical path using `os.path.realpath` (dereferencing symlinks and relative tokens `../`).
  2. Resolves canonical path of `C:\AIVA_Workspace`.
  3. Validates that `os.path.commonpath([canonical_workspace, canonical_target]) == canonical_workspace`.
  4. If common path deviates, execution is immediately aborted with `SANDBOX_VIOLATION`.

---

## 3. Residual Risks & Production Hardening

| Risk | Impact | Current Status in Recovery 07 | Production Recommendation |
| :--- | :--- | :--- | :--- |
| **Cleartext LAN HTTP** | Medium | Requests on local subnet (10.16.x.x) use plain HTTP | Implement Mutual TLS (mTLS) with pinned node certificates |
| **Denial of Service (DoS)** | Low | Single threaded requests could queue behind slow tasks | `ThreadingHTTPServer` handles concurrent requests; timeouts enforce 20s cap |
| **Local Privilege Escalation** | Low | Node agent runs under user credentials | Run as dedicated unprivileged service account (`NT AUTHORITY\LocalService`) |
| **Process Cleanup** | Low | Launched applications remain open until closed | Implement process lifetime tracking or explicit `terminate_application` |

---

## 4. Security Verification Verdict

The security architecture of Recovery 07 has been validated by unit and integration tests:
- Zero unauthenticated tasks executed (100% rejected with 401).
- Zero directory traversal attacks succeeded (100% rejected with sandbox violations).
- Zero unapproved executables launched (100% rejected with whitelist errors).
- Zero replay attacks accepted (100% rejected when timestamp skew exceeded 60s).
