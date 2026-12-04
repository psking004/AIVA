"""AIVA Distributed Task Event Stream & SSE Bus.

Broadcaster for real-time lifecycle events (task.created, task.dispatched, task.verified, etc.)
delivering Server-Sent Events (text/event-stream) to connected clients.
"""

from __future__ import annotations

import json
import logging
import os
import queue
import threading
import time
import uuid
from collections import deque
from typing import Any, Callable, Dict, Generator, List, Optional, Set

from .protocol import TaskLifecycleEvent

logger = logging.getLogger("TaskEventBus")


class TaskEventBus:
    """Thread-safe publish/subscribe event bus delivering real-time lifecycle events."""

    def __init__(self, history_limit: int = 500, log_file_path: Optional[str] = None):
        self._history_limit = history_limit
        self._event_history: deque[TaskLifecycleEvent] = deque(maxlen=history_limit)
        self._subscribers: Set[queue.Queue[TaskLifecycleEvent]] = set()
        self._lock = threading.Lock()
        self._log_file_path = log_file_path

    def publish_event(
        self,
        event_type: str,
        task_id: str,
        target_node: str,
        state: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> TaskLifecycleEvent:
        """Publishes a new task lifecycle event to all active subscribers and history."""
        event_id = f"ev-{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}"
        event = TaskLifecycleEvent(
            event_id=event_id,
            event_type=event_type,
            task_id=task_id,
            timestamp=time.time(),
            target_node=target_node,
            state=state,
            payload=payload or {},
        )

        with self._lock:
            self._event_history.append(event)
            dead_queues = []
            for q in self._subscribers:
                try:
                    q.put_nowait(event)
                except queue.Full:
                    dead_queues.append(q)
            for dead in dead_queues:
                self._subscribers.discard(dead)

        # Optional persistence
        if self._log_file_path:
            self._persist_event(event)

        logger.debug(f"Event published: [{event_type}] task={task_id} node={target_node} state={state}")
        return event

    def subscribe(self) -> queue.Queue[TaskLifecycleEvent]:
        """Creates a new subscriber queue."""
        q: queue.Queue[TaskLifecycleEvent] = queue.Queue(maxsize=200)
        with self._lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[TaskLifecycleEvent]) -> None:
        """Removes a subscriber queue."""
        with self._lock:
            self._subscribers.discard(q)

    def get_history(self, last_event_id: Optional[str] = None) -> List[TaskLifecycleEvent]:
        """Returns event history, optionally starting after last_event_id."""
        with self._lock:
            events = list(self._event_history)
        
        if not last_event_id:
            return events
        
        # Find index of last_event_id
        for i, ev in enumerate(events):
            if ev.event_id == last_event_id:
                return events[i + 1 :]
        return events

    def sse_generator(
        self,
        last_event_id: Optional[str] = None,
        heartbeat_interval: float = 15.0,
    ) -> Generator[str, None, None]:
        """Yields SSE formatted text strings for streaming responses."""
        q = self.subscribe()
        try:
            # 1. Catch up on historical events if requested
            if last_event_id:
                for past_ev in self.get_history(last_event_id):
                    yield past_ev.to_sse_format()

            # 2. Stream live events
            while True:
                try:
                    event = q.get(timeout=heartbeat_interval)
                    yield event.to_sse_format()
                except queue.Empty:
                    # Keep-alive comment
                    yield f": keepalive {time.time()}\n\n"
        finally:
            self.unsubscribe(q)

    def _persist_event(self, event: TaskLifecycleEvent) -> None:
        """Appends event JSON line to disk."""
        try:
            os.makedirs(os.path.dirname(os.path.abspath(self._log_file_path)), exist_ok=True)
            with open(self._log_file_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(event.to_dict()) + "\n")
        except Exception as e:
            logger.warning(f"Failed to persist event to {self._log_file_path}: {e}")
