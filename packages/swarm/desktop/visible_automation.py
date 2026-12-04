"""AIVA Visible Desktop Automation and Verified Headless Execution.

Provides verified, visible GUI automation with active window context validation,
as well as deterministic headless execution tracking with PID, exit code,
and artifact verification.
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from packages.agent.desktop_controller import DesktopComputerController, WindowInfo
from packages.agent.security import CredentialMasker

logger = logging.getLogger("VisibleAutomation")


@dataclass
class DesktopActionEvidence:
    action_id: str = field(default_factory=lambda: f"act_{uuid.uuid4().hex[:10]}")
    action_type: str = "click"
    target_window_pattern: str = ""
    foreground_window_before: str = ""
    foreground_window_after: str = ""
    success: bool = False
    duration_sec: float = 0.0
    screenshot_path: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action_id": self.action_id,
            "action_type": self.action_type,
            "target_window_pattern": self.target_window_pattern,
            "foreground_window_before": self.foreground_window_before,
            "foreground_window_after": self.foreground_window_after,
            "success": self.success,
            "duration_sec": round(self.duration_sec, 3),
            "screenshot_path": self.screenshot_path,
            "details": self.details,
            "error": self.error,
        }


@dataclass
class HeadlessExecutionReceipt:
    task_id: str
    pid: Optional[int]
    command: str
    exit_code: int
    duration_sec: float
    stdout: str
    stderr: str
    produced_artifacts: List[str] = field(default_factory=list)
    verified: bool = False
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "pid": self.pid,
            "command": CredentialMasker.sanitize(self.command),
            "exit_code": self.exit_code,
            "duration_sec": round(self.duration_sec, 3),
            "stdout": CredentialMasker.sanitize(self.stdout[:2000]),
            "stderr": CredentialMasker.sanitize(self.stderr[:2000]),
            "produced_artifacts": self.produced_artifacts,
            "verified": self.verified,
            "error": self.error,
        }


class VisibleDesktopAutomator:
    """Safely automates visible GUI interactions on the desktop with strict context verification."""

    def __init__(self, controller: Optional[DesktopComputerController] = None):
        self.controller = controller or DesktopComputerController()

    def execute_guarded_click(
        self,
        x: int,
        y: int,
        expected_window_substring: str,
        take_screenshot: bool = True,
    ) -> DesktopActionEvidence:
        """Executes a click only after confirming the expected window is active."""
        start_time = time.time()
        fg_before = self.controller.get_foreground_window_title() or ""

        # Validate active context
        if expected_window_substring.lower() not in fg_before.lower():
            # Attempt to bring to front
            focused = self.controller.focus_window(expected_window_substring)
            focused_ok = focused if isinstance(focused, bool) else (focused.get("success", False) if isinstance(focused, dict) else False)
            if not focused_ok:
                return DesktopActionEvidence(
                    action_type="guarded_click",
                    target_window_pattern=expected_window_substring,
                    foreground_window_before=fg_before,
                    foreground_window_after=self.controller.get_foreground_window_title() or "",
                    success=False,
                    duration_sec=time.time() - start_time,
                    error=f"Foreground window '{fg_before}' does not match expected '{expected_window_substring}' and focus failed.",
                )

        # Perform click
        click_res = self.controller.click_coordinate(x, y)
        time.sleep(0.1)
        fg_after = self.controller.get_foreground_window_title() or ""

        screenshot_path = None
        if take_screenshot:
            screenshot_path = self.controller.capture_screen()

        return DesktopActionEvidence(
            action_type="guarded_click",
            target_window_pattern=expected_window_substring,
            foreground_window_before=fg_before,
            foreground_window_after=fg_after,
            success=click_res.get("success", False),
            duration_sec=time.time() - start_time,
            screenshot_path=screenshot_path,
            details={"x": x, "y": y},
        )

    def execute_guarded_type(
        self,
        text: str,
        expected_window_substring: str,
        press_enter: bool = True,
    ) -> DesktopActionEvidence:
        """Types text only when the target window is verified in the foreground."""
        start_time = time.time()
        fg_before = self.controller.get_foreground_window_title() or ""

        if expected_window_substring.lower() not in fg_before.lower():
            focused = self.controller.focus_window(expected_window_substring)
            focused_ok = focused if isinstance(focused, bool) else (focused.get("success", False) if isinstance(focused, dict) else False)
            if not focused_ok:
                return DesktopActionEvidence(
                    action_type="guarded_type",
                    target_window_pattern=expected_window_substring,
                    foreground_window_before=fg_before,
                    foreground_window_after=self.controller.get_foreground_window_title() or "",
                    success=False,
                    duration_sec=time.time() - start_time,
                    error=f"Window guard failed: '{fg_before}' != '{expected_window_substring}'",
                )

        type_res = self.controller.type_keys(text, press_enter=press_enter)
        fg_after = self.controller.get_foreground_window_title() or ""

        return DesktopActionEvidence(
            action_type="guarded_type",
            target_window_pattern=expected_window_substring,
            foreground_window_before=fg_before,
            foreground_window_after=fg_after,
            success=type_res.get("success", False),
            duration_sec=time.time() - start_time,
            details={"text_length": len(text), "press_enter": press_enter},
        )


class VerifiedHeadlessExecutor:
    """Executes background scripts, commands, and builds with PID and exit code assertions."""

    def __init__(self, workspace_root: Optional[str] = None):
        self.workspace_root = Path(workspace_root or r"C:\Users\bhara\AIVA").resolve()

    def run_headless_process(
        self,
        task_id: str,
        command: str,
        expected_output_files: Optional[List[str]] = None,
        timeout_sec: float = 30.0,
    ) -> HeadlessExecutionReceipt:
        """Runs a headless process with verifiable PID, exit code, and artifact checks."""
        start_time = time.time()
        expected_output_files = expected_output_files or []

        try:
            proc = subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                cwd=str(self.workspace_root),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            pid = proc.pid
            try:
                stdout, stderr = proc.communicate(timeout=timeout_sec)
                exit_code = proc.returncode
            except subprocess.TimeoutExpired:
                proc.kill()
                stdout, stderr = proc.communicate()
                exit_code = -1
                stderr += "\n[Process timed out]"
        except Exception as e:
            return HeadlessExecutionReceipt(
                task_id=task_id,
                pid=None,
                command=command,
                exit_code=-1,
                duration_sec=time.time() - start_time,
                stdout="",
                stderr=str(e),
                verified=False,
                error=str(e),
            )

        duration = time.time() - start_time

        # Verify artifacts
        produced = []
        all_artifacts_found = True
        for rel_path in expected_output_files:
            p = self.workspace_root / rel_path
            if p.exists() and p.stat().st_size > 0:
                produced.append(rel_path)
            else:
                all_artifacts_found = False

        verified = (exit_code == 0) and (all_artifacts_found or len(expected_output_files) == 0)

        return HeadlessExecutionReceipt(
            task_id=task_id,
            pid=pid,
            command=command,
            exit_code=exit_code,
            duration_sec=duration,
            stdout=stdout,
            stderr=stderr,
            produced_artifacts=produced,
            verified=verified,
            error=None if verified else "Execution failed exit check or artifact verification",
        )
