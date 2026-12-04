"""Canonical Android task receipt signing shared with the Kotlin implementation.

Wire format AIVA-ANDROID-RECEIPT-V1 is UTF-8. It contains a fixed ordered set
of newline-terminated fields; variable text and the canonical JSON payload are
URL-safe Base64 without padding. The key is the registered cluster token encoded
as UTF-8. See docs/visual/aiva_recovery_08_3/android_receipt_signing.md.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import time
from decimal import Decimal
from typing import Any, Mapping


FORMAT_HEADER = "AIVA-ANDROID-RECEIPT-V1\n"
RECEIPT_MAX_AGE_MS = 60_000
RECEIPT_MAX_FUTURE_SKEW_MS = 60_000


def _canonical_number(value: int | float | Decimal) -> str:
    if isinstance(value, bool):
        raise TypeError("boolean is not a JSON number here")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("non-finite JSON numbers are not supported")
    number = Decimal(str(value))
    if not number.is_finite():
        raise ValueError("non-finite JSON numbers are not supported")
    if number == 0:
        return "0"
    rendered = format(number, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered


def canonical_json(value: Any) -> str:
    """Serialize JSON with sorted object keys and normalized finite numbers."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, (int, float, Decimal)):
        return _canonical_number(value)
    if isinstance(value, str):
        # ensure_ascii=False preserves UTF-8 text; compact separators are fixed.
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if isinstance(value, (list, tuple)):
        return "[" + ",".join(canonical_json(item) for item in value) + "]"
    if isinstance(value, Mapping):
        if any(not isinstance(key, str) for key in value):
            raise TypeError("canonical JSON object keys must be strings")
        return "{" + ",".join(
            json.dumps(key, ensure_ascii=False) + ":" + canonical_json(value[key])
            for key in sorted(value)
        ) + "}"
    raise TypeError(f"unsupported canonical JSON value: {type(value).__name__}")


def _b64url(value: str | bytes) -> str:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def canonical_receipt_bytes(receipt: Mapping[str, Any]) -> bytes:
    """Build the exact bytes authenticated by an Android receipt HMAC."""
    required = (
        "task_id", "request_id", "node_id", "action", "status",
        "started_at_ms", "completed_at_ms", "nonce",
    )
    missing = [field for field in required if field not in receipt]
    if missing:
        raise ValueError("missing canonical receipt field(s): " + ", ".join(missing))
    for field in ("task_id", "request_id", "node_id", "action", "status", "nonce"):
        if not isinstance(receipt[field], str) or not receipt[field]:
            raise ValueError(f"{field} must be a non-empty string")
    for field in ("started_at_ms", "completed_at_ms"):
        if isinstance(receipt[field], bool) or not isinstance(receipt[field], int):
            raise ValueError(f"{field} must be an integer Unix-millisecond timestamp")
        if receipt[field] < 0:
            raise ValueError(f"{field} must be non-negative")

    # Missing result/evidence are defined as empty objects. Missing or null error
    # is defined as JSON null. Those choices are explicit and deterministic.
    error = receipt.get("error")
    if error is not None and not isinstance(error, str):
        raise ValueError("error must be a string or null")
    evidence = receipt.get("evidence", {})
    result = receipt.get("result", {})
    evidence = {} if evidence is None else evidence
    result = {} if result is None else result
    if not isinstance(evidence, Mapping) or not isinstance(result, Mapping):
        raise ValueError("result and evidence must be JSON objects or null")
    payload = {"error": error, "evidence": evidence, "result": result}
    payload_bytes = canonical_json(payload).encode("utf-8")
    lines = [
        FORMAT_HEADER,
        f"task_id:{_b64url(receipt['task_id'])}\n",
        f"request_id:{_b64url(receipt['request_id'])}\n",
        f"node_id:{_b64url(receipt['node_id'])}\n",
        f"action:{_b64url(receipt['action'])}\n",
        f"status:{_b64url(receipt['status'])}\n",
        f"started_at_ms:{receipt['started_at_ms']}\n",
        f"completed_at_ms:{receipt['completed_at_ms']}\n",
        f"nonce:{_b64url(receipt['nonce'])}\n",
        f"payload:{_b64url(payload_bytes)}\n",
    ]
    return "".join(lines).encode("utf-8")


def sign_receipt(receipt: Mapping[str, Any], cluster_token: str) -> str:
    return hmac.new(
        cluster_token.encode("utf-8"), canonical_receipt_bytes(receipt), hashlib.sha256
    ).hexdigest()


def verify_receipt_signature(receipt: Mapping[str, Any], cluster_token: str) -> bool:
    signature = receipt.get("signature")
    if not isinstance(signature, str) or not signature:
        return False
    expected = sign_receipt(receipt, cluster_token)
    return hmac.compare_digest(signature, expected)


def validate_android_receipt(
    receipt: Mapping[str, Any], cluster_token: str, now_ms: int | None = None
) -> tuple[bool, str]:
    """Validate signature and signed millisecond/compatibility timestamps."""
    if not receipt.get("signature"):
        return False, "ANDROID_RECEIPT_SIGNATURE_REQUIRED"
    if not receipt.get("nonce"):
        return False, "ANDROID_RECEIPT_NONCE_REQUIRED"
    try:
        if not verify_receipt_signature(receipt, cluster_token):
            return False, "CRYPTOGRAPHIC_SIGNATURE_FORGERY_DETECTED"
    except (TypeError, ValueError, OverflowError):
        return False, "ANDROID_RECEIPT_CANONICALIZATION_FAILED"
    started_ms = receipt.get("started_at_ms")
    completed_ms = receipt.get("completed_at_ms")
    if isinstance(started_ms, bool) or not isinstance(started_ms, int):
        return False, "ANDROID_RECEIPT_MILLISECOND_TIMESTAMP_MISSING"
    if isinstance(completed_ms, bool) or not isinstance(completed_ms, int):
        return False, "ANDROID_RECEIPT_MILLISECOND_TIMESTAMP_MISSING"
    try:
        if round(float(receipt["started_at"]) * 1000) != started_ms:
            return False, "ANDROID_RECEIPT_TIMESTAMP_MISMATCH"
        if round(float(receipt["completed_at"]) * 1000) != completed_ms:
            return False, "ANDROID_RECEIPT_TIMESTAMP_MISMATCH"
    except (KeyError, TypeError, ValueError, OverflowError):
        return False, "ANDROID_RECEIPT_TIMESTAMP_MISMATCH"
    if started_ms > completed_ms:
        return False, "ANDROID_RECEIPT_TIMESTAMP_ORDER_INVALID"
    now = int(time.time() * 1000) if now_ms is None else now_ms
    if now - completed_ms > RECEIPT_MAX_AGE_MS:
        return False, "ANDROID_RECEIPT_EXPIRED"
    if completed_ms - now > RECEIPT_MAX_FUTURE_SKEW_MS:
        return False, "ANDROID_RECEIPT_TIMESTAMP_IN_FUTURE"
    return True, "OK"

