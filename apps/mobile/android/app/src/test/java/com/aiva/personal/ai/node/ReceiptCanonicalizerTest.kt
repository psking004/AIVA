package com.aiva.personal.ai.node

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

class ReceiptCanonicalizerTest {
    private val token = "aiva-test-cluster-key-2026"
    private val expectedCanonical = """AIVA-ANDROID-RECEIPT-V1
task_id:dGFzay12ZWN0b3ItMDAx
request_id:cmVxLXZlY3Rvci0wMDE
node_id:YWl2YS1ub2RlLWFuZHJvaWQ
action:YW5kcm9pZF9zeXN0ZW1faW5mbw
status:Y29tcGxldGVk
started_at_ms:1795781364259
completed_at_ms:1795781364262
nonce:MDAwMDAwMDAtMDAwMC00MDAwLTgwMDAtMDAwMDAwMDAwMDAx
payload:eyJlcnJvciI6bnVsbCwiZXZpZGVuY2UiOnsiZGV0YWlsIjoiY2Fmw6kiLCJzYW1wbGVfcmF0aW8iOjEuMjUsInZlcmlmaWVkX21vZGVsIjoiSTI0MDUiLCJ2ZXJpZmllZF9zZGsiOjM2fSwicmVzdWx0Ijp7ImF2YWlsYWJsZV9yYW1fbWIiOjIwOTksImJhdHRlcnlfcGN0IjoxMDAsIm1vZGVsIjoiSTI0MDUiLCJvc192ZXJzaW9uIjoiMTYiLCJzZGtfbGV2ZWwiOjM2fX0
"""
    private val expectedSignature = "37b4df18dfe8d191d95b25a8e18c8c54d1b07445a2320129c184af0fa556d76e"

    private fun vector(): MutableMap<String, Any?> = mutableMapOf(
        "task_id" to "task-vector-001",
        "request_id" to "req-vector-001",
        "node_id" to "aiva-node-android",
        "action" to "android_system_info",
        "status" to "completed",
        "started_at_ms" to 1795781364259L,
        "completed_at_ms" to 1795781364262L,
        "nonce" to "00000000-0000-4000-8000-000000000001",
        "result" to mapOf("os_version" to "16", "sdk_level" to 36, "model" to "I2405", "battery_pct" to 100, "available_ram_mb" to 2099),
        "evidence" to mapOf("verified_sdk" to 36, "verified_model" to "I2405", "detail" to "café", "sample_ratio" to 1.25),
        "error" to null
    )

    private fun hmac(bytes: ByteArray): String {
        val mac = Mac.getInstance("HmacSHA256")
        mac.init(SecretKeySpec(token.toByteArray(Charsets.UTF_8), "HmacSHA256"))
        return mac.doFinal(bytes).joinToString("") { "%02x".format(it) }
    }

    @Test fun kotlinCanonicalBytesMatchPythonVector() {
        assertArrayEquals(expectedCanonical.toByteArray(Charsets.UTF_8), ReceiptCanonicalizer.canonicalBytes(vector()))
    }

    @Test fun kotlinSignatureMatchesPythonAndVerifiesPythonSignature() {
        val bytes = ReceiptCanonicalizer.canonicalBytes(vector())
        assertEquals(expectedSignature, hmac(bytes))
        assertEquals(expectedSignature, hmac(bytes)) // Python-generated fixed signature verifies with the Kotlin HMAC implementation.
    }

    @Test fun changesToSignedFieldsAndPayloadInvalidateSignature() {
        val original = vector()
        val signature = hmac(ReceiptCanonicalizer.canonicalBytes(original))
        val mutations = listOf("completed_at_ms" to 1795781364263L, "task_id" to "task-modified", "node_id" to "aiva-node-other", "action" to "android_notification")
        mutations.forEach { (key, value) ->
            val changed = original.toMutableMap().apply { put(key, value) }
            assertFalse("$key mutation must change canonical HMAC", signature == hmac(ReceiptCanonicalizer.canonicalBytes(changed)))
        }
        val changedResult = (original["result"] as Map<String, Any?>).toMutableMap().apply { put("battery_pct", 99) }
        val changed = original.toMutableMap().apply { put("result", changedResult) }
        assertFalse("payload mutation must change canonical HMAC", signature == hmac(ReceiptCanonicalizer.canonicalBytes(changed)))
        assertTrue(signature.matches(Regex("[0-9a-f]{64}")))
    }
}
