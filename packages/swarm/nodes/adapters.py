"""AIVA Safe Real Execution Adapters.

Implements capability-specific adapters for application launching, system diagnostics,
and controlled workspace file operations.
"""

from __future__ import annotations

import hashlib
import logging
import os
import platform
import shutil
import subprocess
import time
from typing import Any, Dict, List, Optional, Tuple

from .auth import NodeSecurityManager
from .protocol import TaskRequest, ExecutionReceipt

logger = logging.getLogger("ExecutionAdapters")


class ExecutionAdapterRegistry:
    """Executes validated tasks using sandboxed, capability-specific adapters."""

    def __init__(self, node_id: str, security_manager: NodeSecurityManager):
        self.node_id = node_id
        self.security = security_manager

    def execute_task(self, task: TaskRequest) -> ExecutionReceipt:
        """Dispatches task to the appropriate capability adapter."""
        started_at = time.time()
        action = task.action
        capability = task.capability

        # Capability authorization
        auth_ok, auth_err = self.security.validate_capability_action(capability, action)
        if not auth_ok:
            return ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id=self.node_id,
                action=action,
                status="failed",
                started_at=started_at,
                completed_at=time.time(),
                result={},
                evidence={"capability_check": "FAILED"},
                error=auth_err,
            )

        try:
            if capability == "application_launch" and action == "launch_application":
                return self._execute_application_launch(task, started_at)
            elif capability == "system_info" and action == "get_system_info":
                return self._execute_system_info(task, started_at)
            elif capability == "file_operations":
                return self._execute_file_operation(task, started_at)
            else:
                return ExecutionReceipt(
                    task_id=task.task_id,
                    request_id=task.request_id,
                    node_id=self.node_id,
                    action=action,
                    status="failed",
                    started_at=started_at,
                    completed_at=time.time(),
                    result={},
                    evidence={},
                    error=f"UNIMPLEMENTED_ACTION: {action}",
                )
        except Exception as ex:
            logger.exception(f"Unhandled exception executing task {task.task_id}: {ex}")
            return ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id=self.node_id,
                action=action,
                status="failed",
                started_at=started_at,
                completed_at=time.time(),
                result={},
                evidence={"exception": str(ex)},
                error=str(ex),
            )

    # --------------------------------------------------------------------------
    # Adapter A: Application Launch
    # --------------------------------------------------------------------------
    def _execute_application_launch(
        self, task: TaskRequest, started_at: float
    ) -> ExecutionReceipt:
        app_param = task.parameters.get("application") or task.parameters.get("app")
        app_ok, app_err, app_binary = self.security.validate_application_name(str(app_param))
        if not app_ok or not app_binary:
            return ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id=self.node_id,
                action=task.action,
                status="failed",
                started_at=started_at,
                completed_at=time.time(),
                result={"application": app_param},
                evidence={"process_detected": False},
                error=app_err,
            )

        # Locate executable using shutil.which or standard Windows system32
        exe_path = shutil.which(app_binary)
        if not exe_path:
            # Check system paths
            system_root = os.environ.get("SystemRoot", r"C:\Windows")
            candidates = [
                os.path.join(system_root, "System32", app_binary),
                os.path.join(system_root, app_binary),
            ]
            for c in candidates:
                if os.path.exists(c):
                    exe_path = c
                    break

        if not exe_path or not os.path.exists(exe_path):
            return ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id=self.node_id,
                action=task.action,
                status="failed",
                started_at=started_at,
                completed_at=time.time(),
                result={"application": app_binary},
                evidence={"executable_found": False},
                error=f"EXECUTABLE_NOT_FOUND: could not locate binary '{app_binary}' on node",
            )

        # Launch process non-blocking with detatched flags on Windows
        try:
            creationflags = 0
            if os.name == "nt":
                # DETACHED_PROCESS = 0x00000008
                creationflags = subprocess.DETACHED_PROCESS

            proc = subprocess.Popen(
                [exe_path],
                creationflags=creationflags,
                close_fds=True,
            )
            pid = proc.pid
            time.sleep(0.2)  # Allow process table registration

            # Verify process is alive in the OS process table
            process_alive = False
            try:
                import psutil
                if psutil.pid_exists(pid):
                    p = psutil.Process(pid)
                    if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                        process_alive = True
            except Exception:
                # Fallback to subprocess poll
                process_alive = (proc.poll() is None)

            if not process_alive:
                return ExecutionReceipt(
                    task_id=task.task_id,
                    request_id=task.request_id,
                    node_id=self.node_id,
                    action=task.action,
                    status="failed",
                    started_at=started_at,
                    completed_at=time.time(),
                    result={"application": app_binary, "pid": pid},
                    evidence={"process_detected": False},
                    error="PROCESS_EXITED_IMMEDIATELY",
                )

            return ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id=self.node_id,
                action=task.action,
                status="completed",
                started_at=started_at,
                completed_at=time.time(),
                result={
                    "application": app_param,
                    "process_name": app_binary,
                    "pid": pid,
                    "executable_path": exe_path,
                },
                evidence={
                    "process_detected": True,
                    "pid": pid,
                    "confirmed_alive": True,
                },
                error=None,
            )

        except Exception as e:
            return ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id=self.node_id,
                action=task.action,
                status="failed",
                started_at=started_at,
                completed_at=time.time(),
                result={"application": app_binary},
                evidence={"process_detected": False},
                error=f"LAUNCH_FAILED: {e}",
            )

    # --------------------------------------------------------------------------
    # Adapter B: Read-Only System Information
    # --------------------------------------------------------------------------
    def _execute_system_info(
        self, task: TaskRequest, started_at: float
    ) -> ExecutionReceipt:
        try:
            uname = platform.uname()
            cpu_count = os.cpu_count() or 1
            
            # Memory via psutil if available
            memory_data = {}
            try:
                import psutil
                vmem = psutil.virtual_memory()
                memory_data = {
                    "total_mb": round(vmem.total / (1024 * 1024), 2),
                    "available_mb": round(vmem.available / (1024 * 1024), 2),
                    "percent_used": vmem.percent,
                }
            except Exception:
                memory_data = {"status": "unavailable"}

            # Disk usage for workspace drive
            workspace_drive = os.path.splitdrive(self.security.workspace_dir)[0] or "C:"
            disk_data = {}
            try:
                total, used, free = shutil.disk_usage(workspace_drive + "\\")
                disk_data = {
                    "drive": workspace_drive,
                    "total_gb": round(total / (1024**3), 2),
                    "free_gb": round(free / (1024**3), 2),
                }
            except Exception:
                disk_data = {"drive": workspace_drive, "status": "unavailable"}

            result = {
                "hostname": platform.node(),
                "os": uname.system,
                "os_release": uname.release,
                "os_version": uname.version,
                "architecture": uname.machine,
                "processor": uname.processor,
                "cpu_cores": cpu_count,
                "memory": memory_data,
                "workspace_disk": disk_data,
                "node_id": self.node_id,
                "capabilities": ["application_launch", "system_info", "file_operations"],
            }

            return ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id=self.node_id,
                action=task.action,
                status="completed",
                started_at=started_at,
                completed_at=time.time(),
                result=result,
                evidence={
                    "hostname_verified": bool(platform.node()),
                    "cpu_count_valid": cpu_count > 0,
                },
                error=None,
            )
        except Exception as e:
            return ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id=self.node_id,
                action=task.action,
                status="failed",
                started_at=started_at,
                completed_at=time.time(),
                result={},
                evidence={},
                error=f"SYSTEM_INFO_FAILED: {e}",
            )

    # --------------------------------------------------------------------------
    # Adapter C: Controlled File Operations
    # --------------------------------------------------------------------------
    def _execute_file_operation(
        self, task: TaskRequest, started_at: float
    ) -> ExecutionReceipt:
        action = task.action
        path_param = task.parameters.get("file_path") or task.parameters.get("filename")
        
        path_ok, path_err, canonical_path = self.security.sandbox_file_path(str(path_param))
        if not path_ok or not canonical_path:
            return ExecutionReceipt(
                task_id=task.task_id,
                request_id=task.request_id,
                node_id=self.node_id,
                action=action,
                status="failed",
                started_at=started_at,
                completed_at=time.time(),
                result={"file_path": path_param},
                evidence={"path_sandbox_check": "FAILED"},
                error=path_err,
            )

        if action == "create_file":
            content = task.parameters.get("content", "")
            try:
                # Ensure parent directory exists within sandbox
                os.makedirs(os.path.dirname(canonical_path), exist_ok=True)
                with open(canonical_path, "w", encoding="utf-8") as f:
                    f.write(content)

                file_size = os.path.getsize(canonical_path)
                sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()

                return ExecutionReceipt(
                    task_id=task.task_id,
                    request_id=task.request_id,
                    node_id=self.node_id,
                    action=action,
                    status="completed",
                    started_at=started_at,
                    completed_at=time.time(),
                    result={
                        "file_path": canonical_path,
                        "relative_path": os.path.relpath(canonical_path, self.security.workspace_dir),
                        "bytes_written": file_size,
                        "sha256": sha256,
                    },
                    evidence={
                        "file_exists_on_disk": True,
                        "size_bytes": file_size,
                        "sha256": sha256,
                    },
                    error=None,
                )
            except Exception as e:
                return ExecutionReceipt(
                    task_id=task.task_id,
                    request_id=task.request_id,
                    node_id=self.node_id,
                    action=action,
                    status="failed",
                    started_at=started_at,
                    completed_at=time.time(),
                    result={"file_path": canonical_path},
                    evidence={"file_exists_on_disk": False},
                    error=f"CREATE_FILE_FAILED: {e}",
                )

        elif action == "read_file":
            try:
                if not os.path.exists(canonical_path):
                    return ExecutionReceipt(
                        task_id=task.task_id,
                        request_id=task.request_id,
                        node_id=self.node_id,
                        action=action,
                        status="failed",
                        started_at=started_at,
                        completed_at=time.time(),
                        result={"file_path": canonical_path},
                        evidence={"file_exists": False},
                        error="FILE_NOT_FOUND",
                    )

                with open(canonical_path, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()

                sha256 = hashlib.sha256(content.encode("utf-8")).hexdigest()
                return ExecutionReceipt(
                    task_id=task.task_id,
                    request_id=task.request_id,
                    node_id=self.node_id,
                    action=action,
                    status="completed",
                    started_at=started_at,
                    completed_at=time.time(),
                    result={
                        "file_path": canonical_path,
                        "content": content,
                        "bytes_read": len(content.encode("utf-8")),
                        "sha256": sha256,
                    },
                    evidence={"file_exists": True, "sha256": sha256},
                    error=None,
                )
            except Exception as e:
                return ExecutionReceipt(
                    task_id=task.task_id,
                    request_id=task.request_id,
                    node_id=self.node_id,
                    action=action,
                    status="failed",
                    started_at=started_at,
                    completed_at=time.time(),
                    result={"file_path": canonical_path},
                    evidence={},
                    error=f"READ_FILE_FAILED: {e}",
                )

        elif action == "delete_file":
            try:
                if not os.path.exists(canonical_path):
                    return ExecutionReceipt(
                        task_id=task.task_id,
                        request_id=task.request_id,
                        node_id=self.node_id,
                        action=action,
                        status="failed",
                        started_at=started_at,
                        completed_at=time.time(),
                        result={"file_path": canonical_path},
                        evidence={"file_exists_prior": False},
                        error="FILE_NOT_FOUND",
                    )

                os.remove(canonical_path)
                deleted = not os.path.exists(canonical_path)

                return ExecutionReceipt(
                    task_id=task.task_id,
                    request_id=task.request_id,
                    node_id=self.node_id,
                    action=action,
                    status="completed" if deleted else "failed",
                    started_at=started_at,
                    completed_at=time.time(),
                    result={"file_path": canonical_path, "deleted": deleted},
                    evidence={"file_confirmed_deleted": deleted},
                    error=None if deleted else "FILE_STILL_EXISTS_AFTER_DELETE",
                )
            except Exception as e:
                return ExecutionReceipt(
                    task_id=task.task_id,
                    request_id=task.request_id,
                    node_id=self.node_id,
                    action=action,
                    status="failed",
                    started_at=started_at,
                    completed_at=time.time(),
                    result={"file_path": canonical_path},
                    evidence={},
                    error=f"DELETE_FILE_FAILED: {e}",
                )

        return ExecutionReceipt(
            task_id=task.task_id,
            request_id=task.request_id,
            node_id=self.node_id,
            action=action,
            status="failed",
            started_at=started_at,
            completed_at=time.time(),
            result={},
            evidence={},
            error=f"UNKNOWN_FILE_ACTION: {action}",
        )
