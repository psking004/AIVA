# Android receipt signing format

Android receipts use `AIVA-ANDROID-RECEIPT-V1`. Both clients encode the canonical message as UTF-8 and compute HMAC-SHA256 with the registered cluster token encoded as UTF-8. The lower-case hexadecimal HMAC is carried in `signature`.

The message is a fixed sequence of newline-terminated lines:

```text
AIVA-ANDROID-RECEIPT-V1
task_id:<base64url-no-padding(UTF-8 task ID)>
request_id:<base64url-no-padding(UTF-8 request ID)>
node_id:<base64url-no-padding(UTF-8 node ID)>
action:<base64url-no-padding(UTF-8 action)>
status:<base64url-no-padding(UTF-8 status)>
started_at_ms:<base-10 non-negative integer>
completed_at_ms:<base-10 non-negative integer>
nonce:<base64url-no-padding(UTF-8 UUID nonce)>
payload:<base64url-no-padding(UTF-8 canonical JSON)>
```

The payload is the object `{ "error": ..., "evidence": ..., "result": ... }`. JSON object keys sort by UTF-8 byte order; arrays retain order; strings use JSON escaping with non-ASCII characters encoded directly as UTF-8; booleans and null use lowercase JSON tokens. Integers use base 10 without leading zeroes. Finite decimal numbers use plain decimal notation with trailing fractional zeroes and a trailing decimal point removed; all representations of zero become `0`. Non-finite values and non-string object keys are rejected. Missing/null `error` maps to JSON `null`; absent or null `result`/`evidence` maps to `{}`. No other top-level signed field is optional.

`started_at_ms` and `completed_at_ms` are authoritative Unix milliseconds. The legacy `started_at` and `completed_at` seconds fields remain in the JSON receipt for older readers, but the gateway checks that rounding each to milliseconds reproduces the signed integer. Android receipt nonces are signed and separately recorded by the gateway's replay cache. Receipt timestamps older than 60 seconds or more than 60 seconds in the future are rejected.

The previous Android message was exactly `task_id:node_id:status:completed_at` as interpolated by Kotlin. For task `task-1795781362531-7e2a7b`, node `aiva-node-android`, status `completed`, and timestamp `1795781364.262`, Kotlin signed UTF-8 bytes for:

```text
task-1795781362531-7e2a7b:aiva-node-android:completed:1.795781364262E9
```

Python reconstructed:

```text
task-1795781362531-7e2a7b:aiva-node-android:completed:1795781364.262
```

Both strings are ASCII/UTF-8; they differ in the timestamp bytes (`1.795781364262E9` versus `1795781364.262`). The former signature also omitted request ID, action, receipt nonce, and result/evidence/error, so those fields were not integrity-protected.

The shared fixed vector is in `tests/test_android_receipt_signing.py` and `apps/mobile/android/app/src/test/java/com/aiva/personal/ai/node/ReceiptCanonicalizerTest.kt`. Both expect the same canonical bytes and signature:

```text
HMAC-SHA256 key: aiva-test-cluster-key-2026
signature: 37b4df18dfe8d191d95b25a8e18c8c54d1b07445a2320129c184af0fa556d76e
```
