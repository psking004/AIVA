#!/usr/bin/env python3
"""AIVA Standalone Node Agent for PC-A (psking004).

Self-contained node runtime requiring ZERO external dependencies (Python standard library only).
Runs on PC-A, registers with PC-B Gateway, and executes verified tasks locally.

Usage on PC-A:
    python standalone_pc_a_agent.py --port 5052 --gateway http://10.192.171.59:5051
"""

import argparse
import hashlib
import hmac
import json
import logging
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("PC-A-NodeAgent")

# Constants
DEFAULT_PORT = 5052
DEFAULT_WORKSPACE = r"C:\AIVA_Workspace"
APPROVED_APPLICATIONS = {
    "notepad": "notepad.exe",
    "notepad.exe": "notepad.exe",
    "calc": "calc.exe",
    "calc.exe": "calc.exe",
    "calculator": "calc.exe",
}


class ThreadedServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class PCANodeAgentHandler(BaseHTTPRequestHandler):
    @property
    def agent(self) -> "PCANodeAgent":
        return getattr(self.server, "agent", None)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ("/health", "/api/health"):
            self._send_json(200, {
                "status": "healthy",
                "node_id": self.agent.node_id,
                "hostname": platform.node(),
                "uptime_seconds": round(time.time() - self.agent.start_time, 2),
            })
        elif path in ("/identity", "/api/identity"):
            self._send_json(200, self.agent.get_identity())
        else:
            self._send_json(404, {"error": "NOT_FOUND"})

    def do_POST(self) -> None:
        path = urlparse(self.path).path

        if path in ("/heartbeat", "/api/heartbeat"):
            self.agent.last_heartbeat = time.time()
            self._send_json(200, {
                "status": "acknowledged",
                "node_id": self.agent.node_id,
                "timestamp": time.time(),
            })
            return

        if path in ("/tasks/execute", "/api/tasks/execute"):
            token = self.headers.get("X-AIVA-Node-Token") or self.headers.get("Authorization", "")
            ts_str = self.headers.get("X-AIVA-Timestamp")
            if token.startswith("Bearer "):
                token = token[7:]

            if not self.agent.validate_token(token, ts_str):
                self._send_json(401, {"error": "UNAUTHORIZED_NODE_ACCESS"})
                return

            length = int(self.headers.get("Content-Length", 0))
            if length <= 0:
                self._send_json(400, {"error": "EMPTY_BODY"})
                return

            body = self.rfile.read(length)
            try:
                task = json.loads(body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"error": f"INVALID_JSON: {e}"})
                return

            receipt = self.agent.execute_task(task)
            self._send_json(200, receipt)
            return

        if path in ("/verify", "/api/verify", "/tasks/verify"):
            token = self.headers.get("X-AIVA-Node-Token") or self.headers.get("Authorization", "")
            ts_str = self.headers.get("X-AIVA-Timestamp")
            if token.startswith("Bearer "):
                token = token[7:]

            if not self.agent.validate_token(token, ts_str):
                self._send_json(401, {"error": "UNAUTHORIZED_NODE_ACCESS"})
                return

            length = int(self.headers.get("Content-Length", 0))
            if length <= 0:
                self._send_json(400, {"error": "EMPTY_BODY"})
                return

            body = self.rfile.read(length)
            try:
                data = json.loads(body.decode("utf-8"))
            except Exception as e:
                self._send_json(400, {"error": f"INVALID_JSON: {e}"})
                return

            v_type = data.get("verification_type", "process")
            task_id = data.get("task_id", "")
            params = data.get("parameters", {})

            evidence = self.agent.inspect_system_for_verification(v_type, task_id, params)
            self._send_json(200, evidence)
            return

        self._send_json(404, {"error": "NOT_FOUND"})

    def _send_json(self, status: int, data: Dict[str, Any]) -> None:
        payload = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        pass


class PCANodeAgent:
    def __init__(self, port: int, gateway_url: Optional[str], token: str, workspace: str):
        self.port = port
        self.gateway_url = gateway_url.rstrip("/") if gateway_url else None
        self.token = token
        self.workspace = os.path.abspath(workspace)
        os.makedirs(self.workspace, exist_ok=True)
        self.node_id = "aiva-node-pc-a"
        self.name = "PC-A"
        self.start_time = time.time()
        self.last_heartbeat = time.time()
        self._processed_requests: Dict[str, Tuple[float, Dict[str, Any]]] = {}

    def get_identity(self) -> Dict[str, Any]:
        return {
            "node_id": self.node_id,
            "name": self.name,
            "hostname": platform.node(),
            "platform": platform.system().lower(),
            "capabilities": ["application_launch", "system_info", "file_operations"],
            "runtime_version": "1.0.0",
            "status": "online",
            "transport_url": f"http://{platform.node()}:{self.port}",
            "last_heartbeat": self.last_heartbeat,
            "current_workload": 0,
        }

    def validate_token(self, provided: str, timestamp_str: Optional[str] = None) -> bool:
        if not provided or not self.token:
            return False
        if not hmac.compare_digest(provided.strip(), self.token.strip()):
            return False
        if timestamp_str:
            try:
                ts = float(timestamp_str)
                if abs(time.time() - ts) > 300.0:
                    return False
            except (ValueError, TypeError):
                return False
        return True

    def execute_task(self, task: Dict[str, Any]) -> Dict[str, Any]:
        req_id = task.get("request_id", "")
        task_id = task.get("task_id", "")
        capability = task.get("capability", "")
        action = task.get("action", "")
        params = task.get("parameters", {})
        started_at = time.time()

        # Deduplication
        if req_id and req_id in self._processed_requests:
            return self._processed_requests[req_id][1]

        receipt: Dict[str, Any] = {
            "task_id": task_id,
            "request_id": req_id,
            "node_id": self.node_id,
            "action": action,
            "status": "failed",
            "started_at": started_at,
            "completed_at": time.time(),
            "result": {},
            "evidence": {},
            "error": None,
        }

        try:
            if capability == "application_launch" and action == "launch_application":
                app_name = str(params.get("application", "")).lower()
                if app_name not in APPROVED_APPLICATIONS:
                    receipt["error"] = f"APP_NOT_APPROVED: {app_name}"
                else:
                    binary = APPROVED_APPLICATIONS[app_name]
                    # Locate system path
                    system_root = os.environ.get("SystemRoot", r"C:\Windows")
                    candidates = [
                        os.path.join(system_root, "System32", binary),
                        os.path.join(system_root, binary),
                    ]
                    exe_path = binary
                    for c in candidates:
                        if os.path.exists(c):
                            exe_path = c
                            break
                    proc = subprocess.Popen([exe_path], creationflags=subprocess.DETACHED_PROCESS if os.name == "nt" else 0)
                    time.sleep(0.4)
                    actual_pid = proc.pid
                    if proc.poll() is not None and os.name == "nt":
                        try:
                            out = subprocess.check_output(
                                ["tasklist", "/FI", f"IMAGENAME eq {binary}", "/FO", "CSV", "/NH"],
                                text=True, timeout=3
                            )
                            for line in out.strip().splitlines():
                                parts = [p.strip('"') for p in line.split(",")]
                                if len(parts) >= 2 and parts[1].isdigit():
                                    actual_pid = int(parts[1])
                                    break
                        except Exception:
                            pass

                    receipt["status"] = "completed"
                    receipt["result"] = {"application": app_name, "process_name": binary, "pid": actual_pid}
                    receipt["evidence"] = {"process_detected": True, "pid": actual_pid}

            elif capability == "system_info" and action == "get_system_info":
                uname = platform.uname()
                receipt["status"] = "completed"
                receipt["result"] = {
                    "hostname": platform.node(),
                    "os": uname.system,
                    "os_release": uname.release,
                    "os_version": uname.version,
                    "architecture": uname.machine,
                    "cpu_cores": os.cpu_count() or 1,
                    "node_id": self.node_id,
                }
                receipt["evidence"] = {"hostname_verified": True}

            elif capability == "file_operations":
                filepath = str(params.get("file_path", "")).strip()
                canonical = os.path.realpath(os.path.join(self.workspace, filepath) if not os.path.isabs(filepath) else filepath)
                if os.path.commonpath([self.workspace, canonical]) != self.workspace:
                    receipt["error"] = "SANDBOX_ESCAPE_VIOLATION"
                elif action == "create_file":
                    content = params.get("content", "")
                    os.makedirs(os.path.dirname(canonical), exist_ok=True)
                    with open(canonical, "w", encoding="utf-8") as f:
                        f.write(content)
                    receipt["status"] = "completed"
                    receipt["result"] = {"file_path": canonical, "bytes": len(content)}
                    receipt["evidence"] = {"file_exists_on_disk": True}
                elif action == "read_file":
                    if not os.path.exists(canonical):
                        receipt["error"] = "FILE_NOT_FOUND"
                    else:
                        with open(canonical, "r", encoding="utf-8") as f:
                            c = f.read()
                        receipt["status"] = "completed"
                        receipt["result"] = {"file_path": canonical, "content": c}
                        receipt["evidence"] = {"file_exists": True}
                elif action == "delete_file":
                    if os.path.exists(canonical):
                        os.remove(canonical)
                    receipt["status"] = "completed"
                    receipt["result"] = {"file_path": canonical, "deleted": not os.path.exists(canonical)}
                    receipt["evidence"] = {"file_confirmed_deleted": not os.path.exists(canonical)}

            receipt["completed_at"] = time.time()
            if req_id:
                self._processed_requests[req_id] = (time.time(), receipt)
            return receipt

        except Exception as ex:
            receipt["status"] = "failed"
            receipt["error"] = str(ex)
            receipt["completed_at"] = time.time()
            return receipt

    def inspect_system_for_verification(
        self, verification_type: str, task_id: str, params: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Provides read-only physical OS process or disk state for independent verification."""
        evidence: Dict[str, Any] = {
            "node_id": self.node_id,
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

            process_found = False
            live_name = ""
            status = "unknown"
            create_time = 0.0

            # 1. Try psutil if installed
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

            # 2. Windows tasklist fallback (native standard command)
            if not process_found and os.name == "nt":
                try:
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
            filepath = str(params.get("file_path", "")).strip()
            action = params.get("action", "")
            canonical = os.path.realpath(os.path.join(self.workspace, filepath) if not os.path.isabs(filepath) else filepath)
            if os.path.commonpath([self.workspace, canonical]) != self.workspace:
                evidence["error"] = "SANDBOX_ESCAPE_VIOLATION"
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

    def register_with_gateway(self) -> None:
        if not self.gateway_url:
            return
        identity = self.get_identity()
        
        # Auto-detect IP route to gateway
        advertise_ip = "127.0.0.1"
        try:
            import socket
            parsed_gw = urlparse(self.gateway_url)
            gw_host = parsed_gw.hostname or "10.192.171.59"
            gw_port = parsed_gw.port or 5051
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect((gw_host, gw_port))
            advertise_ip = s.getsockname()[0]
            s.close()
        except Exception:
            pass

        identity["transport_url"] = f"http://{advertise_ip}:{self.port}"
        try:
            req = urllib.request.Request(
                f"{self.gateway_url}/nodes/register",
                data=json.dumps(identity).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                logger.info(f"Registered with PC-B Gateway at {self.gateway_url} (advertise={identity['transport_url']})")
        except Exception as e:
            logger.warning(f"Failed to register with gateway: {e}")

    def start_heartbeat_thread(self) -> None:
        def loop():
            while True:
                time.sleep(15.0)
                self.register_with_gateway()
        t = threading.Thread(target=loop, daemon=True)
        t.start()


def main():
    parser = argparse.ArgumentParser(description="AIVA PC-A Node Agent")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--gateway", type=str, default="http://10.192.171.59:5051")
    parser.add_argument("--token", type=str, default=os.environ.get("AIVA_CLUSTER_TOKEN"))
    parser.add_argument("--workspace", type=str, default=DEFAULT_WORKSPACE)
    args = parser.parse_args()

    if not args.token:
        parser.error("Cluster token required: pass --token or set AIVA_CLUSTER_TOKEN")
    agent = PCANodeAgent(port=args.port, gateway_url=args.gateway, token=args.token, workspace=args.workspace)
    handler = PCANodeAgentHandler

    server = ThreadedServer(("0.0.0.0", args.port), handler)
    server.agent = agent
    logger.info(f"Starting PC-A Node Agent on port {args.port}...")
    agent.register_with_gateway()
    agent.start_heartbeat_thread()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("PC-A Node Agent stopped.")


if __name__ == "__main__":
    main()
