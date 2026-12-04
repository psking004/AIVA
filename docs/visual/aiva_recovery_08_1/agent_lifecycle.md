# AIVA Specialist Agent Lifecycle & Runtime Specification

## 1. Agent State Machine

Specialist agents in the Swarm Orchestration Core transition between discrete availability and execution states governed by thread-safe atomic operations.

```mermaid
stateDiagram-v2
    [*] --> IDLE: Seeding / Registration
    IDLE --> BUSY: acquire_workload() [workload > 0]
    BUSY --> BUSY: acquire_workload() [workload < max_concurrency]
    BUSY --> IDLE: release_workload() [workload == 0]
    IDLE --> OFFLINE: set_availability(OFFLINE)
    BUSY --> OFFLINE: set_availability(OFFLINE)
    OFFLINE --> IDLE: set_availability(IDLE)
    
    state ExecutionStatus {
        READY --> EXECUTING: acquire_workload()
        EXECUTING --> READY: release_workload(success=True)
        EXECUTING --> ERROR: Repeated Failures (>5 failures, <20% success)
        ERROR --> READY: Manual Reset / Self-Repair
    }
```

## 2. Catalog of 14 Specialist Agents

| Agent ID | Role | Supported Capabilities | Tools Allowed | Max Concurrency |
|---|---|---|---|:---:|
| `agent_strategic_planner` | Strategic Planner | `planning`, `strategic_planning` | `read_file`, `list_files`, `search_code` | 2 |
| `agent_researcher` | Codebase Researcher | `research`, `gpu_compute` | `read_file`, `list_files`, `search_code`, `web_search` | 2 |
| `agent_architect` | System Architect | `architecture`, `architecture_design` | `read_file`, `list_files` | 2 |
| `agent_coder` | Coding Specialist | `coding`, `code_generation`, `gpu_compute`, `cuda_acceleration` | `create_file`, `modify_file`, `read_file`, `format_code` | 3 |
| `agent_debugger` | Debugging Specialist | `debugging`, `coding` | `read_file`, `modify_file`, `search_code`, `run_tests` | 2 |
| `agent_tester` | Test Engineer | `testing`, `test_engineering` | `run_tests`, `read_file`, `create_file` | 2 |
| `agent_security` | Security Auditor | `security`, `security_audit`, `system_info` | `read_file`, `search_code`, `audit_tool` | 2 |
| `agent_desktop` | Desktop Automation | `desktop`, `application_launch` | `launch_app`, `get_ui_tree`, `mouse_click`, `key_input` | 1 |
| `agent_voice` | Voice Assistant | `voice` | `record_audio`, `transcribe_audio`, `synthesize_speech` | 1 |
| `agent_android` | Android Bridge | `android` | `adb_command`, `screen_capture`, `app_intent` | 1 |
| `agent_infra` | Infrastructure Supervisor | `infrastructure`, `process_supervision`, `system_info` | `list_processes`, `get_system_info`, `execute_command` | 2 |
| `agent_deployment` | Deployment Manager | `deployment` | `build_package`, `verify_bundle` | 1 |
| `agent_reviewer` | Code Reviewer | `review`, `code_review` | `read_file`, `diff_files` | 2 |
| `agent_memory` | Adaptive Memory | `memory` | `query_vector_store`, `store_fact`, `read_context` | 2 |

## 3. Workload Acquisition & Release Protocol

1. **Atomic Acquisition**:
   - `acquire_workload(agent_id)` checks `can_accept_workload()` under an `RLock`.
   - Requires `availability in (IDLE, BUSY)` and `execution_status != ERROR`.
   - Enforces `current_workload < max_concurrency`.
   - On success, increments `current_workload`, updates status to `EXECUTING`, and marks `BUSY`.
   - Returns `False` when at capacity (no silent overload).

2. **Atomic Release & Health Telemetry**:
   - `release_workload(agent_id, success, duration_seconds, error)` decrements `current_workload`.
   - When `current_workload == 0`, transitions agent back to `IDLE` and `READY`.
   - Accumulates running average latency, success/failure counts, and timestamp freshness.
   - Automatically trips circuit-breaker to `ERROR` status if consecutive failure threshold is exceeded.
