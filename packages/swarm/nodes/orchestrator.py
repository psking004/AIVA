"""AIVA Distributed Task Orchestrator.

Maintains the cluster node registry, heartbeat monitoring, capability-aware routing,
authenticated task dispatch, execution receipt collection, decoupled verification,
and real-time lifecycle event publishing.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import urllib.error
import urllib.request
import uuid
from typing import Any, Dict, List, Optional, Tuple

from .auth import NodeSecurityManager
from .event_bus import TaskEventBus
from .protocol import (
    NodeIdentity,
    TaskRequest,
    ExecutionReceipt,
    VerificationVerdict,
    TaskState,
)
from .verifier import TaskVerifier

logger = logging.getLogger("TaskOrchestrator")


class NodeRegistry:
    """Thread-safe registry for cluster compute nodes."""

    def __init__(self, stale_timeout_seconds: float = 30.0):
        self._nodes: Dict[str, NodeIdentity] = {}
        self._lock = threading.Lock()
        self.stale_timeout_seconds = stale_timeout_seconds

    def register_node(self, node: NodeIdentity) -> NodeIdentity:
        with self._lock:
            existing = self._nodes.get(node.node_id)
            if existing and existing.installation_id and node.installation_id:
                if existing.installation_id != node.installation_id:
                    # Identity collision prevention: different installation attempted same node_id
                    node.node_id = f"{node.node_id}-{node.installation_id[:8]}"
                    logger.warning(
                        f"Identity collision detected! Re-assigning node_id to '{node.node_id}'"
                    )
            node.last_heartbeat = time.time()
            node.status = "online"
            self._nodes[node.node_id] = node
            logger.info(f"Registered node [{node.node_id}] ({node.name}) at {node.transport_url}")
            return node

    def update_heartbeat(
        self,
        node_id: str,
        workload: Optional[int] = None,
        telemetry: Optional[Dict[str, Any]] = None,
        status: Optional[str] = None,
        capabilities: Optional[List[str]] = None,
    ) -> bool:
        with self._lock:
            node = self._nodes.get(node_id)
            if node:
                node.last_heartbeat = time.time()
                if status:
                    node.status = status
                else:
                    node.status = "online"
                if workload is not None:
                    node.current_workload = workload
                if telemetry:
                    node.telemetry = telemetry
                if capabilities:
                    node.capabilities = capabilities
                return True
            return False

    def get_node(self, node_id: str) -> Optional[NodeIdentity]:
        with self._lock:
            return self._nodes.get(node_id)

    def find_node(self, identifier: str) -> Optional[NodeIdentity]:
        """Finds node by node_id, name, or alias (e.g. 'pc-a', 'pc-b')."""
        clean_id = identifier.strip().lower()
        with self._lock:
            for n in self._nodes.values():
                if n.node_id.lower() == clean_id:
                    return n
                if n.name.lower() == clean_id:
                    return n
                if clean_id in ("pc-a", "pca") and "pc-a" in n.node_id.lower():
                    return n
                if clean_id in ("pc-b", "pcb") and "pc-b" in n.node_id.lower():
                    return n
                if clean_id in ("android", "mobile", "phone", "iqoo-neo-10") and (
                    "android" in n.node_id.lower() or n.platform.lower() == "android"
                ):
                    return n
        return None

    def list_nodes(self) -> List[NodeIdentity]:
        with self._lock:
            now = time.time()
            nodes_copy = []
            for n in self._nodes.values():
                # Refresh online status based on heartbeat
                if now - n.last_heartbeat > self.stale_timeout_seconds:
                    n.status = "offline"
                nodes_copy.append(NodeIdentity.from_dict(n.to_dict()))
            return nodes_copy


class TaskOrchestrator:
    """Central orchestrator for distributed task routing, dispatch, and verification."""

    def __init__(
        self,
        security_manager: Optional[NodeSecurityManager] = None,
        event_bus: Optional[TaskEventBus] = None,
        verifier: Optional[TaskVerifier] = None,
    ):
        self.security = security_manager or NodeSecurityManager()
        self.event_bus = event_bus or TaskEventBus()
        self.verifier = verifier or TaskVerifier(security_manager=self.security)
        self.registry = NodeRegistry()

        # Track active and historical tasks
        self._tasks: Dict[str, Dict[str, Any]] = {}
        self._task_lock = threading.Lock()

        # Outbound node task queue and receipt synchronization
        self._outbound_task_queues: Dict[str, List[TaskRequest]] = {}
        self._pending_receipt_events: Dict[str, threading.Event] = {}
        self._pending_tasks: Dict[str, TaskRequest] = {}
        self._completed_receipts: Dict[str, ExecutionReceipt] = {}
        self._queue_lock = threading.Lock()

        # Background heartbeat poller
        self._poller_thread: Optional[threading.Thread] = None
        self._running = False

    def start(self) -> None:
        """Starts background monitoring."""
        if self._running:
            return
        self._running = True
        self._poller_thread = threading.Thread(target=self._heartbeat_loop, daemon=True)
        self._poller_thread.start()

    def stop(self) -> None:
        self._running = False

    def _heartbeat_loop(self) -> None:
        """Periodically polls registered nodes to verify live responsiveness."""
        while self._running:
            nodes = self.registry.list_nodes()
            for node in nodes:
                if not node.transport_url:
                    continue
                try:
                    url = f"{node.transport_url.rstrip('/')}/health"
                    req = urllib.request.Request(
                        url,
                        headers={"X-AIVA-Node-Token": self.security.cluster_token},
                    )
                    with urllib.request.urlopen(req, timeout=2.0) as resp:
                        if resp.status == 200:
                            data = json.loads(resp.read().decode("utf-8"))
                            self.registry.update_heartbeat(node.node_id)
                            self.event_bus.publish_event(
                                event_type="node.heartbeat",
                                task_id="",
                                target_node=node.node_id,
                                state="online",
                                payload=data,
                            )
                except Exception:
                    # Node failed heartbeat check
                    if node.status == "online":
                        node.status = "offline"
                        self.event_bus.publish_event(
                            event_type="node.disconnected",
                            task_id="",
                            target_node=node.node_id,
                            state="offline",
                            payload={"reason": "Heartbeat probe failed"},
                        )
            time.sleep(10.0)

    # --------------------------------------------------------------------------
    # Task Submission & Execution Lifecycle
    # --------------------------------------------------------------------------
    def dispatch_task(
        self,
        capability: str,
        action: str,
        parameters: Dict[str, Any],
        target_node: Optional[str] = None,
        timeout_seconds: int = 20,
    ) -> Dict[str, Any]:
        """Executes full task lifecycle: route -> dispatch -> receive -> verify."""
        task_id = f"task-{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"
        request_id = str(uuid.uuid4())
        issued_at = time.time()

        # Step 1: TASK CREATED
        self.event_bus.publish_event(
            event_type="task.created",
            task_id=task_id,
            target_node=target_node or "auto",
            state=TaskState.CREATED.value,
            payload={"capability": capability, "action": action, "parameters": parameters},
        )

        # Step 2: TARGET ROUTING & RESOLUTION
        assigned_node, route_err = self._resolve_target_node(target_node, capability)
        if not assigned_node:
            err_msg = f"ROUTING_FAILED: {route_err}"
            self.event_bus.publish_event(
                event_type="task.failed",
                task_id=task_id,
                target_node=target_node or "none",
                state=TaskState.FAILED.value,
                payload={"error": err_msg},
            )
            return {
                "task_id": task_id,
                "status": "failed",
                "state": TaskState.FAILED.value,
                "error": err_msg,
                "receipt": None,
                "verification": None,
            }

        # Step 3: TASK ASSIGNED
        self.event_bus.publish_event(
            event_type="task.assigned",
            task_id=task_id,
            target_node=assigned_node.node_id,
            state=TaskState.ASSIGNED.value,
            payload={"node_name": assigned_node.name, "transport_url": assigned_node.transport_url},
        )

        task_req = TaskRequest(
            task_id=task_id,
            request_id=request_id,
            issued_by="aiva-orchestrator",
            target_node=assigned_node.node_id,
            capability=capability,
            action=action,
            parameters=parameters,
            timeout_seconds=timeout_seconds,
            issued_at=issued_at,
        )

        # Step 4: DISPATCH TO NODE AGENT
        self.event_bus.publish_event(
            event_type="task.dispatched",
            task_id=task_id,
            target_node=assigned_node.node_id,
            state=TaskState.DISPATCHED.value,
            payload={"request_id": request_id, "timeout": timeout_seconds},
        )

        receipt, dispatch_err = self._send_task_to_node(assigned_node, task_req)
        if not receipt:
            err_msg = f"NODE_DISPATCH_FAILED: {dispatch_err}"
            self.event_bus.publish_event(
                event_type="task.failed",
                task_id=task_id,
                target_node=assigned_node.node_id,
                state=TaskState.FAILED.value,
                payload={"error": err_msg},
            )
            return {
                "task_id": task_id,
                "status": "failed",
                "state": TaskState.FAILED.value,
                "error": err_msg,
                "receipt": None,
                "verification": None,
            }

        # Step 5: RECEIPT RECEIVED
        event_type = "task.completed" if receipt.status == "completed" else "task.failed"
        self.event_bus.publish_event(
            event_type=event_type,
            task_id=task_id,
            target_node=assigned_node.node_id,
            state=TaskState.COMPLETED.value if receipt.status == "completed" else TaskState.FAILED.value,
            payload={"receipt": receipt.to_dict()},
        )

        if receipt.status != "completed":
            return {
                "task_id": task_id,
                "status": "failed",
                "state": TaskState.FAILED.value,
                "error": receipt.error or "Execution reported failure",
                "receipt": receipt.to_dict(),
                "verification": None,
            }

        # Step 6: INDEPENDENT VERIFICATION
        self.event_bus.publish_event(
            event_type="task.verifying",
            task_id=task_id,
            target_node=assigned_node.node_id,
            state=TaskState.VERIFYING.value,
            payload={"verifying_action": action},
        )

        verdict = self.verifier.verify_task_execution(
            task=task_req,
            receipt=receipt,
            node_transport_url=assigned_node.transport_url,
            node_identity=assigned_node,
        )

        # Step 7: VERIFICATION VERDICT
        final_state = TaskState.VERIFIED.value if verdict.verified else TaskState.VERIFICATION_FAILED.value
        self.event_bus.publish_event(
            event_type="task.verified" if verdict.verified else "task.failed",
            task_id=task_id,
            target_node=assigned_node.node_id,
            state=final_state,
            payload={"verdict": verdict.to_dict()},
        )

        return {
            "task_id": task_id,
            "status": "completed" if verdict.verified else "verification_failed",
            "state": final_state,
            "error": None if verdict.verified else f"Verification failed: {', '.join(verdict.checks_failed)}",
            "receipt": receipt.to_dict(),
            "verification": verdict.to_dict(),
        }

    def _resolve_target_node(
        self, target_spec: Optional[str], capability: str
    ) -> Tuple[Optional[NodeIdentity], Optional[str]]:
        """Resolves target node using explicit request or capability-aware routing."""
        # 1. Explicit target specified
        if target_spec and target_spec.lower() not in ("auto", "", "none"):
            node = self.registry.find_node(target_spec)
            if not node:
                return None, f"Explicit target node '{target_spec}' is not registered."
            if node.status != "online":
                return None, f"Explicit target node '{target_spec}' is currently OFFLINE."
            if capability not in node.capabilities:
                return None, f"Node '{target_spec}' does not support capability '{capability}'."
            return node, None

        # 2. Automatic capability-based routing
        online_nodes = [
            n for n in self.registry.list_nodes()
            if n.status == "online" and capability in n.capabilities
        ]
        if not online_nodes:
            return None, f"No online nodes available supporting capability '{capability}'."

        # Choose node with lowest workload
        online_nodes.sort(key=lambda n: n.current_workload)
        return online_nodes[0], None

    def poll_outbound_task(self, node_id: str) -> Optional[TaskRequest]:
        """Dequeues the next pending task for an outbound polling node."""
        with self._queue_lock:
            queue = self._outbound_task_queues.get(node_id, [])
            if queue:
                return queue.pop(0)
            return None

    def record_node_receipt(self, receipt: ExecutionReceipt) -> bool:
        """Records an asynchronous execution receipt returned by an outbound node."""
        with self._queue_lock:
            event = self._pending_receipt_events.get(receipt.task_id)
            if not event:
                logger.warning(f"Rejected receipt for unknown or already completed task [{receipt.task_id}]")
                return False

            if receipt.task_id in self._completed_receipts:
                logger.warning(f"Rejected duplicate receipt for task [{receipt.task_id}]")
                return False

            pending_task = self._pending_tasks.get(receipt.task_id)
            if pending_task and pending_task.target_node and pending_task.target_node.lower() not in ("auto", "none", ""):
                if receipt.node_id != pending_task.target_node:
                    logger.warning(
                        f"Rejected receipt from node [{receipt.node_id}] "
                        f"mismatched with assigned node [{pending_task.target_node}]"
                    )
                    return False

            self._completed_receipts[receipt.task_id] = receipt
            event.set()
            return True

    def _send_task_to_node(
        self, node: NodeIdentity, task: TaskRequest
    ) -> Tuple[Optional[ExecutionReceipt], Optional[str]]:
        """Sends authenticated task to node agent (via HTTP or outbound queue)."""
        # Handle outbound-only nodes (Android)
        if (node.transport_url and node.transport_url.startswith("outbound://")) or node.platform == "android":
            event = threading.Event()
            with self._queue_lock:
                if node.node_id not in self._outbound_task_queues:
                    self._outbound_task_queues[node.node_id] = []
                self._outbound_task_queues[node.node_id].append(task)
                self._pending_receipt_events[task.task_id] = event
                self._pending_tasks[task.task_id] = task

            # Acknowledge event
            self.event_bus.publish_event(
                event_type="node.acknowledged",
                task_id=task.task_id,
                target_node=node.node_id,
                state=TaskState.ACKNOWLEDGED.value,
                payload={"mode": "outbound_queued"},
            )

            # Wait for outbound node to poll, execute, and return receipt
            signaled = event.wait(timeout=task.timeout_seconds)
            with self._queue_lock:
                self._pending_receipt_events.pop(task.task_id, None)
                self._pending_tasks.pop(task.task_id, None)
                receipt = self._completed_receipts.pop(task.task_id, None)

            if signaled and receipt:
                return receipt, None
            else:
                return None, f"Outbound node {node.node_id} timed out waiting for receipt after {task.timeout_seconds}s"

        if not node.transport_url:
            return None, f"Node {node.node_id} has no valid transport URL configured."

        endpoint = f"{node.transport_url.rstrip('/')}/tasks/execute"
        payload_bytes = json.dumps(task.to_dict()).encode("utf-8")

        headers = {
            "Content-Type": "application/json",
            "X-AIVA-Node-Token": self.security.cluster_token,
            "X-AIVA-Timestamp": str(time.time()),
            "X-AIVA-Request-ID": task.request_id,
        }

        # Acknowledge event
        self.event_bus.publish_event(
            event_type="node.acknowledged",
            task_id=task.task_id,
            target_node=node.node_id,
            state=TaskState.ACKNOWLEDGED.value,
            payload={"endpoint": endpoint},
        )

        try:
            req = urllib.request.Request(endpoint, data=payload_bytes, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=task.timeout_seconds) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    return ExecutionReceipt.from_dict(data), None
                else:
                    return None, f"Node returned HTTP {resp.status}"
        except urllib.error.HTTPError as he:
            err_body = he.read().decode("utf-8", errors="ignore")
            return None, f"Node HTTP error {he.code}: {err_body}"
        except urllib.error.URLError as ue:
            return None, f"Node transport connection failed: {ue.reason}"
        except Exception as ex:
            return None, f"Dispatch exception: {ex}"
