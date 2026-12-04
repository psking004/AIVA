"""AIVA Distributed Node Protocol & Task Contract.

Defines the typed schemas, lifecycle states, execution receipts,
and node identity models for distributed execution across PC-A, PC-B, and other nodes.
"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List, Optional


class TaskState(str, Enum):
    CREATED = "CREATED"
    QUEUED = "QUEUED"
    ASSIGNED = "ASSIGNED"
    DISPATCHED = "DISPATCHED"
    ACKNOWLEDGED = "ACKNOWLEDGED"
    EXECUTING = "EXECUTING"
    COMPLETED = "COMPLETED"
    VERIFYING = "VERIFYING"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    TIMEOUT = "TIMEOUT"
    CANCELLED = "CANCELLED"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"


class NodeCapability(str, Enum):
    APPLICATION_LAUNCH = "application_launch"
    SYSTEM_INFO = "system_info"
    FILE_OPERATIONS = "file_operations"


class TaskAction(str, Enum):
    LAUNCH_APPLICATION = "launch_application"
    GET_SYSTEM_INFO = "get_system_info"
    CREATE_FILE = "create_file"
    READ_FILE = "read_file"
    DELETE_FILE = "delete_file"


@dataclass
class NodeIdentity:
    """Stable identity for a physical or virtual compute node."""
    node_id: str
    name: str
    hostname: str
    platform: str
    capabilities: List[str]
    runtime_version: str = "1.0.0"
    status: str = "online"
    transport_url: Optional[str] = None
    last_heartbeat: float = field(default_factory=time.time)
    current_workload: int = 0
    installation_id: Optional[str] = None
    telemetry: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> NodeIdentity:
        return cls(
            node_id=data["node_id"],
            name=data.get("name", data["node_id"]),
            hostname=data.get("hostname", "unknown"),
            platform=data.get("platform", "windows"),
            capabilities=data.get("capabilities", []),
            runtime_version=data.get("runtime_version", "1.0.0"),
            status=data.get("status", "online"),
            transport_url=data.get("transport_url"),
            last_heartbeat=data.get("last_heartbeat", time.time()),
            current_workload=data.get("current_workload", 0),
            installation_id=data.get("installation_id"),
            telemetry=data.get("telemetry", {}),
        )


@dataclass
class TaskRequest:
    """Explicit task contract dispatched from orchestrator to node agent."""
    task_id: str
    request_id: str
    issued_by: str
    target_node: str
    capability: str
    action: str
    parameters: Dict[str, Any]
    timeout_seconds: int = 20
    issued_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> TaskRequest:
        return cls(
            task_id=data["task_id"],
            request_id=data["request_id"],
            issued_by=data.get("issued_by", "aiva-orchestrator"),
            target_node=data["target_node"],
            capability=data["capability"],
            action=data["action"],
            parameters=data.get("parameters", {}),
            timeout_seconds=data.get("timeout_seconds", 20),
            issued_at=data.get("issued_at", time.time()),
        )


@dataclass
class ExecutionReceipt:
    """Cryptographically trackable receipt returned upon task execution."""
    task_id: str
    request_id: str
    node_id: str
    action: str
    status: str  # "completed" or "failed" or "timeout"
    started_at: float
    completed_at: float
    result: Dict[str, Any]
    evidence: Dict[str, Any]
    error: Optional[str] = None
    signature: Optional[str] = None
    started_at_ms: Optional[int] = None
    completed_at_ms: Optional[int] = None
    nonce: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> ExecutionReceipt:
        return cls(
            task_id=data["task_id"],
            request_id=data.get("request_id", ""),
            node_id=data["node_id"],
            action=data["action"],
            status=data["status"],
            started_at=data.get("started_at", 0.0),
            completed_at=data.get("completed_at", 0.0),
            result=data.get("result", {}),
            evidence=data.get("evidence", {}),
            error=data.get("error"),
            signature=data.get("signature"),
            started_at_ms=data.get("started_at_ms"),
            completed_at_ms=data.get("completed_at_ms"),
            nonce=data.get("nonce"),
        )


@dataclass
class VerificationVerdict:
    """Verdict produced by an independent verifier distinct from the executor."""
    task_id: str
    node_id: str
    verified: bool
    status: str  # "VERIFIED" or "VERIFICATION_FAILED"
    checks_passed: List[str]
    checks_failed: List[str]
    evidence: Dict[str, Any]
    timestamp: float = field(default_factory=time.time)
    audit_notes: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RemoteVerificationQuery:
    """Query sent by orchestrator to a node agent to inspect raw OS/disk state."""
    task_id: str
    verification_type: str  # "process" or "file"
    parameters: Dict[str, Any]
    timestamp: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> RemoteVerificationQuery:
        return cls(
            task_id=data.get("task_id", ""),
            verification_type=data.get("verification_type", "process"),
            parameters=data.get("parameters", {}),
            timestamp=data.get("timestamp", time.time()),
        )


@dataclass
class NodeVerificationEvidence:
    """Raw physical system evidence returned by a node agent for independent verification."""
    node_id: str
    task_id: str
    verification_type: str
    success: bool
    evidence: Dict[str, Any]
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> NodeVerificationEvidence:
        return cls(
            node_id=data.get("node_id", ""),
            task_id=data.get("task_id", ""),
            verification_type=data.get("verification_type", "process"),
            success=data.get("success", False),
            evidence=data.get("evidence", {}),
            error=data.get("error"),
        )


@dataclass
class TaskLifecycleEvent:
    """Real-time task lifecycle event emitted onto the SSE event stream."""
    event_id: str
    event_type: str  # e.g., "task.created", "task.dispatched", "task.verified"
    task_id: str
    timestamp: float
    target_node: str
    state: str
    payload: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    def to_sse_format(self) -> str:
        """Formats the event as a standard Server-Sent Event frame."""
        import json
        data_json = json.dumps(self.to_dict())
        return f"event: {self.event_type}\nid: {self.event_id}\ndata: {data_json}\n\n"
