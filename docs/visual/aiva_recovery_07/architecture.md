# AIVA Distributed Execution Core: Architecture Specification

**Milestone:** Recovery 07 — Distributed Execution Core  
**Date:** November 20, 2026  
**Status:** Implemented & Verified on PC-B; Provisioning Package Prepared for PC-A

---

## 1. System Overview

AIVA Recovery 07 replaces the disconnected, blind execution pathways identified during the reality audit with an authenticated, observable, and verifiable distributed execution system.

The core architecture decouples execution from the Android microphone lifecycle, providing an autonomous substrate for task orchestration across physical nodes (PC-A and PC-B).

```mermaid
flowchart TD
    subgraph Clients["AIVA Clients"]
        CLI["Observability CLI (cli.py)"]
        Mobile["Android Mobile Client (apps/mobile)"]
        Web["Web / Desktop App (apps/web)"]
    end

    subgraph GatewayLayer["AIVA Task Gateway (Port 5051)"]
        GW["Task Gateway (gateway.py)"]
        SSEBus["Task Event Bus & SSE Broadcaster (event_bus.py)"]
    end

    subgraph OrchestratorLayer["Task Orchestration & Verification"]
        Orch["Task Orchestrator (orchestrator.py)"]
        Registry["Node Registry & Heartbeat Monitor"]
        Sec["Security Manager (auth.py)"]
        Verifier["Independent Task Verifier (verifier.py)"]
    end

    subgraph NodeLayer["Physical Compute Nodes (Port 5052)"]
        subgraph PCB["PC-B (BHARATH-PC / 10.16.177.59)"]
            AgentB["PC-B Node Agent (node_agent.py)"]
            AdaptersB["Adapters: App Launch, SysInfo, Files"]
            LocalOSB["Windows 11 OS Table & C:\AIVA_Workspace"]
        end

        subgraph PCA["PC-A (psking004 / 10.16.177.194)"]
            AgentA["PC-A Standalone Agent (standalone_pc_a_agent.py)"]
            AdaptersA["Adapters: App Launch, SysInfo, Files"]
            LocalOSA["Windows OS Table & Local Workspace"]
        end
    end

    %% Client Interactions
    CLI -->|HTTP POST /tasks/dispatch| GW
    CLI -->|GET /events SSE Stream| SSEBus
    Mobile -->|REST Execution| GW

    %% Gateway to Orchestrator
    GW --> Orch
    Orch --> Registry
    Orch --> Sec
    Orch -->|Publish Lifecycle Events| SSEBus

    %% Dispatch to Nodes
    Orch -->|Authenticated HTTP POST /tasks/execute| AgentB
    Orch -.->|Authenticated HTTP POST /tasks/execute| AgentA

    %% Node Execution
    AgentB --> AdaptersB --> LocalOSB
    AgentA -.-> AdaptersA -.-> LocalOSA

    %% Receipts & Verification
    AdaptersB -->|Execution Receipt| Orch
    AdaptersA -.->|Execution Receipt| Orch
    Orch -->|Receipt & Task Params| Verifier
    Verifier -->|Query Process Table / Disk| LocalOSB
    Verifier -->|Verification Verdict| Orch
```

---

## 2. Key Architecture Components

### A. AIVA Task Gateway (`gateway.py`)
- **Port:** `5051`
- **Protocol:** HTTP REST + Server-Sent Events (`text/event-stream`).
- **Endpoints:**
  - `GET /health`: Cluster health, active nodes count.
  - `GET /nodes`: List registered nodes, capabilities, latency, and workloads.
  - `POST /nodes/register`: Authenticated node registration endpoint.
  - `POST /tasks/dispatch`: Submit tasks for capability routing, execution, and verification.
  - `GET /events`: Persistent Server-Sent Events stream delivering live task state transitions.

### B. Task Orchestrator & Node Registry (`orchestrator.py`)
- **Node Registry:** Maintains node identities (`aiva-node-pc-a`, `aiva-node-pc-b`), last seen heartbeats, active workloads, and supported capabilities.
- **Routing Engine:**
  - **Explicit Routing:** When the client specifies `--target pc-a` or `--target pc-b`, the task strictly targets that physical node. If the node is offline or unregistered, it **truthfully fails with `ROUTING_FAILED`** rather than silently redirecting to another machine.
  - **Capability-Aware Auto Routing:** When target is `auto`, selects the least-loaded online node supporting the requested capability.
- **Heartbeat Monitor:** Daemon thread polling nodes every 10 seconds; marks nodes offline if uncontactable for $>30$ seconds.

### C. Node Agent Runtime (`node_agent.py` & `standalone_pc_a_agent.py`)
- **Port:** `5052`
- **Protocol:** Authenticated HTTP REST.
- **Zero Heavy Dependencies:** Written using Python standard library (`http.server.ThreadingHTTPServer`, `subprocess`, `platform`, `hashlib`, `hmac`) with optional `psutil` acceleration.
- **Security Perimeter:** Enforces token verification, timestamp replay defense, duplicate request idempotency, capability whitelists, and path sandboxing.

### D. Safe Real Execution Adapters (`adapters.py`)
- **Adapter A (`application_launch`):** Discovers and launches approved Windows executables (`notepad.exe`, `calc.exe`). Spawns detached processes, captures true PID and start time, and verifies the PID is running in the OS process table before generating a receipt.
- **Adapter B (`system_info`):** Queries live platform details (hostname, Windows version, CPU cores, RAM total/available, workspace disk usage).
- **Adapter C (`file_operations`):** Strictly sandboxed file operations (`create_file`, `read_file`, `delete_file`) constrained to `C:\AIVA_Workspace`. Rejects path traversal (`../`) and absolute paths outside the boundary.

### E. Independent Task Verifier (`verifier.py`)
- **Separation of Concerns:** Operates independently of the executor's success claim.
- **Process Verification:** Queries the OS process table (`psutil` / `tasklist`) for the reported PID and verifies the process name matches the approved binary.
- **File Verification:** Checks physical file existence on disk, verifies exact file contents, validates size and SHA-256 hash, and verifies file absence after deletion.
- **Invariant Schema Verification:** Validates diagnostic schemas and data types.

### F. Task Event Stream & SSE Broadcaster (`event_bus.py`)
- **Event Bus:** Thread-safe pub/sub engine distributing lifecycle events to connected clients.
- **History Buffer:** Retains the last 500 events in memory to allow seamless client reconnection with `Last-Event-ID`.
- **Event Persistence:** Appends JSON-formatted events to `docs/visual/swarm-events.json` or task logs.

---

## 3. Task Lifecycle Diagram

```mermaid
stateDiagram-v2
    [*] --> CREATED: Task submitted to Gateway
    CREATED --> ASSIGNED: Target node resolved (explicit or auto)
    ASSIGNED --> DISPATCHED: HTTP POST sent to Node Agent
    DISPATCHED --> ACKNOWLEDGED: Node Agent validates token & accepts
    ACKNOWLEDGED --> EXECUTING: Adapter runs task locally
    EXECUTING --> COMPLETED: Node returns ExecutionReceipt
    EXECUTING --> FAILED: Execution error or timeout
    COMPLETED --> VERIFYING: Decoupled verifier inspects OS state
    VERIFYING --> VERIFIED: Process/Disk evidence confirmed
    VERIFYING --> VERIFICATION_FAILED: State discrepancy detected
    VERIFIED --> [*]
    FAILED --> [*]
    VERIFICATION_FAILED --> [*]
```

---

## 4. Node Architecture Diagram

```mermaid
classDiagram
    class NodeIdentity {
        +string node_id
        +string name
        +string hostname
        +string platform
        +string runtime_version
        +string status
        +string transport_url
        +float last_heartbeat
        +int current_workload
        +List capabilities
    }

    class TaskRequest {
        +string task_id
        +string request_id
        +string issued_by
        +string target_node
        +string capability
        +string action
        +dict parameters
        +int timeout_seconds
        +float issued_at
    }

    class ExecutionReceipt {
        +string task_id
        +string request_id
        +string node_id
        +string action
        +string status
        +float started_at
        +float completed_at
        +dict result
        +dict evidence
        +string error
    }

    class VerificationVerdict {
        +string task_id
        +string node_id
        +bool verified
        +string status
        +List checks_passed
        +List checks_failed
        +dict evidence
        +string audit_notes
    }

    TaskRequest --> NodeIdentity : targeted to
    TaskRequest --> ExecutionReceipt : produces
    ExecutionReceipt --> VerificationVerdict : validated by
```
