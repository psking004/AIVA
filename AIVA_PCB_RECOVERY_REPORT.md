# AIVA PC-B Recovery Report

**Inspection date:** 2026-12-01  
**Scope:** Read-only repository and prior local-host observations. Device identity files were not changed; services were not started or stopped.

## Identity and conflict

**Assessment: Cosmic_004 is most likely PC-B, but the identity is not authoritative. Confidence: medium.** Multiple project records identify the accessible HP Pavilion x360 (`Cosmic_004`) as PC-B, including `docs/AIVA_ADAPTIVE_INTELLIGENCE_SPECIFICATION_AND_REPORT.md:7-8`, `docs/AIVA_2_BASELINE_AUDIT.md:29-30`, and `docs/AIVA_DEPLOYMENT_REPORT.md:14-15`. Actual host inventory observed an HP Pavilion x360 14-ek1xxx with Intel i5-1335U, 16 GB RAM and Intel Iris Xe graphics.

Two identity files conflict with that evidence:

- Tracked `.aiva_node_identity.json` labels the node PC-A / `AI_POWER_NODE`, host `psking004`, device ID `device_pc_a_df25104ec306`.
- Ignored local `.aiva_pc_b_identity.json` labels PC-B / `CPU_LOCAL_NODE`, also host `psking004`, device ID `device_pc_b_ecb0dc3e073b`.

Both files have the same creation timestamp and hostname. Why they were created with the same host value is **unknown**; the evidence is consistent with copied or generated configurations on one machine but does not prove how. The currently accessible computer is historically documented as PC-B; it should not be registered or relabeled until the physical inventory and owner confirm the mapping. PC-A was unavailable in prior checks (historical address probe timed out); no inference about its current identity or hardware is made.

**Smallest safe action:** Manually confirm each physical PC's serial/hostname with the owner and compare against existing inventory, then prepare a reviewed mapping before any identity-file correction or registration. No identity change is authorized by this report.

## Runtime and local services

At the latest recorded Windows process snapshot, `AIVA.exe` was running from `C:\Users\bhara\AppData\Local\Programs\AIVA\AIVA.exe`, version `0.1.0.0`; four child processes were present. `whisper-service.py` (PID 980) and `kokoro-service.py` (PID 20504) were children of that AIVA process. This snapshot contradicts an earlier observation where no AIVA process was running. The services were not independently active in the latest snapshot: their parent was Electron. This explains how Kokoro and Whisper can appear as separate processes without indicating a separate gateway runtime.

The latest recorded local endpoint observations showed port 5050 open (HTTP 200), port 5051 closed, and Ollama port 11434 closed. Thus the local voice/helper endpoint and the Python task gateway are distinct. Ollama availability cannot be inferred from Kokoro/Whisper activity.

`apps/desktop/main.js:2705-2710` starts the desktop's speech/Whisper/Kokoro helper processes; there is no reference there to `scripts/run_distributed_cluster.py` or a Python task gateway. The gateway implementation is `packages/swarm/nodes/gateway.py`; `scripts/run_distributed_cluster.py:49-60` constructs and starts it on port 5051. The observed closed port and absent runner linkage mean the Python gateway was not shown active at the time of the prior check.

## Authority and compatibility

Render's live production authority is the NestJS service. Its `backend/src/ai/ai.controller.ts` exposes authenticated fabric registration, heartbeat, task polling and task completion/receipt routes, protected by `DeviceAuthGuard`. The Python gateway is a separate local implementation with register, heartbeat, poll and receipt endpoints under `packages/swarm/nodes/gateway.py`; it is not shown as deployed in the Render service inventory. Android currently targets that Python gateway for node lifecycle/task work, so it is not integrated with the confirmed Render NestJS authority for those operations.

The smallest architecture-preserving path is to declare NestJS the cloud registry and conversation authority, then decide explicitly whether the local Python gateway is retired or retained behind an authenticated adapter. Do not run both as competing authorities and do not register a duplicate node.

## Findings and confidence

| Finding | Evidence | Confidence | Smallest safe corrective action |
|---|---|---|---|
| Cosmic_004 is likely PC-B | Host inventory plus several historical project docs | Medium | Confirm physical serial/hostname mapping with owner. |
| Identity files both claim `psking004` | Tracked and ignored identity JSON files; values inspected locally without modifying | High | Resolve provenance before editing either file. |
| Kokoro/Whisper were children of Electron at latest snapshot | Process parent and executable inspection | High for that snapshot | Keep runtime ownership documented; no process change needed for diagnosis. |
| Python gateway was not listening at prior check | Port 5051 closed and runner not linked to Electron startup | Medium-high, time-specific | If later authorized, observe gateway status independently; do not equate Ollama/helper process with gateway. |
| NestJS is production authority; Python gateway is separate/local | Render inventory and source/deployment configuration | High | Decide one authority and integration boundary before implementation. |

## Blockers to independent PC-B operation

- Node identity does not match the observed host and conflicts with the PC-A file.
- The Python gateway needed by Android task polling was not active at the observed time.
- Local Ollama was not reachable at the observed time.
- Cloud conversation requires a valid user/device bearer authentication path; successful chat was not tested.
- Current evidence is a timestamped snapshot, not a guarantee of present process state.

No code, identity, service, or deployment changes were made.
