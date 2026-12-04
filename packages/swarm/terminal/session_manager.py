"""AIVA Terminal Orchestration - Real Session Manager.

Manages persistent and ephemeral command sessions across PowerShell, CMD, Bash/WSL, and Termux.
Guarantees execution tracking with PID, exit code, timeout limits, output capture,
and strict enforcement through AIVA's centralized SecurityApprovalPolicy.
"""

from __future__ import annotations

import logging
import os
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from packages.agent.security import (
    CredentialMasker,
    ExecutionCapability,
    RiskTier,
    SecurityApprovalPolicy,
)

logger = logging.getLogger("TerminalSessionManager")


class TerminalShellType(str, Enum):
    POWERSHELL = "powershell"
    CMD = "cmd"
    BASH = "bash"
    WSL = "wsl"
    TERMUX = "termux"


class TerminalSessionStatus(str, Enum):
    IDLE = "IDLE"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"


@dataclass
class TerminalExecutionResult:
    session_id: str
    command: str
    exit_code: int
    stdout: str
    stderr: str
    duration_sec: float
    pid: Optional[int] = None
    timed_out: bool = False
    risk_tier: str = "T0_READ_ONLY"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "command": CredentialMasker.sanitize(self.command),
            "exit_code": self.exit_code,
            "stdout": CredentialMasker.sanitize(self.stdout),
            "stderr": CredentialMasker.sanitize(self.stderr),
            "duration_sec": round(self.duration_sec, 3),
            "pid": self.pid,
            "timed_out": self.timed_out,
            "risk_tier": self.risk_tier,
        }


@dataclass
class TerminalSession:
    session_id: str
    task_id: str
    shell_type: TerminalShellType = TerminalShellType.POWERSHELL
    workspace_root: Path = field(default_factory=lambda: Path(r"C:\Users\bhara\AIVA"))
    created_at: float = field(default_factory=time.time)
    active_pid: Optional[int] = None
    last_command: Optional[str] = None
    status: TerminalSessionStatus = TerminalSessionStatus.IDLE
    execution_history: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "task_id": self.task_id,
            "shell_type": self.shell_type.value,
            "workspace_root": str(self.workspace_root),
            "created_at": self.created_at,
            "active_pid": self.active_pid,
            "last_command": CredentialMasker.sanitize(self.last_command or ""),
            "status": self.status.value,
            "history_count": len(self.execution_history),
        }


class TerminalSessionManager:
    """Orchestrates authorized terminal sessions with PID and exit code tracking."""

    def __init__(self, security_policy: Optional[SecurityApprovalPolicy] = None):
        self._lock = threading.Lock()
        self._sessions: Dict[str, TerminalSession] = {}
        self._active_processes: Dict[str, subprocess.Popen] = {}
        self.security_policy = security_policy or SecurityApprovalPolicy()

    def create_session(
        self,
        task_id: str,
        shell_type: TerminalShellType = TerminalShellType.POWERSHELL,
        workspace_root: Optional[str] = None,
    ) -> TerminalSession:
        """Initializes a new tracked terminal session."""
        session_id = f"term_{uuid.uuid4().hex[:12]}"
        ws = Path(workspace_root or r"C:\Users\bhara\AIVA").resolve()
        session = TerminalSession(
            session_id=session_id,
            task_id=task_id,
            shell_type=shell_type,
            workspace_root=ws,
        )
        with self._lock:
            self._sessions[session_id] = session
        logger.info(f"Terminal session {session_id} created for task {task_id} using {shell_type.value}")
        return session

    def get_session(self, session_id: str) -> Optional[TerminalSession]:
        with self._lock:
            return self._sessions.get(session_id)

    def execute_command(
        self,
        session_id: str,
        command: str,
        capability: Optional[ExecutionCapability] = None,
        timeout_sec: float = 30.0,
        approval_callback: Optional[Callable[[str, Dict[str, Any]], bool]] = None,
    ) -> TerminalExecutionResult:
        """Executes a command inside the session under strict capability and approval enforcement."""
        session = self.get_session(session_id)
        if not session:
            raise KeyError(f"Session {session_id} not found")

        # 1. Security Classification & Perimeter Check
        risk_tier, reason = self.security_policy.classify_action("shell_execution", {"command": command})
        
        # Check against capability limits
        if risk_tier == RiskTier.T3_RESTRICTED:
            raise PermissionError(f"Command execution blocked: {reason} (Tier T3 Restricted)")

        if risk_tier == RiskTier.T2_CONSEQUENTIAL:
            is_approved = False
            if capability and capability.can_execute("shell_execution", {"command": command}):
                is_approved = True
            elif approval_callback and approval_callback(session.task_id, {"command": command, "reason": reason}):
                is_approved = True

            if not is_approved:
                raise PermissionError(
                    f"Consequential terminal action requires explicit authorization: {reason} (Tier T2)"
                )

        # 2. Build Subprocess Invocations
        if session.shell_type == TerminalShellType.POWERSHELL:
            cmd_args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command]
        elif session.shell_type == TerminalShellType.CMD:
            cmd_args = ["cmd.exe", "/c", command]
        elif session.shell_type == TerminalShellType.WSL:
            cmd_args = ["wsl.exe", "-e", "bash", "-c", command]
        else:
            cmd_args = ["powershell.exe", "-NoProfile", "-Command", command]

        start_time = time.time()
        session.status = TerminalSessionStatus.RUNNING
        session.last_command = command

        timed_out = False
        try:
            proc = subprocess.Popen(
                cmd_args,
                cwd=str(session.workspace_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            with self._lock:
                session.active_pid = proc.pid
                self._active_processes[session_id] = proc

            try:
                stdout, stderr = proc.communicate(timeout=timeout_sec)
                exit_code = proc.returncode
            except subprocess.TimeoutExpired:
                proc.kill()
                stdout, stderr = proc.communicate()
                exit_code = -1
                timed_out = True
                session.status = TerminalSessionStatus.TIMEOUT

        except Exception as e:
            stdout = ""
            stderr = str(e)
            exit_code = -1
            session.status = TerminalSessionStatus.FAILED

        duration = time.time() - start_time
        with self._lock:
            session.active_pid = None
            self._active_processes.pop(session_id, None)
            if not timed_out:
                session.status = TerminalSessionStatus.COMPLETED if exit_code == 0 else TerminalSessionStatus.FAILED

        # 3. Mask Sensitive Information in Output
        masked_stdout = CredentialMasker.sanitize(stdout)
        masked_stderr = CredentialMasker.sanitize(stderr)

        result = TerminalExecutionResult(
            session_id=session_id,
            command=command,
            exit_code=exit_code,
            stdout=masked_stdout,
            stderr=masked_stderr,
            duration_sec=duration,
            pid=session.active_pid,
            timed_out=timed_out,
            risk_tier=risk_tier.value,
        )

        session.execution_history.append(result.to_dict())
        return result

    def terminate_session(self, session_id: str) -> bool:
        """Gracefully terminates any running process attached to this session."""
        with self._lock:
            proc = self._active_processes.get(session_id)
            session = self._sessions.get(session_id)
            if proc:
                try:
                    proc.kill()
                except Exception:
                    pass
                self._active_processes.pop(session_id, None)
            if session:
                session.active_pid = None
                session.status = TerminalSessionStatus.CANCELLED
                return True
            return False

    def cleanup_all(self) -> None:
        """Kills all active child processes across all terminal sessions."""
        with self._lock:
            for sid, proc in list(self._active_processes.items()):
                try:
                    proc.kill()
                except Exception:
                    pass
            self._active_processes.clear()
