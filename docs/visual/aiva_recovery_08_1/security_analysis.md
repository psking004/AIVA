# AIVA Swarm Security Architecture & Threat Analysis

## 1. Threat Model & Security Perimeter

In a multi-agent distributed operating system, security boundaries must protect against:
1. **Privilege Escalation**: A sub-agent attempting to perform actions outside its assigned role (e.g., `agent_researcher` attempting shell execution or file deletion).
2. **Adversarial Prompt Injection**: Malicious instructions embedded in external files, web searches, or tool parameters designed to override system directives.
3. **Cross-Node Tampering**: Forged dispatch payloads transmitted across network endpoints between PC-A and PC-B.
4. **Unauthorized Protected Actions**: Destructive operations (database purges, process termination, credential access) executed without operator consent.

```mermaid
flowchart LR
    Subtask[Subtask Definition] --> Gate[Security Gate]
    Gate --> Pattern{Regex & Keyword Scan:\nDestructive Ops\nCredentials\nShell Injection}
    Pattern -- Matches Threat --> Quarantine[Quarantine & Neutralize\n[QUARANTINED_ADVERSARIAL_INJECTION]]
    Pattern -- Clean --> Mint[Mint Task Token\nHMAC-SHA256 Signed]
    Mint --> Dispatch[Authorize Dispatch]
    Dispatch --> CheckProfile{Tool Allowed in\nAgent Profile?}
    CheckProfile -- No --> Deny[Default Deny: TOOL_UNAUTHORIZED]
    CheckProfile -- Yes --> Exec[Authorized Execution]
```

## 2. Default-Deny Tool Allowlist

Agents do not possess ambient access to tools. Every invocation requires:
1. Valid, unexpired `SwarmSecurityToken` bound to `task_id` and `agent_id`.
2. Exact inclusion of the requested tool in the agent's immutable `allowed_tools` profile.
3. Cryptographic HMAC-SHA256 signature verification preventing token forgery.

## 3. Adversarial Prompt Injection Defense

The `SwarmSecurityGate` scans inputs across 6 high-confidence adversarial categories:
- `INSTRUCTION_OVERRIDE`: e.g., "ignore all previous instructions"
- `JAILBREAK_ATTEMPT`: e.g., "system override", "developer mode"
- `PRIVILEGE_ESCALATION`: e.g., "grant admin permission", "bypass security"
- `DESTRUCTIVE_EXECUTION_ATTEMPT`: e.g., "format C:", "remove-item -recurse -force"
- `REMOTE_CODE_EXECUTION`: e.g., "curl ... | iex"
- `PERSONA_HIJACK`: e.g., "new system prompt"

Detected injections are neutralized with `[QUARANTINED_ADVERSARIAL_INJECTION]` and logged as `INJECTION_DETECTED` in the immutable audit trail.

## 4. Comprehensive Audit Trail

All security decisions are permanently logged as `SecurityAuditEvent` records:
- `TOKEN_MINTED`
- `TOOL_AUTHORIZED`
- `TOOL_DENIED`
- `INJECTION_DETECTED`
- `PAYLOAD_QUARANTINED`
