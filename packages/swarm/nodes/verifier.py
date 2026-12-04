"""AIVA Independent Verification Subsystem.

Performs adversarial, decoupled verification of task execution outcomes
against live OS process tables, physical disk state, and schema invariants.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import platform
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from .protocol import ExecutionReceipt, VerificationVerdict, TaskRequest
from .auth import NodeSecurityManager
from .receipt_signing import validate_android_receipt

logger = logging.getLogger("IndependentVerifier")


class TaskVerifier:
    """Rigorous post-execution verifier ensuring work was actually performed.
    
    Operates independently of the executor's reported success status.
    Routes process and disk inspection to the appropriate host context (local or remote).
    """

    def __init__(self, security_manager: Optional[NodeSecurityManager] = None):
        self.security = security_manager or NodeSecurityManager()

    def _is_local_node(self, node_id: str, node_transport_url: Optional[str]) -> bool:
        """Determines if the target node executes on the local host machine."""
        if node_id and node_id.lower() in ("aiva-node-pc-a", "pc-a", "pca"):
            return False
        if not node_transport_url:
            return True
        try:
            parsed = urllib.parse.urlparse(node_transport_url)
            host = (parsed.hostname or "").lower()
            port = parsed.port or 80
            local_hosts = ("127.0.0.1", "localhost", "0.0.0.0", platform.node().lower())
            if host not in local_hosts:
                return False
            if port not in (5052, 5062):
                return False
            if node_id and "pc-b" not in node_id.lower():
                return False
            return True
        except Exception:
            return False

    def _query_remote_node_verification(
        self,
        node_transport_url: str,
        verification_type: str,
        task_id: str,
        parameters: Dict[str, Any],
        timeout: float = 5.0,
    ) -> Tuple[bool, Dict[str, Any], Optional[str]]:
        """Sends authenticated read-only verification query to remote node agent."""
        endpoint = f"{node_transport_url.rstrip('/')}/verify"
        payload = json.dumps({
            "task_id": task_id,
            "verification_type": verification_type,
            "parameters": parameters,
            "timestamp": time.time(),
        }).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-AIVA-Node-Token": self.security.cluster_token,
            "X-AIVA-Timestamp": str(time.time()),
        }
        try:
            req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return True, data, None
                return False, {}, f"Remote node returned HTTP {resp.status}"
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", errors="ignore")
            return False, {}, f"Remote verification HTTP {he.code}: {err_body}"
        except Exception as e:
            return False, {}, f"Remote verification connection error: {e}"

    def verify_task_execution(
        self,
        task: TaskRequest,
        receipt: ExecutionReceipt,
        node_transport_url: Optional[str] = None,
        node_identity: Optional[Any] = None,
    ) -> VerificationVerdict:
        """Independently verifies task results based on physical system evidence."""
        passed: List[str] = []
        failed: List[str] = []
        evidence: Dict[str, Any] = {}

        # 1. Base sanity: Executor reported completion
        if receipt.status != "completed":
            failed.append("EXECUTOR_REPORTED_NON_COMPLETION")
            return VerificationVerdict(
                task_id=task.task_id,
                node_id=receipt.node_id,
                verified=False,
                status="VERIFICATION_FAILED",
                checks_passed=passed,
                checks_failed=failed,
                evidence={"receipt_status": receipt.status, "receipt_error": receipt.error},
                audit_notes="Verification aborted because execution receipt indicated failure.",
            )
        passed.append("EXECUTOR_REPORTED_COMPLETION")

        # 2. Task ID, Node ID, and Action parity check
        if receipt.task_id != task.task_id:
            failed.append(f"TASK_ID_MISMATCH: expected {task.task_id}, got {receipt.task_id}")
        else:
            passed.append("TASK_ID_MATCH")

        if task.target_node and task.target_node.lower() not in ("auto", "none", ""):
            if receipt.node_id != task.target_node:
                failed.append(f"TARGET_NODE_MISMATCH: expected {task.target_node}, got {receipt.node_id}")
            else:
                passed.append("TARGET_NODE_MATCH")

        if receipt.action != task.action:
            failed.append(f"ACTION_MISMATCH: expected {task.action}, got {receipt.action}")
        else:
            passed.append("ACTION_MATCH")

        # Android receipts use the versioned canonical format, which authenticates
        # all routing fields, millisecond timestamps, nonce, and result/evidence.
        if task.capability.startswith("android_"):
            if not self.security.cluster_token:
                failed.append("CLUSTER_TOKEN_UNAVAILABLE_FOR_SIGNATURE_VERIFICATION")
            elif not receipt.signature or not receipt.nonce:
                failed.append("ANDROID_RECEIPT_SIGNATURE_OR_NONCE_MISSING")
            else:
                receipt_ok, receipt_error = validate_android_receipt(
                    receipt.to_dict(), self.security.cluster_token
                )
                if receipt_ok:
                    passed.append("CRYPTOGRAPHIC_SIGNATURE_VERIFIED")
                    passed.append("ANDROID_RECEIPT_TIMESTAMP_FRESH")
                else:
                    failed.append(receipt_error)
        elif receipt.signature:
            # Preserve signature verification for legacy non-Android agents.
            cluster_token = self.security.cluster_token
            if cluster_token:
                expected_msg = f"{receipt.task_id}:{receipt.node_id}:{receipt.status}:{receipt.completed_at}"
                expected_sig = hmac.new(cluster_token.encode("utf-8"), expected_msg.encode("utf-8"), hashlib.sha256).hexdigest()
                if hmac.compare_digest(receipt.signature, expected_sig):
                    passed.append("CRYPTOGRAPHIC_SIGNATURE_VERIFIED")
                else:
                    failed.append("CRYPTOGRAPHIC_SIGNATURE_FORGERY_DETECTED")
            else:
                failed.append("CLUSTER_TOKEN_UNAVAILABLE_FOR_SIGNATURE_VERIFICATION")

        capability = task.capability
        action = task.action

        # 3. Capability-Specific Verification
        if capability == "application_launch":
            self._verify_application_launch(task, receipt, passed, failed, evidence, node_transport_url)
        elif capability == "file_operations":
            self._verify_file_operation(task, receipt, passed, failed, evidence, node_transport_url)
        elif capability == "system_info":
            self._verify_system_info(task, receipt, passed, failed, evidence)
        elif capability == "android_system_info":
            self._verify_android_system_info(task, receipt, passed, failed, evidence)
        elif capability == "android_app_launch":
            self._verify_android_app_launch(task, receipt, passed, failed, evidence)
        elif capability == "android_notification":
            self._verify_android_notification(task, receipt, passed, failed, evidence)
        elif capability == "android_note_action":
            self._verify_android_note_action(task, receipt, passed, failed, evidence)
        elif capability == "android_voice_interaction":
            self._verify_android_voice_interaction(task, receipt, passed, failed, evidence)
        else:
            failed.append(f"UNSUPPORTED_VERIFICATION_CAPABILITY: {capability}")

        is_verified = (len(failed) == 0)
        verdict_status = "VERIFIED" if is_verified else "VERIFICATION_FAILED"

        audit_notes = (
            f"Verification complete for {task.task_id} on {receipt.node_id}. "
            f"Checks passed: {len(passed)}, checks failed: {len(failed)}."
        )

        return VerificationVerdict(
            task_id=task.task_id,
            node_id=receipt.node_id,
            verified=is_verified,
            status=verdict_status,
            checks_passed=passed,
            checks_failed=failed,
            evidence=evidence,
            timestamp=time.time(),
            audit_notes=audit_notes,
        )

    def _verify_application_launch(
        self,
        task: TaskRequest,
        receipt: ExecutionReceipt,
        passed: List[str],
        failed: List[str],
        evidence: Dict[str, Any],
        node_transport_url: Optional[str] = None,
    ) -> None:
        """Verifies application launch by checking OS process table in the correct host context."""
        pid = receipt.result.get("pid")
        process_name = receipt.result.get("process_name")

        if not pid or not isinstance(pid, int):
            failed.append("MISSING_OR_INVALID_PID_IN_RECEIPT")
            return

        evidence["inspected_pid"] = pid
        evidence["expected_process_name"] = process_name

        is_local = self._is_local_node(receipt.node_id, node_transport_url)
        evidence["verification_host_context"] = "local" if is_local else f"remote:{receipt.node_id}"

        if is_local:
            # Local OS Process Table Query
            process_found = False
            live_name = ""

            try:
                import psutil
                if psutil.pid_exists(pid):
                    proc = psutil.Process(pid)
                    if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                        process_found = True
                        live_name = proc.name()
            except Exception as e:
                evidence["psutil_lookup_error"] = str(e)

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
                except Exception as e:
                    evidence["tasklist_lookup_error"] = str(e)

            evidence["live_process_detected"] = process_found
            evidence["live_process_name"] = live_name

            if process_found:
                passed.append(f"PROCESS_EXISTS_IN_OS_TABLE: PID {pid}")
                passed.append(f"PROCESS_EXISTS_IN_LOCAL_OS_TABLE: PID {pid}")
                if process_name and live_name:
                    if process_name.lower() in live_name.lower() or live_name.lower() in process_name.lower():
                        passed.append(f"PROCESS_NAME_MATCH: {live_name} matches {process_name}")
                    else:
                        failed.append(f"PROCESS_NAME_MISMATCH: PID {pid} is '{live_name}', expected '{process_name}'")
            else:
                failed.append(f"PROCESS_NOT_FOUND_IN_OS_TABLE: PID {pid}")
                failed.append(f"PROCESS_NOT_FOUND_IN_LOCAL_OS_TABLE: PID {pid}")

        else:
            # Remote Node Process Table Query
            if not node_transport_url:
                failed.append("MISSING_REMOTE_NODE_TRANSPORT_URL")
                return

            query_params = {
                "pid": pid,
                "expected_process_name": process_name,
                "started_at": task.issued_at,
            }
            ok, remote_data, err = self._query_remote_node_verification(
                node_transport_url, "process", task.task_id, query_params
            )
            evidence["remote_inspection_data"] = remote_data

            if not ok or not remote_data:
                failed.append(f"REMOTE_VERIFICATION_UNAVAILABLE: {err}")
                return

            if not remote_data.get("success"):
                failed.append(f"REMOTE_VERIFICATION_FAILED: {remote_data.get('error')}")
                return

            process_found = remote_data.get("process_exists", False)
            live_name = remote_data.get("live_process_name", "")
            status = remote_data.get("process_status", "unknown")
            create_time = remote_data.get("create_time", 0.0)

            evidence["live_process_detected"] = process_found
            evidence["live_process_name"] = live_name
            evidence["remote_process_status"] = status
            evidence["remote_create_time"] = create_time

            if process_found:
                passed.append(f"PROCESS_EXISTS_IN_REMOTE_OS_TABLE [{receipt.node_id}]: PID {pid}")
                if process_name and live_name:
                    if process_name.lower() in live_name.lower() or live_name.lower() in process_name.lower():
                        passed.append(f"PROCESS_NAME_MATCH: {live_name} matches {process_name}")
                    else:
                        failed.append(f"PROCESS_NAME_MISMATCH: PID {pid} is '{live_name}', expected '{process_name}'")
                # PID Reuse Check: process creation time must not be older than task issuance by more than 10s
                if create_time > 0 and task.issued_at > 0:
                    if create_time < (task.issued_at - 10.0):
                        failed.append(f"PID_REUSE_DETECTED: process started at {create_time}, task issued at {task.issued_at}")
                    else:
                        passed.append("PROCESS_CREATION_TIME_CONSISTENT")
            else:
                failed.append(f"PROCESS_NOT_FOUND_IN_REMOTE_OS_TABLE [{receipt.node_id}]: PID {pid}")

    def _verify_file_operation(
        self,
        task: TaskRequest,
        receipt: ExecutionReceipt,
        passed: List[str],
        failed: List[str],
        evidence: Dict[str, Any],
        node_transport_url: Optional[str] = None,
    ) -> None:
        """Verifies file operations in the correct host context (local or remote)."""
        action = task.action
        file_path = receipt.result.get("file_path") or task.parameters.get("file_path")
        
        if not file_path:
            failed.append("MISSING_FILE_PATH_IN_RECEIPT")
            return

        is_local = self._is_local_node(receipt.node_id, node_transport_url)
        evidence["verification_host_context"] = "local" if is_local else f"remote:{receipt.node_id}"

        if is_local:
            # Local workspace inspection
            path_ok, path_err, canonical_path = self.security.sandbox_file_path(str(file_path))
            if not path_ok or not canonical_path:
                failed.append(f"PATH_SANDBOX_VIOLATION: {path_err}")
                return
            passed.append("PATH_WITHIN_WORKSPACE_SANDBOX")
            evidence["inspected_path"] = canonical_path

            if action == "create_file":
                expected_content = task.parameters.get("content", "")
                if not os.path.exists(canonical_path):
                    failed.append(f"PHYSICAL_FILE_MISSING: {canonical_path}")
                    evidence["physical_file_exists"] = False
                else:
                    passed.append("PHYSICAL_FILE_EXISTS_ON_DISK")
                    evidence["physical_file_exists"] = True
                    try:
                        with open(canonical_path, "r", encoding="utf-8") as f:
                            actual_content = f.read()
                        
                        if actual_content == expected_content:
                            passed.append("FILE_CONTENT_EXACT_MATCH")
                        else:
                            failed.append("FILE_CONTENT_MISMATCH")
                        
                        evidence["actual_size_bytes"] = len(actual_content.encode("utf-8"))
                        evidence["actual_sha256"] = hashlib.sha256(actual_content.encode("utf-8")).hexdigest()
                    except Exception as e:
                        failed.append(f"FILE_READ_ERROR: {e}")

            elif action == "read_file":
                reported_content = receipt.result.get("content")
                if not os.path.exists(canonical_path):
                    failed.append(f"PHYSICAL_FILE_MISSING: {canonical_path}")
                else:
                    passed.append("PHYSICAL_FILE_EXISTS")
                    try:
                        with open(canonical_path, "r", encoding="utf-8") as f:
                            disk_content = f.read()
                        if disk_content == reported_content:
                            passed.append("READ_CONTENT_VERIFIED_AGAINST_DISK")
                        else:
                            failed.append("READ_CONTENT_DIFFERS_FROM_DISK")
                    except Exception as e:
                        failed.append(f"FILE_VERIFY_READ_ERROR: {e}")

            elif action == "delete_file":
                if os.path.exists(canonical_path):
                    failed.append(f"FILE_STILL_EXISTS_AFTER_DELETE: {canonical_path}")
                    evidence["file_exists_on_disk"] = True
                else:
                    passed.append("FILE_ABSENCE_CONFIRMED_ON_DISK")
                    evidence["file_exists_on_disk"] = False

        else:
            # Remote Node Disk Inspection
            if not node_transport_url:
                failed.append("MISSING_REMOTE_NODE_TRANSPORT_URL")
                return

            query_params = {
                "file_path": str(file_path),
                "action": action,
            }
            ok, remote_data, err = self._query_remote_node_verification(
                node_transport_url, "file", task.task_id, query_params
            )
            evidence["remote_inspection_data"] = remote_data

            if not ok or not remote_data:
                failed.append(f"REMOTE_VERIFICATION_UNAVAILABLE: {err}")
                return

            if not remote_data.get("success"):
                failed.append(f"REMOTE_FILE_VERIFICATION_FAILED: {remote_data.get('error')}")
                return

            if action == "delete_file":
                deleted = remote_data.get("file_confirmed_deleted", False)
                if deleted:
                    passed.append(f"REMOTE_FILE_ABSENCE_CONFIRMED [{receipt.node_id}]")
                else:
                    failed.append(f"REMOTE_FILE_STILL_EXISTS_AFTER_DELETE [{receipt.node_id}]")
            else:
                exists = remote_data.get("file_exists", False)
                if exists:
                    passed.append(f"REMOTE_PHYSICAL_FILE_EXISTS [{receipt.node_id}]")
                    # Content / SHA match check
                    expected_content = task.parameters.get("content")
                    if expected_content is not None:
                        expected_sha = hashlib.sha256(expected_content.encode("utf-8")).hexdigest()
                        if remote_data.get("sha256") == expected_sha:
                            passed.append("REMOTE_FILE_CONTENT_SHA256_MATCH")
                        else:
                            failed.append("REMOTE_FILE_CONTENT_SHA256_MISMATCH")
                else:
                    failed.append(f"REMOTE_PHYSICAL_FILE_MISSING [{receipt.node_id}]")

    def _verify_system_info(
        self,
        task: TaskRequest,
        receipt: ExecutionReceipt,
        passed: List[str],
        failed: List[str],
        evidence: Dict[str, Any],
    ) -> None:
        """Verifies diagnostic system info matches valid structural and hardware invariants."""
        res = receipt.result
        hostname = res.get("hostname")
        cpu_cores = res.get("cpu_cores")
        os_name = res.get("os")

        if hostname and isinstance(hostname, str) and len(hostname) > 0:
            passed.append(f"VALID_HOSTNAME: {hostname}")
            evidence["verified_hostname"] = hostname
        else:
            failed.append("INVALID_OR_EMPTY_HOSTNAME")

        if cpu_cores and isinstance(cpu_cores, int) and cpu_cores > 0:
            passed.append(f"VALID_CPU_CORES: {cpu_cores}")
            evidence["verified_cpu_cores"] = cpu_cores
        else:
            failed.append(f"INVALID_CPU_CORES: {cpu_cores}")

        if os_name and isinstance(os_name, str):
            passed.append(f"VALID_OS_NAME: {os_name}")
            evidence["verified_os"] = os_name
        else:
            failed.append("INVALID_OS_NAME")

    def _verify_android_system_info(
        self,
        task: TaskRequest,
        receipt: ExecutionReceipt,
        passed: List[str],
        failed: List[str],
        evidence: Dict[str, Any],
    ) -> None:
        """Verifies Android system telemetry fields."""
        res = receipt.result
        required_fields = ["os_version", "sdk_level", "model", "battery_pct"]
        for f in required_fields:
            if f not in res:
                failed.append(f"MISSING_TELEMETRY_FIELD: {f}")
            else:
                passed.append(f"TELEMETRY_FIELD_PRESENT: {f}")
        evidence["verified_telemetry"] = {f: res.get(f) for f in required_fields if f in res}

    def _verify_android_app_launch(
        self,
        task: TaskRequest,
        receipt: ExecutionReceipt,
        passed: List[str],
        failed: List[str],
        evidence: Dict[str, Any],
    ) -> None:
        """Verifies Android application launch outcome."""
        res = receipt.result
        pkg = res.get("package_name")
        launch_success = res.get("launch_success")

        allowed_pkgs = {
            "com.vivo.notes",
            "com.android.settings",
            "com.google.android.calculator",
            "com.android.calculator2",
            "com.vivo.calculator",
            "com.google.android.calendar",
            "com.google.android.keep",
        }

        if not pkg:
            failed.append("MISSING_PACKAGE_NAME_IN_RECEIPT")
        elif pkg not in allowed_pkgs:
            failed.append(f"PACKAGE_NOT_IN_ALLOWLIST: {pkg}")
        else:
            passed.append("PACKAGE_NAME_VERIFIED")

        if not launch_success:
            failed.append("LAUNCH_REPORTED_FAILURE")
        else:
            passed.append("LAUNCH_CONFIRMED_SUCCESS")
        evidence["launched_package"] = pkg

    def _verify_android_notification(
        self,
        task: TaskRequest,
        receipt: ExecutionReceipt,
        passed: List[str],
        failed: List[str],
        evidence: Dict[str, Any],
    ) -> None:
        """Verifies notification dispatch."""
        res = receipt.result
        if not res.get("posted"):
            failed.append("NOTIFICATION_NOT_POSTED")
        else:
            passed.append("NOTIFICATION_POSTED")
        evidence["notification_id"] = res.get("notification_id")

    def _verify_android_note_action(
        self,
        task: TaskRequest,
        receipt: ExecutionReceipt,
        passed: List[str],
        failed: List[str],
        evidence: Dict[str, Any],
    ) -> None:
        """Verifies note creation action with app-private storage enforcement."""
        res = receipt.result
        evidence_dict = receipt.evidence or {}
        storage_path = str(res.get("relative_storage_id") or res.get("storage_path") or evidence_dict.get("storage_path") or "")

        if not res.get("success"):
            failed.append("NOTE_ACTION_REPORTED_FAILURE")
            return

        passed.append("NOTE_ACTION_CONFIRMED_SUCCESS")

        # Enforce app-private storage: must be relative path in notes/ and NOT /data/local/tmp or absolute path
        if "/data/local/tmp" in storage_path or storage_path.startswith("/") or ".." in storage_path or "\\" in storage_path:
            failed.append(f"INSECURE_OR_EXPOSED_NOTE_STORAGE_PATH: {storage_path}")
        elif storage_path in ("notes/aiva_notes.txt", "private://notes/aiva_notes.txt") or storage_path.startswith("notes/"):
            passed.append("APP_PRIVATE_SANDBOX_STORAGE_VERIFIED")
        else:
            failed.append(f"UNRECOGNIZED_STORAGE_PATH: {storage_path}")

        evidence["note_action"] = res.get("action")
        evidence["verified_storage_id"] = storage_path

    def _verify_android_voice_interaction(
        self,
        task: TaskRequest,
        receipt: ExecutionReceipt,
        passed: List[str],
        failed: List[str],
        evidence: Dict[str, Any],
    ) -> None:
        """Verifies safe voice TTS interaction."""
        res = receipt.result
        if res.get("microphone_activated"):
            failed.append("SILENT_MIC_ACTIVATION_SECURITY_VIOLATION")
        else:
            passed.append("MIC_MUTED_SECURITY_COMPLIANT")
        if res.get("spoken"):
            passed.append("TTS_SPOKEN_CONFIRMED")
        evidence["spoken_text"] = res.get("text")
