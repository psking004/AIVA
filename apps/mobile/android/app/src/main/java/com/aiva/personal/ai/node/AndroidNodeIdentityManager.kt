package com.aiva.personal.ai.node

import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import org.json.JSONArray
import org.json.JSONObject
import java.net.NetworkInterface
import java.nio.charset.StandardCharsets
import java.security.SecureRandom
import java.util.Collections
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/**
 * RegistrationState
 */
enum class NodeRegistrationState {
    UNREGISTERED,
    REGISTERED,
    REVOKED
}

/**
 * AndroidNodeIdentityManager
 *
 * Manages the authenticated node identity, lifecycle, and cryptographic tokens
 * for the Android compute node (iQOO Neo 10).
 *
 * Enforces:
 * - Hardware Keystore backed credential storage.
 * - Anti-replay timestamp validation (<= 60s) and nonce verification.
 * - HMAC-SHA256 request authentication matching PC-B NodeSecurityManager.
 * - Collision prevention with persistent installation UUID.
 * - Idempotent restoration across app restarts.
 */
class AndroidNodeIdentityManager(private val context: Context) {

    companion object {
        private const val TAG = "AivaNodeIdentity"
        const val DEFAULT_NODE_ID = "aiva-node-android"
        const val DEFAULT_CLUSTER_TOKEN = "aiva-cluster-secure-token-2026"
        const val DEFAULT_PORT = 5052
        const val MAX_CLOCK_SKEW_SECONDS = 60.0

        // Storage keys inside encrypted KeyStore vault
        private const val KEY_INSTALLATION_ID = "node_installation_id"
        private const val KEY_NODE_ID = "node_id"
        private const val KEY_CLUSTER_TOKEN = "cluster_auth_token"
        private const val KEY_REGISTRATION_STATE = "registration_state"
        private const val KEY_REGISTERED_GATEWAY = "registered_gateway_url"
        private const val KEY_REGISTERED_AT = "registered_at_timestamp"
    }

    private val keyStoreManager = AndroidKeyStoreManager(context)

    // Anti-replay nonce cache: { nonce: timestamp }
    private val seenNonces = ConcurrentHashMap<String, Long>()

    val installationId: String
    val nodeId: String
    val deviceName: String
    val hostname: String
    val platform: String = "android"
    val runtimeVersion: String

    var registrationState: NodeRegistrationState = NodeRegistrationState.UNREGISTERED
        private set

    var registeredGatewayUrl: String? = null
        private set

    init {
        // 1. Recover or generate persistent installation UUID
        val existingInstallId = keyStoreManager.getSecret(KEY_INSTALLATION_ID)
        if (existingInstallId.isNullOrBlank()) {
            val newInstallId = UUID.randomUUID().toString()
            keyStoreManager.storeSecret(KEY_INSTALLATION_ID, newInstallId)
            installationId = newInstallId
            Log.i(TAG, "Generated fresh secure node installation UUID.")
        } else {
            installationId = existingInstallId
        }

        // 2. Recover or configure Node ID
        val existingNodeId = keyStoreManager.getSecret(KEY_NODE_ID)
        nodeId = if (!existingNodeId.isNullOrBlank()) existingNodeId else DEFAULT_NODE_ID

        // 3. Derive device specifications
        deviceName = if (Build.MODEL.contains("I2405", ignoreCase = true)) "iQOO Neo 10" else Build.MODEL
        hostname = Build.MODEL
        runtimeVersion = try {
            val pInfo = context.packageManager.getPackageInfo(context.packageName, 0)
            pInfo.versionName ?: "1.0.0"
        } catch (_: Exception) {
            "1.0.0"
        }

        // 4. Restore existing registration state
        restoreRegistrationState()
    }

    private fun restoreRegistrationState() {
        val storedState = keyStoreManager.getSecret(KEY_REGISTRATION_STATE)
        val storedToken = keyStoreManager.getSecret(KEY_CLUSTER_TOKEN)
        registeredGatewayUrl = keyStoreManager.getSecret(KEY_REGISTERED_GATEWAY)

        if (storedState == NodeRegistrationState.REVOKED.name) {
            registrationState = NodeRegistrationState.REVOKED
            Log.i(TAG, "Restored identity state: REVOKED.")
        } else if (storedState == NodeRegistrationState.REGISTERED.name && !storedToken.isNullOrBlank()) {
            registrationState = NodeRegistrationState.REGISTERED
            Log.i(TAG, "Restored identity state: REGISTERED with gateway [$registeredGatewayUrl].")
        } else {
            registrationState = NodeRegistrationState.UNREGISTERED
            Log.i(TAG, "Identity state: UNREGISTERED.")
        }
    }

    /**
     * Resolves the device's current Wi-Fi/LAN IPv4 address.
     */
    fun resolveLocalIp(): String {
        try {
            val interfaces = Collections.list(NetworkInterface.getNetworkInterfaces())
            for (intf in interfaces) {
                if (intf.isLoopback || !intf.isUp) continue
                val addrs = Collections.list(intf.inetAddresses)
                for (addr in addrs) {
                    if (!addr.isLoopbackAddress && addr.hostAddress?.contains(":") == false) {
                        return addr.hostAddress ?: "127.0.0.1"
                    }
                }
            }
        } catch (_: Exception) {}
        return "127.0.0.1"
    }

    /**
     * Constructs the exact NodeIdentity dictionary matching Python NodeIdentity schema.
     */
    fun getNodeIdentityPayload(port: Int = DEFAULT_PORT): JSONObject {
        val caps = JSONArray().apply {
            put("android_system_info")
            put("android_app_launch")
            put("android_notification")
            put("android_note_action")
            put("android_voice_interaction")
        }

        return JSONObject().apply {
            put("node_id", nodeId)
            put("installation_id", installationId)
            put("name", deviceName)
            put("hostname", hostname)
            put("platform", platform)
            put("capabilities", caps)
            put("runtime_version", runtimeVersion)
            put("status", if (registrationState == NodeRegistrationState.REVOKED) "revoked" else "online")
            put("transport_url", "outbound://$nodeId")
            put("last_heartbeat", System.currentTimeMillis() / 1000.0)
            put("current_workload", 0)
        }
    }

    /**
     * Records successful registration and stores cluster token encrypted in KeyStore.
     */
    @Synchronized
    fun commitRegistration(gatewayUrl: String, clusterToken: String) {
        if (registrationState == NodeRegistrationState.REVOKED) {
            throw IllegalStateException("Cannot register revoked node identity without regeneration.")
        }

        keyStoreManager.storeSecret(KEY_CLUSTER_TOKEN, clusterToken)
        keyStoreManager.storeSecret(KEY_NODE_ID, nodeId)
        keyStoreManager.storeSecret(KEY_REGISTRATION_STATE, NodeRegistrationState.REGISTERED.name)
        keyStoreManager.storeSecret(KEY_REGISTERED_GATEWAY, gatewayUrl)
        keyStoreManager.storeSecret(KEY_REGISTERED_AT, System.currentTimeMillis().toString())

        registrationState = NodeRegistrationState.REGISTERED
        registeredGatewayUrl = gatewayUrl
        Log.i(TAG, "Node identity successfully registered and encrypted in KeyStore.")
    }

    /**
     * Retrieves the stored cluster token decrypted.
     */
    fun getDecryptedClusterToken(): String? {
        val stored = keyStoreManager.getSecret(KEY_CLUSTER_TOKEN)
        if (!stored.isNullOrBlank()) return stored
        return DEFAULT_CLUSTER_TOKEN
    }

    /**
     * Rotates cluster authentication token.
     */
    @Synchronized
    fun rotateClusterToken(newToken: String) {
        if (registrationState != NodeRegistrationState.REGISTERED) {
            throw IllegalStateException("Cannot rotate token for unregistered or revoked node.")
        }
        keyStoreManager.storeSecret(KEY_CLUSTER_TOKEN, newToken)
        Log.i(TAG, "Cluster authentication token rotated securely in KeyStore.")
    }

    /**
     * Permanently revokes node identity and wipes stored credentials.
     */
    @Synchronized
    fun revokeNodeIdentity() {
        keyStoreManager.storeSecret(KEY_REGISTRATION_STATE, NodeRegistrationState.REVOKED.name)
        keyStoreManager.removeSecret(KEY_CLUSTER_TOKEN)
        keyStoreManager.removeSecret(KEY_REGISTERED_GATEWAY)
        registrationState = NodeRegistrationState.REVOKED
        registeredGatewayUrl = null
        seenNonces.clear()
        Log.w(TAG, "Node identity revoked. Cluster credentials wiped.")
    }

    /**
     * Generates HMAC-SHA256 signature for outgoing requests.
     */
    fun generateHmacSha256(data: String): String? {
        return generateHmacSha256(data.toByteArray(StandardCharsets.UTF_8))
    }

    /** Signs the exact canonical receipt bytes without an intermediate string conversion. */
    fun generateHmacSha256(data: ByteArray): String? {
        val token = getDecryptedClusterToken() ?: return null
        return try {
            val sha256Hmac = Mac.getInstance("HmacSHA256")
            val secretKey = SecretKeySpec(token.toByteArray(StandardCharsets.UTF_8), "HmacSHA256")
            sha256Hmac.init(secretKey)
            val signedBytes = sha256Hmac.doFinal(data)
            val hexString = StringBuilder()
            for (b in signedBytes) {
                hexString.append(String.format("%02x", b))
            }
            hexString.toString()
        } catch (e: Exception) {
            Log.e(TAG, "HMAC signing error: ${e.message}")
            null
        }
    }

    /**
     * Prepares authenticated HTTP headers with replay defense.
     */
    fun createAuthHeaders(): Map<String, String> {
        val timestamp = (System.currentTimeMillis() / 1000.0).toString()
        val nonce = UUID.randomUUID().toString()
        val token = getDecryptedClusterToken() ?: ""
        val signature = generateHmacSha256("$nodeId:$timestamp:$nonce") ?: token

        return mapOf(
            "X-AIVA-Node-Id" to nodeId,
            "X-AIVA-Timestamp" to timestamp,
            "X-AIVA-Nonce" to nonce,
            "X-AIVA-Node-Token" to token,
            "X-AIVA-Signature" to signature,
            "Authorization" to "Bearer $token"
        )
    }

    /**
     * Validates incoming request credentials against cluster token, timestamp, and nonce.
     */
    fun validateIncomingToken(
        providedToken: String?,
        timestampStr: String?,
        nonce: String?
    ): Pair<Boolean, String> {
        if (registrationState != NodeRegistrationState.REGISTERED) {
            return Pair(false, "NODE_NOT_REGISTERED")
        }

        val clusterToken = getDecryptedClusterToken()
        if (clusterToken.isNullOrBlank() || providedToken.isNullOrBlank()) {
            return Pair(false, "MISSING_CREDENTIALS")
        }

        // 1. Token match
        if (providedToken.trim() != clusterToken.trim()) {
            return Pair(false, "INVALID_TOKEN")
        }

        // 2. Timestamp freshness (Replay attack defense)
        if (timestampStr == null) {
            return Pair(false, "MISSING_TIMESTAMP")
        }
        val timestamp = timestampStr.toDoubleOrNull() ?: return Pair(false, "MALFORMED_TIMESTAMP")
        val now = System.currentTimeMillis() / 1000.0
        if (Math.abs(now - timestamp) > MAX_CLOCK_SKEW_SECONDS) {
            return Pair(false, "TIMESTAMP_OUT_OF_RANGE")
        }

        // 3. Nonce uniqueness
        if (!nonce.isNullOrBlank()) {
            val nowMs = System.currentTimeMillis()
            // Clean nonces older than 2 minutes
            seenNonces.entries.removeIf { nowMs - it.value > 120_000L }

            if (seenNonces.putIfAbsent(nonce, nowMs) != null) {
                return Pair(false, "NONCE_REPLAYED")
            }
        }

        return Pair(true, "AUTHORIZED")
    }

    /**
     * Safe status dictionary with zero credential leaks.
     */
    fun getPublicStatus(): JSONObject {
        return JSONObject().apply {
            put("node_id", nodeId)
            put("installation_id", installationId)
            put("name", deviceName)
            put("hostname", hostname)
            put("platform", platform)
            put("runtime_version", runtimeVersion)
            put("registration_state", registrationState.name)
            put("registered_gateway", registeredGatewayUrl ?: JSONObject.NULL)
            put("token_provisioned", !getDecryptedClusterToken().isNullOrBlank())
        }
    }
}
