"""AIVA Distributed Task Gateway & SSE Server.

Exposes REST APIs for client task submission, node registration, cluster telemetry,
and Server-Sent Events (SSE) streaming for real-time execution observability.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
import time
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from .auth import NodeSecurityManager
from .event_bus import TaskEventBus
from .orchestrator import TaskOrchestrator
from .protocol import NodeIdentity, ExecutionReceipt, TaskRequest
from .receipt_signing import validate_android_receipt

logger = logging.getLogger("TaskGateway")


class ThreadedGatewayServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class GatewayHTTPHandler(BaseHTTPRequestHandler):
    """Handles REST and SSE requests for the AIVA Task Gateway."""

    orchestrator: TaskOrchestrator

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        # 1. Health check
        if path in ("/health", "/api/health"):
            nodes = self.orchestrator.registry.list_nodes()
            online_count = sum(1 for n in nodes if n.status == "online")
            self._send_json(200, {
                "status": "healthy",
                "cluster_nodes_total": len(nodes),
                "cluster_nodes_online": online_count,
                "timestamp": time.time(),
            })
            return

        # 2. Node list & status
        if path in ("/nodes", "/api/nodes"):
            nodes = self.orchestrator.registry.list_nodes()
            self._send_json(200, {
                "nodes": [n.to_dict() for n in nodes],
                "count": len(nodes),
                "timestamp": time.time(),
            })
            return

        # 2b. Download Standalone Agent Bundle for PC-A
        if path in ("/download/standalone_pc_a_agent.py", "/download/agent.py"):
            agent_file = os.path.join(os.path.dirname(__file__), "standalone_pc_a_agent.py")
            if os.path.exists(agent_file):
                with open(agent_file, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(content)
                return
            else:
                self._send_json(404, {"error": "AGENT_FILE_NOT_FOUND"})
                return

        if path in ("/download/pca-agent-bundle.zip", "/download/bundle.zip"):
            repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
            zip_file = os.path.join(repo_root, "deploy", "pca-agent-bundle.zip")
            if os.path.exists(zip_file):
                with open(zip_file, "rb") as f:
                    content = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "application/zip")
                self.send_header("Content-Length", str(len(content)))
                self.send_header("Content-Disposition", 'attachment; filename="pca-agent-bundle.zip"')
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(content)
                return
            else:
                self._send_json(404, {"error": "BUNDLE_FILE_NOT_FOUND"})
                return

        # 3. Server-Sent Events (SSE) endpoint
        if path in ("/events", "/api/events"):
            last_id = self.headers.get("Last-Event-ID") or query.get("last_event_id", [None])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            # Stream events
            try:
                for frame in self.orchestrator.event_bus.sse_generator(last_event_id=last_id):
                    self.wfile.write(frame.encode("utf-8"))
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError):
                pass
            return

        self._send_json(404, {"error": "ENDPOINT_NOT_FOUND", "path": path})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        # 1. Node Registration Endpoint
        if path in ("/nodes/register", "/api/nodes/register"):
            # Authentication verification
            auth_header = self.headers.get("X-AIVA-Node-Token") or self.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                auth_header = auth_header[7:]

            data = self._read_json_body()
            if not data:
                return

            token_to_check = auth_header or data.get("token") or data.get("cluster_token")
            # If server has cluster token configured, require valid token
            if self.orchestrator.security.cluster_token:
                if not token_to_check or not self.orchestrator.security.validate_auth_token(token_to_check):
                    logger.warning(
                        f"Registration 401 rejected: token_to_check='{token_to_check}', "
                        f"auth_header='{auth_header}', expected='{self.orchestrator.security.cluster_token}', "
                        f"headers={dict(self.headers)}"
                    )
                    self._send_json(401, {
                        "error": "UNAUTHORIZED_NODE_REGISTRATION",
                        "message": "Invalid or missing cluster authentication token.",
                    })
                    return

            # Check timestamp if present
            ts = self.headers.get("X-AIVA-Timestamp") or data.get("timestamp")
            if ts:
                ts_ok, ts_err = self.orchestrator.security.validate_timestamp(ts)
                if not ts_ok:
                    self._send_json(401, {"error": "INVALID_TIMESTAMP", "message": ts_err})
                    return

            # Check nonce if present
            nonce = self.headers.get("X-AIVA-Nonce") or data.get("nonce")
            if nonce:
                nonce_ok, nonce_err = self.orchestrator.security.validate_nonce(nonce)
                if not nonce_ok:
                    self._send_json(401, {"error": "REPLAY_ATTACK_DETECTED", "message": nonce_err})
                    return

            try:
                node = NodeIdentity.from_dict(data)
                registered_node = self.orchestrator.registry.register_node(node)
                self.orchestrator.event_bus.publish_event(
                    event_type="node.connected",
                    task_id="",
                    target_node=registered_node.node_id,
                    state="online",
                    payload=registered_node.to_dict(),
                )
                self._send_json(200, {
                    "status": "registered",
                    "node_id": registered_node.node_id,
                    "cluster_token": self.orchestrator.security.cluster_token,
                })
            except Exception as e:
                self._send_json(400, {"error": f"REGISTRATION_FAILED: {e}"})
            return

        # 1b. Node Heartbeat & Telemetry Reporting Endpoint
        if path in ("/nodes/heartbeat", "/api/nodes/heartbeat", "/heartbeat"):
            auth_header = self.headers.get("X-AIVA-Node-Token") or self.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                auth_header = auth_header[7:]

            data = self._read_json_body()
            if not data:
                return

            token_to_check = auth_header or data.get("token") or data.get("cluster_token")
            ts = self.headers.get("X-AIVA-Timestamp") or data.get("timestamp")
            nonce = self.headers.get("X-AIVA-Nonce") or data.get("nonce")

            auth_ok, auth_err = self.orchestrator.security.validate_request_auth(
                token=token_to_check,
                timestamp=ts,
                nonce=nonce,
            )
            if not auth_ok:
                self._send_json(401, {
                    "error": "UNAUTHORIZED_HEARTBEAT",
                    "message": auth_err,
                })
                return

            node_id = data.get("node_id")
            if not node_id:
                self._send_json(400, {"error": "MISSING_NODE_ID"})
                return

            telemetry = data.get("telemetry", {})
            status = data.get("status", "online")
            capabilities = data.get("capabilities")
            workload = data.get("current_workload", 0)

            updated = self.orchestrator.registry.update_heartbeat(
                node_id=node_id,
                workload=workload,
                telemetry=telemetry,
                status=status,
                capabilities=capabilities,
            )
            if not updated:
                self._send_json(404, {
                    "error": "NODE_NOT_REGISTERED",
                    "node_id": node_id,
                    "message": "Node must register with gateway before sending heartbeats.",
                })
                return

            self.orchestrator.event_bus.publish_event(
                event_type="node.heartbeat",
                task_id="",
                target_node=node_id,
                state=status,
                payload={
                    "node_id": node_id,
                    "status": status,
                    "telemetry": telemetry,
                    "timestamp": time.time(),
                },
            )
            self._send_json(200, {
                "status": "acknowledged",
                "node_id": node_id,
                "timestamp": time.time(),
            })
            return

        # 2. Outbound Task Polling Endpoint (for Android / mobile nodes)
        if path in ("/nodes/tasks/poll", "/api/nodes/tasks/poll"):
            auth_header = self.headers.get("X-AIVA-Node-Token") or self.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                auth_header = auth_header[7:]

            data = self._read_json_body() or {}
            token_to_check = auth_header or data.get("token") or data.get("cluster_token")
            ts = self.headers.get("X-AIVA-Timestamp") or data.get("timestamp")
            nonce = self.headers.get("X-AIVA-Nonce") or data.get("nonce")

            auth_ok, auth_err = self.orchestrator.security.validate_request_auth(
                token=token_to_check,
                timestamp=ts,
                nonce=nonce,
            )
            if not auth_ok:
                self._send_json(401, {"error": "UNAUTHORIZED_TASK_POLL", "message": auth_err})
                return

            node_id = data.get("node_id") or self.headers.get("X-AIVA-Node-Id")
            if not node_id:
                self._send_json(400, {"error": "MISSING_NODE_ID"})
                return

            task = self.orchestrator.poll_outbound_task(node_id)
            if task:
                self._send_json(200, {
                    "status": "task_assigned",
                    "task": task.to_dict(),
                    "timestamp": time.time(),
                })
            else:
                self._send_json(200, {
                    "status": "idle",
                    "task": None,
                    "timestamp": time.time(),
                })
            return

        # 2b. Outbound Task Receipt Ingestion Endpoint
        if path in ("/nodes/tasks/receipt", "/api/nodes/tasks/receipt", "/nodes/receipt"):
            auth_header = self.headers.get("X-AIVA-Node-Token") or self.headers.get("Authorization")
            if auth_header and auth_header.startswith("Bearer "):
                auth_header = auth_header[7:]

            data = self._read_json_body()
            if not data:
                return

            token_to_check = auth_header or data.get("token") or data.get("cluster_token")
            ts = self.headers.get("X-AIVA-Timestamp") or data.get("timestamp")
            nonce = self.headers.get("X-AIVA-Nonce") or data.get("nonce")

            auth_ok, auth_err = self.orchestrator.security.validate_request_auth(
                token=token_to_check,
                timestamp=ts,
                nonce=nonce,
            )
            if not auth_ok:
                self._send_json(401, {"error": "UNAUTHORIZED_RECEIPT_SUBMISSION", "message": auth_err})
                return

            try:
                receipt = ExecutionReceipt.from_dict(data)
                if receipt.node_id.startswith("aiva-node-android"):
                    receipt_ok, receipt_error = validate_android_receipt(
                        receipt.to_dict(), self.orchestrator.security.cluster_token
                    )
                    if not receipt_ok:
                        self._send_json(401, {"error": receipt_error, "task_id": receipt.task_id})
                        return
                    receipt_nonce_ok, receipt_nonce_error = self.orchestrator.security.validate_nonce(receipt.nonce)
                    if not receipt_nonce_ok:
                        self._send_json(401, {"error": "ANDROID_RECEIPT_REPLAY_REJECTED", "message": receipt_nonce_error})
                        return
                recorded = self.orchestrator.record_node_receipt(receipt)
                if recorded:
                    self._send_json(200, {
                        "status": "acknowledged",
                        "task_id": receipt.task_id,
                        "timestamp": time.time(),
                    })
                else:
                    self._send_json(404, {
                        "error": "UNKNOWN_OR_EXPIRED_TASK",
                        "task_id": receipt.task_id,
                    })
            except Exception as e:
                self._send_json(400, {"error": f"RECEIPT_INGESTION_ERROR: {e}"})
            return

        # 3. Task Dispatch Endpoint
        if path in ("/tasks/dispatch", "/api/tasks/dispatch"):
            data = self._read_json_body()
            if not data:
                return

            capability = data.get("capability")
            action = data.get("action")
            parameters = data.get("parameters", {})
            target_node = data.get("target_node")
            timeout_seconds = int(data.get("timeout_seconds", 20))

            if not capability or not action:
                self._send_json(400, {"error": "MISSING_REQUIRED_FIELDS: capability and action required"})
                return

            # Execute task through orchestrator
            result = self.orchestrator.dispatch_task(
                capability=capability,
                action=action,
                parameters=parameters,
                target_node=target_node,
                timeout_seconds=timeout_seconds,
            )

            status_code = 200 if result.get("status") == "completed" else 422
            self._send_json(status_code, result)
            return

        self._send_json(404, {"error": "ENDPOINT_NOT_FOUND", "path": path})

    def _read_json_body(self) -> Optional[Dict[str, Any]]:
        content_length = int(self.headers.get("Content-Length", 0))
        if content_length <= 0:
            self._send_json(400, {"error": "EMPTY_REQUEST_BODY"})
            return None
        body = self.rfile.read(content_length)
        try:
            return json.loads(body.decode("utf-8"))
        except Exception as e:
            self._send_json(400, {"error": f"INVALID_JSON: {e}"})
            return None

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
        pass


class TaskGateway:
    """Task Gateway service hosting the central API and SSE stream."""

    def __init__(
        self,
        port: int = 5051,
        host: str = "0.0.0.0",
        orchestrator: Optional[TaskOrchestrator] = None,
    ):
        self.port = port
        self.host = host
        self.orchestrator = orchestrator or TaskOrchestrator()
        self._server: Optional[ThreadedGatewayServer] = None
        self._thread: Optional[threading.Thread] = None
        self._running = False

    def start(self, blocking: bool = False) -> None:
        if self._running:
            return
        self.orchestrator.start()
        handler_class = GatewayHTTPHandler
        handler_class.orchestrator = self.orchestrator

        self._server = ThreadedGatewayServer((self.host, self.port), handler_class)
        self._running = True
        logger.info(f"Task Gateway started on {self.host}:{self.port}")

        if blocking:
            try:
                self._server.serve_forever()
            except KeyboardInterrupt:
                self.stop()
        else:
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        self.orchestrator.stop()
        if self._server:
            self._server.shutdown()
            self._server.server_close()
        logger.info("Task Gateway stopped.")
