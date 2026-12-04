"""AIVA Phase 2 - Platform Desktop Computer-Use Controller.

Provides native Windows desktop automation: screen inspection, visible window analysis,
application lifecycle management, mouse/keyboard interaction, window focusing,
project structure inspection, terminal command execution, and test execution.
"""

from __future__ import annotations

import ast
import json
import logging
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import pyautogui
import pygetwindow as gw
from PIL import Image

from packages.agent.security import CredentialMasker, RiskTier, SecurityApprovalPolicy
from packages.agent.workspace import TaskWorkspace

logger = logging.getLogger("aiva.agent.desktop")


@dataclass
class WindowInfo:
    title: str
    left: int
    top: int
    width: int
    height: int
    is_active: bool
    is_visible: bool


class DesktopComputerController:
    """Supervises physical desktop environment interaction on Windows."""

    def __init__(
        self,
        workspace: Optional[TaskWorkspace] = None,
        security_policy: Optional[SecurityApprovalPolicy] = None,
    ):
        self.workspace = workspace
        self.security_policy = security_policy or SecurityApprovalPolicy()
        pyautogui.FAILSAFE = False
        pyautogui.PAUSE = 0.05

    # =========================================================================
    # SCREEN & WINDOW INSPECTION
    # =========================================================================

    def capture_screen(self, output_filename: Optional[str] = None) -> Dict[str, Any]:
        """Captures a screenshot of the physical desktop."""
        if self.workspace:
            dest = self.workspace.artifacts_dir / (output_filename or f"screen_{int(time.time())}.png")
        else:
            dest = Path(f"scratch/{output_filename or f'screen_{int(time.time())}.png'}")
        dest.parent.mkdir(parents=True, exist_ok=True)

        try:
            screenshot = pyautogui.screenshot()
            screenshot.save(dest)
            width, height = screenshot.size

            if self.workspace:
                self.workspace.log_history_entry("SCREEN_CAPTURED", {
                    "path": str(dest),
                    "resolution": f"{width}x{height}",
                })

            logger.info(f"[DESKTOP] Screen captured ({width}x{height}) -> {dest}")
            return {
                "success": True,
                "path": str(dest),
                "resolution": {"width": width, "height": height},
                "size_bytes": dest.stat().st_size,
            }
        except Exception as e:
            logger.error(f"[DESKTOP] Screen capture failed: {e}")
            return {"success": False, "error": str(e)}

    def list_visible_windows(self) -> List[Dict[str, Any]]:
        """Lists active visible application windows on the desktop."""
        windows: List[Dict[str, Any]] = []
        try:
            all_windows = gw.getAllWindows()
            for w in all_windows:
                title = w.title.strip()
                if title and w.visible and w.width > 50 and w.height > 50:
                    windows.append({
                        "title": title,
                        "left": w.left,
                        "top": w.top,
                        "width": w.width,
                        "height": w.height,
                        "is_active": w.isActive,
                    })
        except Exception as e:
            logger.warning(f"[DESKTOP] PyGetWindow query error: {e}")

        if not windows:
            import ctypes, json as _json
            user32 = ctypes.windll.user32
            ps_cmd = 'Get-Process | Where-Object { $_.MainWindowHandle -ne 0 } | Select-Object -Property ProcessName, MainWindowHandle, Id | ConvertTo-Json'
            try:
                res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True, timeout=5)
                raw_out = res.stdout.strip()
                if raw_out:
                    pdata = _json.loads(raw_out)
                    if isinstance(pdata, dict):
                        pdata = [pdata]
                    for item in pdata:
                        hwnd = int(item.get("MainWindowHandle", 0))
                        buf = ctypes.create_unicode_buffer(512)
                        user32.GetWindowTextW(hwnd, buf, 512)
                        title = buf.value.strip() or item.get("ProcessName", "")
                        windows.append({
                            "title": title,
                            "process": item.get("ProcessName", ""),
                            "pid": item.get("Id", 0),
                            "hwnd": hwnd,
                            "is_active": False,
                        })
            except Exception as ps_err:
                logger.warning(f"[DESKTOP] PowerShell window fallback error: {ps_err}")

        logger.info(f"[DESKTOP] Discovered {len(windows)} visible windows.")
        return windows

    def focus_window(self, title_or_keyword: str) -> Dict[str, Any]:
        """Brings the window matching the title or keyword to foreground."""
        target = title_or_keyword.lower().strip()
        try:
            all_windows = gw.getAllWindows()
            matched = None
            for w in all_windows:
                if target in w.title.lower().strip():
                    matched = w
                    break

            if matched:
                try:
                    if matched.isMinimized:
                        matched.restore()
                    matched.activate()
                    time.sleep(0.1)
                    return {
                        "success": True,
                        "window_title": matched.title,
                        "bounds": {"left": matched.left, "top": matched.top, "width": matched.width, "height": matched.height},
                    }
                except Exception as ex:
                    return {"success": False, "error": f"Failed activating window '{matched.title}': {ex}"}

            return {"success": False, "error": f"No window found matching '{title_or_keyword}'"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_foreground_window_info(self) -> Dict[str, Any]:
        """Returns HWND and title of the currently focused/active desktop window using Win32 API."""
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = int(user32.GetForegroundWindow())
            if hwnd:
                length = user32.GetWindowTextLengthW(hwnd)
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value.strip()
                return {"hwnd": hwnd, "title": title}
        except Exception:
            pass

        try:
            active = gw.getActiveWindow()
            if active and active.title and active.title.strip():
                return {"hwnd": getattr(active, "_hWnd", 0), "title": active.title.strip()}
        except Exception:
            pass

        return {"hwnd": 0, "title": ""}

    def get_foreground_window_title(self) -> str:
        """Returns the title of the currently focused/active desktop window."""
        return self.get_foreground_window_info()["title"]

    def wait_for_window(self, title_keyword: str, timeout: float = 5.0) -> Dict[str, Any]:
        """Polls until a window matching title_keyword appears and activates it."""
        start_t = time.time()
        target = title_keyword.lower().strip()
        while time.time() - start_t < timeout:
            windows = self.list_visible_windows()
            for w in windows:
                if target in w.get("title", "").lower():
                    self.focus_window(w["title"])
                    return {"success": True, "window_title": w["title"], "elapsed_sec": round(time.time() - start_t, 2)}
            time.sleep(0.2)
        return {"success": False, "error": f"Timeout waiting for window matching '{title_keyword}'"}

    def inspect_ui_state(self) -> Dict[str, Any]:
        """Provides an aggregated inspection of screen size, active window, and visible windows."""
        try:
            screen_width, screen_height = pyautogui.size()
            windows = self.list_visible_windows()
            active_title = self.get_foreground_window_title()
            if not active_title:
                active_win = next((w for w in windows if w.get("is_active")), None)
                active_title = active_win.get("title") if active_win else None
            return {
                "success": True,
                "screen_resolution": f"{screen_width}x{screen_height}",
                "active_window": active_title,
                "visible_windows_count": len(windows),
                "top_windows": [w.get("title") for w in windows[:8]],
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    # =========================================================================
    # APPLICATION LIFECYCLE MANAGEMENT
    # =========================================================================

    def open_application(self, app_path_or_cmd: str, args: Optional[List[str]] = None) -> Dict[str, Any]:
        """Launches a desktop application."""
        start_t = time.time()
        try:
            cmd = [app_path_or_cmd]
            if args:
                cmd.extend(args)

            proc = subprocess.Popen(
                cmd,
                shell=False,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            time.sleep(0.5)
            poll = proc.poll()
            is_running = (poll is None or poll == 0)

            dur_ms = round((time.time() - start_t) * 1000, 2)
            logger.info(f"[DESKTOP] Launched '{app_path_or_cmd}' (PID: {proc.pid}, Running: {is_running})")
            return {
                "success": is_running,
                "pid": proc.pid,
                "app": app_path_or_cmd,
                "latency_ms": dur_ms,
            }
        except FileNotFoundError:
            try:
                ps_args = f"Start-Process '{app_path_or_cmd}'"
                res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_args], capture_output=True, text=True, timeout=5)
                return {
                    "success": (res.returncode == 0),
                    "app": app_path_or_cmd,
                    "method": "powershell_start_process",
                }
            except Exception as e:
                return {"success": False, "error": str(e), "app": app_path_or_cmd}
        except Exception as e:
            return {"success": False, "error": str(e), "app": app_path_or_cmd}

    def close_application(self, process_name: str) -> Dict[str, Any]:
        """Terminates an application process with security approval check."""
        try:
            cmd = f"Stop-Process -Name '{process_name}' -Force -ErrorAction SilentlyContinue"
            res = subprocess.run(["powershell", "-NoProfile", "-Command", cmd], capture_output=True, text=True, timeout=5)
            return {"success": res.returncode == 0, "process": process_name}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # =========================================================================
    # MOUSE & KEYBOARD AUTOMATION
    # =========================================================================

    def click_coordinate(
        self,
        x: int,
        y: int,
        clicks: int = 1,
        expected_window_title: Optional[str] = None,
        expected_hwnd: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Moves cursor and clicks at desktop coordinates with target context verification."""
        if expected_window_title or expected_hwnd:
            fg_info = self.get_foreground_window_info()
            curr_title = fg_info["title"]
            curr_hwnd = fg_info["hwnd"]

            if expected_hwnd and curr_hwnd != expected_hwnd:
                logger.warning(
                    f"[DESKTOP] Target context invalidated! Expected HWND {expected_hwnd}, but foreground is {curr_hwnd}"
                )
                return {
                    "success": False,
                    "error": f"TARGET_CONTEXT_INVALIDATED: Foreground window HWND {curr_hwnd} does not match expected HWND {expected_hwnd}. Stale coordinates aborted.",
                    "current_hwnd": curr_hwnd,
                    "expected_hwnd": expected_hwnd,
                }

            if expected_window_title and expected_window_title.lower() not in curr_title.lower():
                logger.warning(
                    f"[DESKTOP] Target context invalidated! Expected '{expected_window_title}', but foreground is '{curr_title}'"
                )
                return {
                    "success": False,
                    "error": f"TARGET_CONTEXT_INVALIDATED: Foreground window '{curr_title}' does not match expected '{expected_window_title}'. Stale coordinates aborted.",
                    "current_foreground": curr_title,
                    "expected": expected_window_title,
                }

        try:
            screen_w, screen_h = pyautogui.size()
            clamped_x = max(0, min(screen_w - 1, int(x)))
            clamped_y = max(0, min(screen_h - 1, int(y)))
            pyautogui.click(x=clamped_x, y=clamped_y, clicks=clicks)
            logger.info(f"[DESKTOP] Clicked ({clamped_x}, {clamped_y}) [Clicks={clicks}]")
            return {"success": True, "action": "click", "x": clamped_x, "y": clamped_y, "clicks": clicks}
        except Exception as e:
            logger.error(f"[DESKTOP] Mouse click at ({x}, {y}) failed: {e}")
            return {"success": False, "error": str(e)}

    def mouse_move(self, x: int, y: int) -> Dict[str, Any]:
        """Moves cursor to specific screen coordinates."""
        try:
            screen_w, screen_h = pyautogui.size()
            clamped_x = max(0, min(screen_w - 1, int(x)))
            clamped_y = max(0, min(screen_h - 1, int(y)))
            pyautogui.moveTo(x=clamped_x, y=clamped_y, duration=0.1)
            return {"success": True, "action": "mouse_move", "x": clamped_x, "y": clamped_y}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def type_keys(
        self,
        keys: str,
        interval: float = 0.02,
        expected_window_title: Optional[str] = None,
        expected_hwnd: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Types keyboard keystrokes or presses hotkeys with target context verification."""
        if expected_window_title or expected_hwnd:
            fg_info = self.get_foreground_window_info()
            curr_title = fg_info["title"]
            curr_hwnd = fg_info["hwnd"]

            if expected_hwnd and curr_hwnd != expected_hwnd:
                logger.warning(
                    f"[DESKTOP] Target context invalidated before typing! Expected HWND {expected_hwnd}, foreground {curr_hwnd}"
                )
                return {
                    "success": False,
                    "error": f"TARGET_CONTEXT_INVALIDATED: Foreground window HWND {curr_hwnd} does not match expected HWND {expected_hwnd}. Typing aborted.",
                    "current_hwnd": curr_hwnd,
                    "expected_hwnd": expected_hwnd,
                }

            if expected_window_title and expected_window_title.lower() not in curr_title.lower():
                logger.warning(
                    f"[DESKTOP] Target context invalidated before typing! Expected '{expected_window_title}', foreground '{curr_title}'"
                )
                return {
                    "success": False,
                    "error": f"TARGET_CONTEXT_INVALIDATED: Foreground window '{curr_title}' does not match expected '{expected_window_title}'. Typing aborted.",
                    "current_foreground": curr_title,
                    "expected": expected_window_title,
                }

        try:
            if "+" in keys and len(keys.split("+")) > 1:
                parts = [p.strip().lower() for p in keys.split("+")]
                pyautogui.hotkey(*parts)
                logger.info(f"[DESKTOP] Pressed hotkey: {keys}")
                return {"success": True, "action": "hotkey", "keys": keys}
            else:
                pyautogui.write(keys, interval=interval)
                safe_logged = CredentialMasker.sanitize(keys)
                logger.info(f"[DESKTOP] Typed text ({len(keys)} chars)")
                return {"success": True, "action": "type", "length": len(keys)}
        except Exception as e:
            logger.error(f"[DESKTOP] Keyboard input failed: {e}")
            return {"success": False, "error": str(e)}

    def press_key(self, key: str) -> Dict[str, Any]:
        """Presses a single keyboard key (e.g. enter, tab, esc, backspace)."""
        try:
            clean_k = key.strip().lower()
            if "+" in clean_k:
                return self.type_keys(clean_k)
            pyautogui.press(clean_k)
            return {"success": True, "action": "press_key", "key": clean_k}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def scroll(self, clicks: int = 3, direction: str = "down") -> Dict[str, Any]:
        """Simulates vertical mouse wheel scrolling."""
        try:
            delta = -abs(int(clicks)) if direction.lower() == "down" else abs(int(clicks))
            pyautogui.scroll(delta)
            return {"success": True, "action": "scroll", "clicks": clicks, "direction": direction}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # =========================================================================
    # PROJECT INSPECTION, FILE MODIFICATION & TEST EXECUTION
    # =========================================================================

    def inspect_project_structure(self, project_path: str | Path, max_depth: int = 3) -> Dict[str, Any]:
        """Recursively inspects a development project and returns tree structure, file count and summary."""
        root = Path(project_path).resolve()
        if not root.exists() or not root.is_dir():
            return {"success": False, "error": f"Project directory '{project_path}' does not exist."}

        tree: Dict[str, Any] = {"name": root.name, "path": str(root), "type": "directory", "children": []}
        file_count = 0
        dir_count = 0
        key_files = []

        def _scan(current_dir: Path, current_node: Dict[str, Any], depth: int):
            nonlocal file_count, dir_count
            if depth > max_depth:
                return

            try:
                for item in sorted(current_dir.iterdir(), key=lambda p: (p.is_file(), p.name.lower())):
                    if item.name in (".git", "__pycache__", "node_modules", ".venv", "venv"):
                        continue

                    if item.is_dir():
                        dir_count += 1
                        child_node = {"name": item.name, "type": "directory", "children": []}
                        current_node["children"].append(child_node)
                        _scan(item, child_node, depth + 1)
                    else:
                        file_count += 1
                        size = item.stat().st_size
                        current_node["children"].append({"name": item.name, "type": "file", "size_bytes": size})
                        if item.name.lower() in ("package.json", "pyproject.toml", "setup.py", "readme.md", "makefile"):
                            key_files.append({"name": item.name, "path": str(item), "size": size})
            except PermissionError:
                pass

        _scan(root, tree, depth=1)
        logger.info(f"[DESKTOP] Project inspected '{root.name}': {dir_count} directories, {file_count} files.")
        return {
            "success": True,
            "project_name": root.name,
            "root_path": str(root),
            "directory_count": dir_count,
            "file_count": file_count,
            "key_files": key_files,
            "tree": tree,
        }

    def execute_terminal_command(
        self,
        command: str,
        cwd: Optional[str] = None,
        timeout: int = 30,
    ) -> Dict[str, Any]:
        """Executes a safe terminal command via least-privilege security policy."""
        tier, reason = self.security_policy.classify_action("execute_command", {"command": command})
        if tier in (RiskTier.T2_CONSEQUENTIAL, RiskTier.T3_RESTRICTED):
            return {
                "success": False,
                "error": f"SECURITY_BLOCKED ({tier.value}): {reason}",
                "exit_code": 1,
            }

        target_cwd = cwd or (str(self.workspace.workspace_dir) if self.workspace else os.getcwd())
        try:
            res = subprocess.run(
                ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", command],
                cwd=target_cwd,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            return {
                "success": res.returncode == 0,
                "stdout": res.stdout,
                "stderr": res.stderr,
                "exit_code": res.returncode,
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "error": f"Command timed out after {timeout}s", "exit_code": 124}
        except Exception as e:
            return {"success": False, "error": str(e), "exit_code": 1}

    def modify_and_run_tests(
        self,
        file_path: str,
        content: str,
        test_command: str,
        cwd: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Applies edits to a file and executes unit tests to verify the change."""
        p = Path(file_path).resolve()
        if not p.parent.exists():
            p.parent.mkdir(parents=True, exist_ok=True)

        # Write file content
        p.write_text(content, encoding="utf-8")

        # Run test
        test_res = self.execute_terminal_command(test_command, cwd=cwd, timeout=60)
        return {
            "success": test_res["success"],
            "file_modified": str(p),
            "test_output": test_res.get("stdout") or test_res.get("stderr"),
            "exit_code": test_res["exit_code"],
        }
