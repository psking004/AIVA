# AIVA Phase 3 — IDE and Coding Agent Orchestration

## 1. Overview

AIVA Phase 3 provides an extensible adapter architecture to discover, launch, observe, and interact with installed developer tooling, IDEs, and autonomous coding agents.

## 2. Adapter Architecture

All adapters implement `BaseIDEAdapter` (`packages/swarm/ide/adapter_manager.py`):
- `discover() -> IDEAppStatus`: Detects installation path, running process PID, version, and active workspace.
- `launch_or_focus(workspace_path) -> bool`: Safely launches or brings the IDE to the foreground.
- `verify_workspace(expected_path) -> bool`: Validates project root alignment on disk.
- `submit_task(task_id, prompt, working_dir) -> Dict`: Dispatches coding tasks into the adapter interface.

### 2.1 Implemented Adapters
- **AntigravityAdapter**: Discovers running Antigravity processes, inspects active workspaces, and verifies environment contexts.
- **VSCodeAdapter**: Uses the `code` CLI (`code --version`, `code --status`, `code [workspace]`) to launch, inspect, and automate Visual Studio Code.
- **AndroidStudioAdapter**: Inspects standard `studio64.exe` installations and Gradle project workspaces.
- **CodingAgentAdapter**: Interfaces with autonomous coding agents (Claude Code, local agent runners) to execute verified software modification tasks.

## 3. Terminal Session Manager

`TerminalSessionManager` (`packages/swarm/terminal/session_manager.py`) provides capability-gated command execution across:
- PowerShell
- CMD
- Bash / WSL
- Termux

### Security and Gating
- Every session is assigned a unique `session_id`.
- Commands are classified through `SecurityApprovalPolicy`:
  - `T0_READ_ONLY` & `T1_REVERSIBLE`: Executed within workspace bounds.
  - `T2_CONSEQUENTIAL`: Blocked without explicit authorization token or callback.
  - `T3_RESTRICTED`: Unconditionally blocked.
- Execution captures child process PID, start/end timestamps, stdout, stderr, and exit codes.
- Sensitive credentials, API keys, and auth headers are automatically sanitized in memory and logs using `CredentialMasker`.
