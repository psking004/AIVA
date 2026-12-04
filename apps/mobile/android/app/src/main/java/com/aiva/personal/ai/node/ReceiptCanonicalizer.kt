package com.aiva.personal.ai.node

import org.json.JSONArray
import org.json.JSONObject
import java.math.BigDecimal
import java.nio.charset.StandardCharsets
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.util.Base64

/** AIVA-ANDROID-RECEIPT-V1 canonical UTF-8 signing format. */
object ReceiptCanonicalizer {
    private val utf8 = StandardCharsets.UTF_8

    fun canonicalBytes(receipt: Map<String, Any?>): ByteArray {
        val required = listOf(
            "task_id", "request_id", "node_id", "action", "status",
            "started_at_ms", "completed_at_ms", "nonce"
        )
        required.forEach { key -> require(receipt.containsKey(key)) { "Missing canonical receipt field: $key" } }
        val textKeys = listOf("task_id", "request_id", "node_id", "action", "status", "nonce")
        textKeys.forEach { key ->
            require(receipt[key] is String && (receipt[key] as String).isNotEmpty()) {
                "$key must be a non-empty string"
            }
        }
        fun timestamp(key: String): Long {
            val value = receipt[key]
            require(value is Number && value !is Float && value !is Double) {
                "$key must be an integer Unix-millisecond timestamp"
            }
            return (value as Number).toLong().also { require(it >= 0) { "$key must be non-negative" } }
        }

        val error = receipt["error"]
        require(error == null || error is String) { "error must be a string or null" }
        fun jsonObject(key: String): Any? {
            val value = receipt[key] ?: emptyMap<String, Any?>()
            require(value is Map<*, *>) { "$key must be a JSON object or null" }
            return value
        }
        val payload = mapOf("error" to error, "evidence" to jsonObject("evidence"), "result" to jsonObject("result"))
        val payloadBytes = canonicalJson(payload).toByteArray(utf8)
        val payloadEncoded = Base64.getUrlEncoder().withoutPadding().encodeToString(payloadBytes)
        val lines = listOf(
            "AIVA-ANDROID-RECEIPT-V1\n",
            "task_id:${b64(receipt["task_id"] as String)}\n",
            "request_id:${b64(receipt["request_id"] as String)}\n",
            "node_id:${b64(receipt["node_id"] as String)}\n",
            "action:${b64(receipt["action"] as String)}\n",
            "status:${b64(receipt["status"] as String)}\n",
            "started_at_ms:${timestamp("started_at_ms")}\n",
            "completed_at_ms:${timestamp("completed_at_ms")}\n",
            "nonce:${b64(receipt["nonce"] as String)}\n",
            "payload:$payloadEncoded\n"
        )
        return lines.joinToString("").toByteArray(utf8)
    }

    fun fromJsonObject(receipt: JSONObject): Map<String, Any?> {
        val map = linkedMapOf<String, Any?>()
        val keys = receipt.keys()
        while (keys.hasNext()) {
            val key = keys.next()
            map[key] = jsonValue(receipt.opt(key))
        }
        return map
    }

    private fun jsonValue(value: Any?): Any? = when (value) {
        null, JSONObject.NULL -> null
        is JSONObject -> fromJsonObject(value)
        is JSONArray -> (0 until value.length()).map { jsonValue(value.opt(it)) }
        else -> value
    }

    private fun strictUtf8(value: String): ByteArray {
        val buffer: ByteBuffer = utf8.newEncoder()
            .onMalformedInput(CodingErrorAction.REPORT)
            .onUnmappableCharacter(CodingErrorAction.REPORT)
            .encode(java.nio.CharBuffer.wrap(value))
        return ByteArray(buffer.remaining()).also { buffer.get(it) }
    }

    private fun b64(value: String): String =
        Base64.getUrlEncoder().withoutPadding().encodeToString(strictUtf8(value))

    private fun canonicalJson(value: Any?): String = when (value) {
        null, JSONObject.NULL -> "null"
        is Boolean -> if (value) "true" else "false"
        is String -> quote(value)
        is Byte, is Short, is Int, is Long -> (value as Number).toLong().toString()
        is Number -> canonicalNumber(value)
        is Map<*, *> -> {
            require(value.keys.all { it is String }) { "Canonical JSON keys must be strings" }
            val keys = value.keys.filterIsInstance<String>().sortedWith { a, b -> compareUtf8(a, b) }
            keys.joinToString(prefix = "{", postfix = "}", separator = ",") { key ->
                "${quote(key)}:${canonicalJson(value[key])}"
            }
        }
        is Iterable<*> -> value.joinToString(prefix = "[", postfix = "]", separator = ",") { canonicalJson(it) }
        is Array<*> -> value.joinToString(prefix = "[", postfix = "]", separator = ",") { canonicalJson(it) }
        else -> throw IllegalArgumentException("Unsupported canonical JSON value: ${value.javaClass.name}")
    }

    private fun canonicalNumber(value: Number): String {
        val number = BigDecimal(value.toString())
        if (number.compareTo(BigDecimal.ZERO) == 0) return "0"
        return number.stripTrailingZeros().toPlainString()
    }

    private fun quote(value: String): String {
        strictUtf8(value)
        val out = StringBuilder(value.length + 2).append('"')
        value.forEach { ch ->
            when (ch) {
                '"' -> out.append("\\\"")
                '\\' -> out.append("\\\\")
                '\b' -> out.append("\\b")
                '\u000C' -> out.append("\\f")
                '\n' -> out.append("\\n")
                '\r' -> out.append("\\r")
                '\t' -> out.append("\\t")
                in '\u0000'..'\u001F' -> out.append("\\u%04x".format(ch.code))
                else -> out.append(ch)
            }
        }
        return out.append('"').toString()
    }

    private fun compareUtf8(left: String, right: String): Int {
        val a = strictUtf8(left)
        val b = strictUtf8(right)
        for (i in 0 until minOf(a.size, b.size)) {
            val diff = (a[i].toInt() and 0xff) - (b[i].toInt() and 0xff)
            if (diff != 0) return diff
        }
        return a.size - b.size
    }
}
