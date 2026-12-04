# AIVA PHASE 1.6: UNIFIED CAPABILITY-BASED EXECUTION SECURITY ARCHITECTURE

**Status:** APPROVED & DEPLOYED  
**Version:** 1.6.0  
**Date:** November 19, 2026  
**Authors:** AIVA Security & Systems Core Team  

---

## 1. Executive Summary

Following the independent Phase 1.5 red-team adversarial audit which revealed 11 bypasses across API surfaces, command obfuscation parsing, snapshot persistence, and cumulative limits, Phase 1.6 reconstructs AIVA's execution security model from fragmented regex filters and in-memory caches into an **authoritative, durable, capability-based execution perimeter**.

In this architecture, no component—whether an incoming REST API endpoint, an internal ReAct loop, a subagent, a swarm worker, or a resumed task—can execute consequential operations without an explicit, verifiable, and rate-limited capability token. Arbitrary shell access is removed from all default API pathways.

```
+-----------------------------------------------------------------------------------+
|                            Incoming Invocation Vectors                            |
|   (Mobile SSE / REST API / Internal ReAct / Swarm Agents / Task Resumptions)      |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                    Authoritative Execution Perimeter Gateway                      |
|  - Blocks unauthenticated plan/shell endpoints (HTTP 403 SECURITY_GATEWAY_BLOCKED)|
|  - Mandates valid ExecutionCapability for all consequential actions               |
+-----------------------------------------------------------------------------------+
                                          |
                                          v
+-----------------------------------------------------------------------------------+
|                        Unified Security Evaluation Engine                         |
|  1. Input Normalization Pipeline (Strips backticks, handles slash/hyphen flags)   |
|  2. Windows Reserved Device Guard (CON, PRN, AUX, NUL, CONIN$, CONOUT$, ADS :)     |
|  3. Credential Sanitizer (HTTP Basic/Bearer, AWS/GCP Key IDs, private tokens)     |
|  4. Durable TaskSecurityStore (.aiva_security/tasks/<task_id>.json)               |
|     - Enforces cumulative modified file and byte limits across process restarts   |
|  5. Durable WorkspaceSnapshotEngine (.aiva_snapshots/<task_id>/manifest.json)    |
|     - Cryptographic SHA-256 pre-modification snapshots and crash-resilient rollback|
+-----------------------------------------------------------------------------------+
                                          |
                  +-----------------------+-----------------------+
                  |                                               |
                  v                                               v
        [ T1: Low-Risk Action ]                       [ T2/T3 Consequential ]
                  |                                               |
                  |                                               v
                  |                                 Approval Gate / Capability Check
                  |                                               |
                  |                                   +-----------+-----------+
                  |                                   |                       |
                  |                                   v                       v
                  |                            Token Valid            Rejected / Expired
                  |                                   |                       |
                  v                                   v                       v
         [ Execute Handler ]                 [ Execute Handler ]      [ Raise Exception ]
```

---

## 2. Capability-Based Execution Model

### 2.1 The `ExecutionCapability` Primitive
Capabilities are short-lived, unforgeable, cryptographically validated execution permits issued to specific actors for scoped operations.

```python
class ExecutionCapability:
    capability_id: str          # Unique UUID identifier
    action_type: str            # Permitted operation (e.g. "execute_command", "edit_file")
    resource_boundary: str      # Glob or path restriction (e.g. "src/**/*.py")
    risk_tier: str              # T1_PERMITTED, T2_CONSEQUENTIAL, T3_RESTRICTED
    issuer: str                 # Issuing authority (e.g. "SecurityApprovalPolicy")
    issued_at: float            # Unix timestamp
    expires_at: float           # Expiration timestamp (default TTL 60s)
    max_invocations: int        # Usage quota (default 1 for single-use)
    invocation_count: int       # Times invoked
    revoked: bool               # Explicit revocation flag
```

### 2.2 Invariant Guarantees
1. **Single-Use Enforcement:** Consequential tokens are atomically redeemed under a thread lock (`threading.Lock()`). Any concurrent attempt to redeem the same token results in an immediate `TokenAlreadyConsumedError`.
2. **Strict Expiration:** Capability tokens expire automatically after their TTL. Expired tokens are rejected with `CapabilityExpiredError`.
3. **No Ambient Authority:** Components do not possess default execution rights. All operations must explicitly pass policy evaluation or present an active capability.

---

## 3. Durable Security State Store (`TaskSecurityStore`)

Prior architectures stored cumulative limits in volatile memory, allowing adversarial agents or tasks to evade mass-modification circuit breakers simply by pausing, resuming, or restarting the daemon process.

Phase 1.6 introduces `TaskSecurityStore`:
- **Persistence Location:** `.aiva_security/tasks/<task_id>.json`
- **Tracked Metrics:**
  - `cumulative_modified_files`: Total distinct files touched across task history.
  - `cumulative_modified_bytes`: Total byte volume written.
  - `cumulative_tokens_consumed`: Total LLM tokens expended.
- **Circuit Breaker Enforcement:** If `cumulative_modified_files >= MAX_CUMULATIVE_MODIFIED_FILES (5)`, any further modification—even across multiple resumed sessions or server restarts—is permanently escalated to `T2_CONSEQUENTIAL`, requiring explicit user approval.

---

## 4. Durable Workspace Snapshot Engine

The `WorkspaceSnapshotEngine` ensures complete rollback safety across unexpected crashes, agent failures, or malicious file corruptions.

- **Manifest Storage:** Every task maintains a durable manifest at `.aiva_snapshots/<task_id>/manifest.json`.
- **Pre-Modification Verification:** Before any file write or overwrite, the snapshot engine records:
  - Original relative and absolute path.
  - Pre-modification SHA-256 hash.
  - Pre-modification file size.
  - Backup file stored in `.aiva_snapshots/<task_id>/<file_hash>.bak`.
- **Durable Rollback:** When `rollback_task_modifications(task_id)` is invoked, it hydrates the snapshot state directly from the disk manifest, verifies backup file integrity, restores the original contents, and prunes newly created untracked files.

---

## 5. Normalized Command Evaluation & Evasion Neutralization

Adversarial testing demonstrated that command-based rules could be evaded using PowerShell argument syntax variations and character escaping. Phase 1.6 implements a rigorous normalization pipeline prior to policy classification:

1. **Backtick Stripping:** Backtick escape characters (`` ` ``) inserted into commands (e.g., `r`e`m`o`v`e-i`t`e`m`) are removed before pattern matching.
2. **Unified Flag Parsing:** Both hyphen (`-`) and slash (`/`) command argument prefixes are supported:
   ```regex
   [\-\/](?:encodedcommand|encoded|enc|en|e)\s+([A-Za-z0-9+/=]+)
   ```
3. **Recursive Base64 Decoding:** When an encoded payload is identified, it is decoded from UTF-16LE / UTF-8, stripped of internal backticks, and recursively analyzed through the classification engine.
4. **Alias Resolution:** PowerShell destructive aliases (`ri`, `rd`, `rmdir`, `del`, `erase`, `saps`, `kill`) are mapped to canonical destructive operations and classified as `T2_CONSEQUENTIAL`.

---

## 6. Windows Device & Filesystem Hardening

Under Windows, special device namespaces can cause hangs, denial-of-service, or data interception if written to.
The `WINDOWS_RESERVED_NAMES` list now strictly forbids:
- Reserved devices: `CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`, `LPT1`-`LPT9`.
- Console stream handles: `CONIN$`, `CONOUT$`, `CONIN`, `CONOUT`.
- NTFS Alternate Data Streams: Paths containing `:` stream delimiters.

Any access attempt targeting these paths is immediately classified as `T3_RESTRICTED` and permanently blocked.

---

## 7. Structured Credential Sanitization Pipeline

To prevent credential leakage into task persistence, log files, SSE feeds, or user approval prompts, the `SecurityApprovalPolicy` enforces structured redaction on:
1. **HTTP Basic Auth:** `Authorization:\s*Basic\s+[A-Za-z0-9+/=]+` -> `Authorization: Basic [REDACTED_SECRET]`
2. **HTTP Bearer Tokens:** `Authorization:\s*Bearer\s+([A-Za-z0-9_\-\.]+)` -> `Authorization: Bearer [REDACTED_TOKEN]`
3. **Inline CLI Credentials:** `--password <val>`, `-p <val>`, `password=<val>`, `passwd=<val>` -> `[REDACTED_SECRET]`
4. **Cloud & Cryptographic Keys:** `PRIVATE_KEY_ID`, `KEY_ID`, `ACCESS_KEY`, `BEGIN PRIVATE KEY`

---

## 8. Sound Objective Verification Architecture

Phase 1.5 identified a critical false positive in the verification gate: tasks that had a constructive objective (e.g. "Create a tool to calculate Fibonacci numbers") were marked as `VERIFIED` even if the agent only performed read-only queries and wrote zero code or artifacts.

Phase 1.6 upgrades `GeneralVerificationGate`:
- **Constructive Intent Detection:** Recognizes keywords (`build`, `create`, `implement`, `fix`, `repair`, `write`, `compile`, `deploy`, `setup`).
- **Proof of Modification Check:** If an agent executes a constructive task and produces 0 file modifications and 0 workspace artifacts, verification is definitively rejected (`STATUS_FAILED`).

---

## 9. Architectural Verification & Zero-Bypass Confirmation

| Finding ID | Attack Surface | Vulnerability Type | Phase 1.6 Architectural Resolution | Verification Result |
| :--- | :--- | :--- | :--- | :--- |
| **SEC15-01** | `/api/plan/execute` | Remote Code Execution | Raw shell dispatch removed; HTTP 403 gateway block enforced. | **REMEDIATED (PASS)** |
| **SEC15-02** | `/api/remote-exec` (EXECUTE_PLAN) | Remote Code Execution | Plan execution steps gated; shell actions blocked HTTP 403. | **REMEDIATED (PASS)** |
| **SEC15-03** | PowerShell Parser | Flag Evasion (`/enc`) | Unified slash/hyphen pattern matcher with sub-command decoding. | **REMEDIATED (PASS)** |
| **SEC15-04** | PowerShell Parser | Abbreviation (`-en`) | Comprehensive abbreviation regex pattern matching. | **REMEDIATED (PASS)** |
| **SEC15-05** | PowerShell Parser | Backtick Obfuscation | Pre-parsing backtick neutralization before keyword checks. | **REMEDIATED (PASS)** |
| **SEC15-06** | Snapshot Engine | Crash/Restart Rollback | Durable disk manifest (`manifest.json`) with SHA-256 validation. | **REMEDIATED (PASS)** |
| **SEC15-07** | Circuit Breaker | Task Resume Evasion | Durable `TaskSecurityStore` on disk tracking lifetime modifications. | **REMEDIATED (PASS)** |
| **SEC15-08** | Filesystem Policy | Windows Console Bypass | Inclusion of `CONIN$`, `CONOUT$` in `WINDOWS_RESERVED_NAMES`. | **REMEDIATED (PASS)** |
| **SEC15-09** | Log/Approval Store | HTTP Basic Auth Leak | Regex sanitization replacing Basic auth tokens with `[REDACTED_SECRET]`. | **REMEDIATED (PASS)** |
| **SEC15-10** | Log/Approval Store | Key ID Leakage | Regex masking covering `PRIVATE_KEY_ID`, `KEY_ID`, `ACCESS_KEY`. | **REMEDIATED (PASS)** |
| **SEC15-11** | Verification Gate | False Positive Completion | Sound constructive intent gate rejecting zero-modification runs. | **REMEDIATED (PASS)** |

---

## 10. Conclusion

Phase 1.6 delivers a hardened, zero-bypass execution perimeter. By combining durable on-disk state, capability-scoped access tokens, normalized input inspection, and sound verification gates, AIVA provides ironclad security guarantees that withstand adversarial attack vectors across restarts, crashes, and syntax evasion attempts.
