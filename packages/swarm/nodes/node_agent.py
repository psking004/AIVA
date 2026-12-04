"""AIVA Distributed Node Agent Runtime.

Lightweight, authenticated HTTP daemon that runs on compute nodes (PC-A, PC-B).
Handles node registration, heartbeat reporting, task reception, execution via adapters,
and receipt generation.
"""

from __future__ import annotations

import json
import logging
import os
import platform
import sys
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from typing import Any, Dict, Optional
from urllib.parse import urlparse

from .auth import NodeSecurityManager
from .adapters import ExecutionAdapterRegistry
from .protocol import NodeIdentity, TaskRequest, ExecutionReceipt

logger = logging.getLogger("NodeAgent")


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    """Multi-threaded HTTP server for non-blocking task handling."""
    daemon_threads = True
    allow_reuse_address = True


class NodeAgentHTTPHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the Node Agent API."""

    @property
    def server_agent(self) -> NodeAgent:
        return getattr(self.server, "agent", None)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/health", "/api/health"):
            self._send_json(200, {
                "status": "healthy",
                "node_id": self.server_agent.identity.node_id,
                "name": self.server_agent.identity.name,
                "uptime_seconds": round(time.time() - self.server_agent.start_time, 2),
                "timestamp": time.time(),
            })
        elif path in ("/identity", "/api/identity"):
            self._send_json(200, self.server_agent.identity.to_dict())
        elif path.startswith("/tasks/") and path.endswith("/receipt"):
            # Format: /tasks/{task_id}/receipt
            parts = path.strip("/").split("/")
            if len(parts) >= 3:
                task_id = parts[1]
                receipt = self.server_agent.get_receipt(task_id)
                if receipt:
                    self._send_json(200, receipt.to_dict())
                else:
                    self._send_json(404, {"error": "RECEIPT_NOT_FOUND", "task_id": task_id})
            else:
                self._send_json(400, {"error": "INVALID_PATH"})
        else:
            self._send_json(404, {"error": "NOT_FOUND"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        # 1. Heartbeat Probe
        if path in ("/heartbeat", "/api/heartbeat"):
            # Update local heartbeat timestamp
            self.server_agent.identity.last_heartbeat = time.time()
            self._send_json(200, {
                "status": "acknowledged",
                "node_id": self.server_agent.identity.node_id,
                "current_workload": self.server_agent.identity.current_workload,
                "timestamp": time.time(),
            })
            return

        # 2. Authenticated Task Execution Endpoint
        if path in ("/tasks/execute", "/api/tasks/execute"):
            # A. Authentication Token Verification
            auth_header = self.headers.get("X-AIVA-Node-Token") or self.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                auth_header = auth_header[7:]

            if not self.server_agent.security.validate_auth_token(auth_header):
                logger.warning(f"Unauthorized task execution attempt on node {self.server_agent.identity.node_id}")
                self._send_json(401, {
                    "error": "UNAUTHORIZED_NODE_ACCESS",
                    "message": "Invalid or missing cluster authentication token.",
                })
                return

            # B. Timestamp & Replay Validation
            ts_header = self.headers.get("X-AIVA-Timestamp")
            try:
                req_ts = float(ts_header) if ts_header else None
            except ValueError:
                req_ts = None

            ts_ok, ts_msg = self.server_agent.security.validate_timestamp(req_ts)
            if not ts_ok:
                logger.warning(f"Replay or clock skew violation on node: {ts_msg}")
                self._send_json(403, {"error": "REPLAY_PROTECTION_BLOCKED", "details": ts_msg})
                return

            # C. Read & Parse Payload
            content_length = int(self.headers.get("Content-Length", 0))
            if content_length <= 0:
                self._send_json(400, {"error": "EMPTY_PAYLOAD"})
                return

            body = self.rfile.read(content_length)
            try:
                data = json.loads(body.decode("utf-8"))
                task = TaskRequest.from_dict(data)
            except Exception as e:
                self._send_json(400, {"error": f"INVALID_JSON_OR_SCHEMA: {e}"})
                return

            # D. Idempotency & Duplicate Request Protection
            is_dup, dup_status, cached_receipt = self.server_agent.security.check_duplicate_request(task.request_id)
            if is_dup:
                if dup_status == "COMPLETED" and cached_receipt:
                    logger.info(f"Returning cached execution receipt for duplicate request_id {task.request_id}")
                    self._send_json(200, cached_receipt)
                    return
                elif dup_status == "IN_FLIGHT":
                    logger.warning(f"Rejected duplicate request currently in flight: {task.request_id}")
                    self._send_json(409, {
                        "error": "DUPLICATE_REQUEST_IN_FLIGHT",
                        "message": f"Task {task.task_id} with request_id {task.request_id} is currently executing.",
                    })
                    return

            # E. Execute Task
            self.server_agent.security.record_request_in_flight(task.request_id)
            self.server_agent.identity.current_workload += 1
            try:
                receipt = self.server_agent.adapters.execute_task(task)
                # Cache receipt
                self.server_agent.security.record_request_completed(task.request_id, receipt.to_dict())
                self.server_agent.store_receipt(receipt)
                self._send_json(200, receipt.to_dict())
            finally:
                self.server_agent.identity.current_workload = max(0, self.server_agent.identity.current_workload - 1)
            return

        # 3. Authenticated Remote Verification Endpoint
        if path in ("/verify", "/api/verify", "/tasks/verify"):
            auth_header = self.headers.get("X-AIVA-Node-Token") or self.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                auth_header = auth_header[7:]

            if not self.server_agent.security.validate_auth_token(auth_header):
                self._send_json(401, {"error": "UNAUTHORIZED_NODE_ACCESS"})
                return

            content_length = int(self.headers.get("Content-Length", 0))
            if content_length <= 0:
                self._send_json(400, {"error": "EMPTY_PAYLOAD"})
                return

            body = self.rfile.read(content_length)
            try:
                data = json.loads(body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"error": f"INVALID_JSON: {e}"})
                return

            v_type = data.get("verification_type", "process")
            task_id = data.get("task_id", "")
            params = data.get("parameters", {})

            evidence = self.server_agent.inspect_system_for_verification(v_type, task_id, params)
            self._send_json(200, evidence)
            return

        self._send_json(404, {"error": "NOT_FOUND"})

    def _send_json(self, status_code: int, data: Dict[str, Any]) -> None:
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        """Suppress noisy default request logging to stdout."""
        pass


class NodeAgent:
    """Daemon running on PC-A or PC-B managing local execution adapters and heartbeat."""

    def __init__(
        self,
        node_id: str,
        name: str,
        port: int = 5052,
        host: str = "0.0.0.0",
        cluster_token: Optional[str] = None,
        workspace_dir: Optional[str] = None,
        orchestrator_url: Optional[str] = None,
    ):
        self.port = port
        self.host = host
        self.start_time = time.time()
        self.orchestrator_url = orchestrator_url

        # Security manager
        workspace = workspace_dir or (
            r"C:\AIVA_Workspace" if os.name == "nt" else os.path.expanduser("~/AIVA_Workspace")
        )
        self.security = NodeSecurityManager(cluster_token=cluster_token, workspace_dir=workspace)
        
        # Node Identity
        transport_host = "127.0.0.1" if host in ("0.0.0.0", "") else host
        self.identity = NodeIdentity(
            node_id=node_id,
            name=name,
            hostname=platform.node(),
            platform=platform.system().lower(),
            capabilities=["application_launch", "system_info", "file_operations"],
            runtime_version="1.0.0",
            status="online",
            transport_url=f"http://{transport_host}:{self.port}",
            last_heartbeat=time.time(),
            current_workload=0,
        )

        # Execution Adapters
        self.adapters = ExecutionAdapterRegistry(node_id=node_id, security_manager=self.security)

        # Receipt store
        self._receipts: Dict[str, ExecutionReceipt] = {}
        self._receipt_lock = threading.Lock()

        # HTTP Server handle
        self._server: Optional[ThreadedHTTPServer] = None
        self._server_thread: Optional[threading.Thread] = None
        self._running = False

    def store_receipt(self, receipt: ExecutionReceipt) -> None:
        with self._receipt_lock:
            self._receipts[receipt.task_id] = receipt

    def get_receipt(self, task_id: str) -> Optional[ExecutionReceipt]:
        with self._receipt_lock:
            return self._receipts.get(task_id)

    def inspect_system_for_verification(
        self, verification_type: str, task_id: str, params: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Provides read-only physical OS process or disk state for independent verification."""
        evidence: Dict[str, Any] = {
            "node_id": self.identity.node_id,
            "task_id": task_id,
            "verification_type": verification_type,
            "success": False,
        }

        if verification_type == "process":
            pid = params.get("pid")
            expected_name = params.get("expected_process_name", "")
            if not pid or not isinstance(pid, int):
                evidence["error"] = "INVALID_OR_MISSING_PID"
                return evidence

            # 1. Try psutil
            process_found = False
            live_name = ""
            status = "unknown"
            create_time = 0.0
            try:
                import psutil
                if psutil.pid_exists(pid):
                    p = psutil.Process(pid)
                    if p.is_running() and p.status() != psutil.STATUS_ZOMBIE:
                        process_found = True
                        live_name = p.name()
                        status = p.status()
                        create_time = p.create_time()
            except Exception:
                pass

            # 2. Windows tasklist fallback
            if not process_found and os.name == "nt":
                try:
                    import subprocess
                    out = subprocess.check_output(
                        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                        text=True,
                        timeout=3,
                    )
                    if f'"{pid}"' in out:
                        process_found = True
                        parts = [p.strip('"') for p in out.strip().split(",")]
                        if parts:
                            live_name = parts[0]
                        status = "running"
                except Exception:
                    pass

            evidence["success"] = True
            evidence["process_exists"] = process_found
            evidence["live_pid"] = pid
            evidence["live_process_name"] = live_name
            evidence["process_status"] = status
            evidence["create_time"] = create_time
            return evidence

        elif verification_type == "file":
            file_path = params.get("file_path", "")
            action = params.get("action", "")
            path_ok, path_err, canonical = self.security.sandbox_file_path(file_path)
            if not path_ok or not canonical:
                evidence["error"] = f"SANDBOX_VIOLATION: {path_err}"
                return evidence

            if action == "delete_file":
                exists = os.path.exists(canonical)
                evidence["success"] = True
                evidence["file_exists"] = exists
                evidence["file_confirmed_deleted"] = not exists
                return evidence
            else:
                exists = os.path.exists(canonical)
                evidence["success"] = True
                evidence["file_exists"] = exists
                if exists:
                    import hashlib
                    try:
                        with open(canonical, "rb") as f:
                            content_bytes = f.read()
                        evidence["size_bytes"] = len(content_bytes)
                        evidence["sha256"] = hashlib.sha256(content_bytes).hexdigest()
                    except Exception as e:
                        evidence["read_error"] = str(e)
                return evidence

        evidence["error"] = f"UNKNOWN_VERIFICATION_TYPE: {verification_type}"
        return evidence

    def start(self, blocking: bool = False) -> None:
        """Starts the Node Agent HTTP server."""
        if self._running:
            return

        handler_class = NodeAgentHTTPHandler
        self._server = ThreadedHTTPServer((self.host, self.port), handler_class)
        self._server.agent = self
        self._running = True
        logger.info(f"Node Agent [{self.identity.node_id}] started on {self.host}:{self.port}")

        if blocking:
            try:
                self._server.serve_forever()
            except KeyboardInterrupt:
                self.stop()
        else:
            self._server_thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._server_thread.start()

    def stop(self) -> None:
        """Stops the Node Agent."""
        if not self._running:
            return
        self._running = False
        if self._server:
            self._server.shutdown()
            self._server.server_close()
        logger.info(f"Node Agent [{self.identity.node_id}] stopped.")
