"""AIVA Swarm Live SSE Event Streaming Architecture.

Implements Phase 6 specifications:
Exposes authenticated real-time Server-Sent Events (SSE) across the 13 swarm lifecycle stages:
1. objective.received
2. planning.started
3. plan.generated
4. approval.requested
5. agent.assigned
6. agent.started
7. agent.progress
8. agent.completed
9. agent.failed
10. consensus.started
11. consensus.completed
12. verification.completed
13. objective.completed

Enforces correlation IDs, timestamps, secret masking, subscriber queuing, and history replays.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import secrets
import threading
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, Generator, List, Optional, Set

from packages.agent.security import CredentialMasker

logger = logging.getLogger("SwarmEventStream")


class SwarmEventType(str, Enum):
    OBJECTIVE_RECEIVED = "objective.received"
    PLANNING_STARTED = "planning.started"
    PLAN_GENERATED = "plan.generated"
    APPROVAL_REQUESTED = "approval.requested"
    AGENT_ASSIGNED = "agent.assigned"
    AGENT_STARTED = "agent.started"
    AGENT_PROGRESS = "agent.progress"
    AGENT_COMPLETED = "agent.completed"
    AGENT_FAILED = "agent.failed"
    CONSENSUS_STARTED = "consensus.started"
    CONSENSUS_COMPLETED = "consensus.completed"
    VERIFICATION_COMPLETED = "verification.completed"
    OBJECTIVE_COMPLETED = "objective.completed"


@dataclass
class SwarmLifecycleEvent:
    """Standardized event packet formatted for Server-Sent Events (SSE)."""
    event_id: str
    event_type: str
    timestamp: float
    correlation_id: str  # plan_id
    task_id: str         # parent task or subtask
    agent_id: Optional[str] = None
    payload: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "timestamp": self.timestamp,
            "correlation_id": self.correlation_id,
            "task_id": self.task_id,
            "agent_id": self.agent_id,
            "payload": self.payload,
        }

    def to_sse_packet(self) -> str:
        """Formats the event as an RFC-compliant text/event-stream message."""
        payload_str = json.dumps(self.to_dict())
        return f"id: {self.event_id}\nevent: {self.event_type}\ndata: {payload_str}\n\n"


class SwarmEventStream:
    """Thread-safe SSE broadcaster and event history manager for swarm workflows."""

    def __init__(self, history_limit: int = 500, cluster_auth_token: Optional[str] = None):
        self.history_limit = history_limit
        # No shared default: without a configured token, use a random per-process one (fails closed for peers).
        self.cluster_auth_token = cluster_auth_token or os.getenv("AIVA_CLUSTER_TOKEN") or secrets.token_hex(32)
        self._history: deque[SwarmLifecycleEvent] = deque(maxlen=history_limit)
        self._subscribers: Set[queue.Queue[SwarmLifecycleEvent]] = set()
        self._lock = threading.Lock()

    def _sanitize_payload(self, data: Any) -> Any:
        """Strips credentials and confidential parameters using CredentialMasker."""
        if isinstance(data, str):
            return CredentialMasker.sanitize(data)
        elif isinstance(data, dict):
            clean = {}
            for k, v in data.items():
                if any(sec in k.lower() for sec in ("token", "secret", "password", "key", "auth", "credential")):
                    clean[k] = "[MASKED_SECRET]"
                else:
                    clean[k] = self._sanitize_payload(v)
            return clean
        elif isinstance(data, list):
            return [self._sanitize_payload(item) for item in data]
        return data

    def publish_event(
        self,
        event_type: SwarmEventType | str,
        correlation_id: str,
        task_id: str,
        agent_id: Optional[str] = None,
        payload: Optional[Dict[str, Any]] = None,
    ) -> SwarmLifecycleEvent:
        """Emits a new typed lifecycle event and notifies all active SSE listeners."""
        type_str = event_type.value if hasattr(event_type, "value") else str(event_type)
        ev_id = f"sev-{int(time.time()*1000)}-{secrets.token_hex(4)}"
        clean_payload = self._sanitize_payload(payload or {})

        event = SwarmLifecycleEvent(
            event_id=ev_id,
            event_type=type_str,
            timestamp=time.time(),
            correlation_id=correlation_id,
            task_id=task_id,
            agent_id=agent_id,
            payload=clean_payload,
        )

        with self._lock:
            self._history.append(event)
            dead_subs = set()
            for sub in self._subscribers:
                try:
                    sub.put_nowait(event)
                except queue.Full:
                    dead_subs.add(sub)
            self._subscribers.difference_update(dead_subs)

        logger.debug(f"Broadcasted swarm SSE event [{type_str}] for correlation_id '{correlation_id}'")
        return event

    def subscribe(self, filter_correlation_id: Optional[str] = None) -> queue.Queue[SwarmLifecycleEvent]:
        """Registers a new listener queue for real-time events."""
        sub_queue: queue.Queue[SwarmLifecycleEvent] = queue.Queue(maxsize=100)
        with self._lock:
            self._subscribers.add(sub_queue)
        return sub_queue

    def unsubscribe(self, sub_queue: queue.Queue[SwarmLifecycleEvent]) -> None:
        with self._lock:
            self._subscribers.discard(sub_queue)

    def stream_sse_generator(
        self,
        client_auth_token: Optional[str] = None,
        filter_correlation_id: Optional[str] = None,
        replay_history: bool = True,
    ) -> Generator[str, None, None]:
        """Authenticated Generator yielding raw SSE packet lines for an HTTP text/event-stream client."""
        # Authenticate subscriber
        if self.cluster_auth_token and client_auth_token != self.cluster_auth_token:
            err_packet = f"event: error\ndata: {json.dumps({'error': 'UNAUTHORIZED_SSE_SUBSCRIPTION'})}\n\n"
            yield err_packet
            return

        sub_queue = self.subscribe(filter_correlation_id=filter_correlation_id)

        try:
            # 1. Replay recent history if requested
            if replay_history:
                with self._lock:
                    history_copy = list(self._history)
                for h_ev in history_copy:
                    if not filter_correlation_id or h_ev.correlation_id == filter_correlation_id:
                        yield h_ev.to_sse_packet()

            # 2. Live streaming loop
            while True:
                try:
                    ev = sub_queue.get(timeout=15.0)
                    if not filter_correlation_id or ev.correlation_id == filter_correlation_id:
                        yield ev.to_sse_packet()
                except queue.Empty:
                    # Keep-alive heartbeat comment
                    yield f": heartbeat {int(time.time())}\n\n"
        finally:
            self.unsubscribe(sub_queue)

    def get_recent_history(
        self,
        correlation_id: Optional[str] = None,
        event_type: Optional[str] = None,
    ) -> List[SwarmLifecycleEvent]:
        """Returns in-memory historical events matching filter criteria."""
        with self._lock:
            events = list(self._history)
        if correlation_id:
            events = [e for e in events if e.correlation_id == correlation_id]
        if event_type:
            events = [e for e in events if e.event_type == event_type]
        return events
