package com.aiva.personal.ai.node

import android.app.ActivityManager
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.BatteryManager
import android.os.Build
import android.os.StatFs
import android.util.Log
import com.aiva.personal.ai.wakeword.BatteryMode
import com.aiva.personal.ai.wakeword.BatteryOptimizationManager
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.util.Random
import java.util.concurrent.atomic.AtomicBoolean

/**
 * TelemetrySnapshot
 */
data class NodeTelemetry(
    val batteryPct: Int,
    val isCharging: Boolean,
    val batteryMode: String,
    val availableRamMb: Long,
    val totalRamMb: Long,
    val availableStorageMb: Long,
    val networkType: String,
    val currentWorkload: Int
) {
    fun toJsonObject(): JSONObject {
        return JSONObject().apply {
            put("battery_pct", batteryPct)
            put("is_charging", isCharging)
            put("battery_mode", batteryMode)
            put("available_ram_mb", availableRamMb)
            put("total_ram_mb", totalRamMb)
            put("available_storage_mb", availableStorageMb)
            put("network_type", networkType)
            put("current_workload", currentWorkload)
        }
    }
}

/**
 * AndroidHeartbeatManager
 *
 * Autonomous, battery-aware outbound heartbeat engine for Android (iQOO Neo 10).
 *
 * Guarantees:
 * - 100% outbound communication to Gateway (:5051); requires zero inbound ports.
 * - Battery-aware intervals (15s Performance, 30s Balanced, 60s Saver, 120s Ultra-Low).
 * - Bounded exponential backoff with jitter on network disconnection.
 * - Auto-re-registration if Gateway restarts (HTTP 404).
 * - Instant halt on revoked/invalid credentials (HTTP 401).
 * - Duplicate worker prevention via AtomicBoolean.
 * - Zero interference with voice engine, wake-word detection, or cloud AI.
 */
class AndroidHeartbeatManager(
    private val context: Context,
    private val identityManager: AndroidNodeIdentityManager
) {

    companion object {
        private const val TAG = "AivaHeartbeat"
        private const val MAX_BACKOFF_SECONDS = 120
        private val random = Random()

        @Volatile
        private var instance: AndroidHeartbeatManager? = null

        fun getInstance(context: Context, identityManager: AndroidNodeIdentityManager): AndroidHeartbeatManager {
            return instance ?: synchronized(this) {
                instance ?: AndroidHeartbeatManager(context.applicationContext, identityManager).also {
                    instance = it
                }
            }
        }
    }

    private val isRunning = AtomicBoolean(false)
    private var heartbeatThread: Thread? = null

    @Volatile
    var gatewayUrl: String? = null
        private set

    @Volatile
    var lastHeartbeatTimestamp: Double = 0.0
        private set

    @Volatile
    var consecutiveFailures: Int = 0
        private set

    @Volatile
    var lastKnownTelemetry: NodeTelemetry? = null
        private set

    private val batteryManager: BatteryOptimizationManager by lazy {
        BatteryOptimizationManager(context) { _, _ -> }
    }

    /**
     * Collects live, privacy-preserving device telemetry.
     */
    fun collectTelemetry(): NodeTelemetry {
        // 1. Battery metrics
        val batteryIntent = context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = batteryIntent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = batteryIntent?.getIntExtra(BatteryManager.EXTRA_SCALE, -1) ?: -1
        val status = batteryIntent?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
        val isCharging = status == BatteryManager.BATTERY_STATUS_CHARGING ||
                status == BatteryManager.BATTERY_STATUS_FULL
        val batteryPct = if (level != -1 && scale > 0) (level * 100) / scale else 100

        // 2. Battery mode from BatteryOptimizationManager
        val mode = batteryManager.getMode().name

        // 3. RAM metrics
        val actManager = context.getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager
        val memInfo = ActivityManager.MemoryInfo()
        actManager?.getMemoryInfo(memInfo)
        val availRamMb = memInfo.availMem / (1024 * 1024)
        val totalRamMb = memInfo.totalMem / (1024 * 1024)

        // 4. Storage metrics
        val availableStorageMb = try {
            val stat = StatFs(context.filesDir.absolutePath)
            (stat.availableBlocksLong * stat.blockSizeLong) / (1024 * 1024)
        } catch (_: Exception) {
            0L
        }

        // 5. Network connectivity
        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
        val networkType = if (cm != null) {
            try {
                val activeNet = cm.activeNetwork
                val caps = cm.getNetworkCapabilities(activeNet)
                when {
                    caps == null -> "NONE"
                    caps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "WIFI"
                    caps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "CELLULAR"
                    caps.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET) -> "ETHERNET"
                    else -> "OTHER"
                }
            } catch (e: Exception) {
                Log.w(TAG, "Network telemetry unavailable: ${e.message}")
                "UNKNOWN"
            }
        } else {
            "UNKNOWN"
        }

        val telemetry = NodeTelemetry(
            batteryPct = batteryPct,
            isCharging = isCharging,
            batteryMode = mode,
            availableRamMb = availRamMb,
            totalRamMb = totalRamMb,
            availableStorageMb = availableStorageMb,
            networkType = networkType,
            currentWorkload = 0
        )
        lastKnownTelemetry = telemetry
        return telemetry
    }

    /**
     * Resolves the target interval based on current BatteryMode.
     */
    fun resolveTargetIntervalSeconds(): Int {
        return when (batteryManager.getMode()) {
            BatteryMode.PERFORMANCE -> 15
            BatteryMode.BALANCED -> 30
            BatteryMode.BATTERY_SAVER -> 60
            BatteryMode.ULTRA_LOW_POWER -> 120
        }
    }

    /**
     * Starts the background heartbeat daemon.
     */
    @Synchronized
    fun startHeartbeat(targetGatewayUrl: String) {
        val cleanUrl = targetGatewayUrl.trim().removeSuffix("/")
        gatewayUrl = cleanUrl

        if (isRunning.get()) {
            Log.i(TAG, "Heartbeat worker already running. Updated target gateway to: $cleanUrl")
            return
        }

        if (identityManager.registrationState == NodeRegistrationState.REVOKED) {
            Log.w(TAG, "Refusing to start heartbeat for REVOKED node identity.")
            return
        }

        isRunning.set(true)
        consecutiveFailures = 0

        heartbeatThread = Thread({
            Log.i(TAG, "Android Heartbeat daemon started for gateway: $cleanUrl")
            while (isRunning.get()) {
                val baseInterval = resolveTargetIntervalSeconds()
                val success = sendHeartbeatOnce()

                val sleepSeconds = if (success) {
                    consecutiveFailures = 0
                    baseInterval
                } else {
                    consecutiveFailures++
                    // Bounded exponential backoff with jitter
                    val exponential = Math.min(
                        MAX_BACKOFF_SECONDS,
                        baseInterval * Math.pow(2.0, Math.min(consecutiveFailures.toDouble(), 4.0)).toInt()
                    )
                    val jitter = random.nextInt(6) // 0-5s jitter
                    exponential + jitter
                }

                try {
                    Thread.sleep(sleepSeconds * 1000L)
                } catch (_: InterruptedException) {
                    break
                }
            }
            Log.i(TAG, "Android Heartbeat daemon terminated.")
        }, "AIVA-Heartbeat-Worker").apply {
            isDaemon = true
            start()
        }
    }

    /**
     * Stops the background heartbeat daemon.
     */
    @Synchronized
    fun stopHeartbeat() {
        if (!isRunning.get()) return
        isRunning.set(false)
        heartbeatThread?.interrupt()
        heartbeatThread = null
        Log.i(TAG, "Android Heartbeat daemon stopped.")
    }

    fun isRunning(): Boolean = isRunning.get()

    /**
     * Executes a single authenticated heartbeat transmission.
     */
    fun sendHeartbeatOnce(): Boolean {
        val gw = gatewayUrl ?: return false
        val token = identityManager.getDecryptedClusterToken()

        if (identityManager.registrationState != NodeRegistrationState.REGISTERED || token.isNullOrBlank()) {
            if (identityManager.registrationState != NodeRegistrationState.REVOKED) {
                val registered = reRegisterWithGateway(gw)
                if (!registered) {
                    Log.w(TAG, "Cannot send heartbeat: node registration pending.")
                    return false
                }
            } else {
                Log.w(TAG, "Cannot send heartbeat: node is REVOKED.")
                return false
            }
        }

        val telemetry = collectTelemetry()
        val isDegraded = telemetry.batteryMode == BatteryMode.ULTRA_LOW_POWER.name
        val status = if (isDegraded) "degraded" else "online"

        val heartbeatPayload = JSONObject().apply {
            put("node_id", identityManager.nodeId)
            put("installation_id", identityManager.installationId)
            put("timestamp", System.currentTimeMillis() / 1000.0)
            put("status", status)
            put("runtime_version", identityManager.runtimeVersion)
            put("capabilities", identityManager.getNodeIdentityPayload().getJSONArray("capabilities"))
            put("current_workload", 0)
            put("telemetry", telemetry.toJsonObject())
        }

        return try {
            val endpoint = "$gw/nodes/heartbeat"
            val url = URL(endpoint)
            val conn = url.openConnection() as HttpURLConnection
            conn.requestMethod = "POST"
            conn.setRequestProperty("Content-Type", "application/json")
            conn.setRequestProperty("Accept", "application/json")
            conn.connectTimeout = 6000
            conn.readTimeout = 6000
            conn.doOutput = true

            // Attach anti-replay authenticated headers
            val authHeaders = identityManager.createAuthHeaders()
            for ((k, v) in authHeaders) {
                conn.setRequestProperty(k, v)
            }

            OutputStreamWriter(conn.outputStream, "UTF-8").use { writer ->
                writer.write(heartbeatPayload.toString())
                writer.flush()
            }

            val code = conn.responseCode
            if (code in 200..299) {
                lastHeartbeatTimestamp = System.currentTimeMillis() / 1000.0
                Log.d(TAG, "Heartbeat acknowledged by Gateway (status=$status, battery=${telemetry.batteryPct}%)")
                true
            } else if (code == 404) {
                // Gateway restarted and lost node entry: re-register automatically
                Log.w(TAG, "Gateway returned 404: Node not registered. Triggering re-registration...")
                reRegisterWithGateway(gw)
            } else if (code == 401) {
                // Token rejected or revoked
                Log.e(TAG, "Gateway returned 401: Heartbeat rejected. Credentials may be revoked.")
                stopHeartbeat()
                false
            } else {
                Log.w(TAG, "Gateway returned unexpected status: $code")
                false
            }
        } catch (e: Exception) {
            Log.w(TAG, "Failed to send heartbeat to $gw: ${e.message}")
            false
        }
    }

    private fun reRegisterWithGateway(gw: String): Boolean {
        return try {
            val registerEndpoint = "$gw/nodes/register"
            val identityPayload = identityManager.getNodeIdentityPayload()
            val url = URL(registerEndpoint)
            val conn = url.openConnection() as HttpURLConnection
            conn.requestMethod = "POST"
            conn.setRequestProperty("Content-Type", "application/json")
            conn.connectTimeout = 6000
            conn.readTimeout = 6000
            conn.doOutput = true

            val authHeaders = identityManager.createAuthHeaders()
            for ((k, v) in authHeaders) {
                conn.setRequestProperty(k, v)
            }

            OutputStreamWriter(conn.outputStream, "UTF-8").use { writer ->
                writer.write(identityPayload.toString())
                writer.flush()
            }

            if (conn.responseCode in 200..299) {
                val responseStr = BufferedReader(InputStreamReader(conn.inputStream, "UTF-8")).use { it.readText() }
                val resJson = JSONObject(responseStr)
                val token = resJson.optString("cluster_token", "")
                if (token.isNotEmpty()) {
                    identityManager.commitRegistration(gw, token)
                }
                Log.i(TAG, "Successfully re-registered with gateway after 404.")
                true
            } else {
                false
            }
        } catch (e: Exception) {
            Log.e(TAG, "Re-registration attempt failed: ${e.message}")
            false
        }
    }

    /**
     * Summary dictionary with zero credential leaks.
     */
    fun getStatusJson(): JSONObject {
        return JSONObject().apply {
            put("is_running", isRunning.get())
            put("gateway_url", gatewayUrl ?: JSONObject.NULL)
            put("last_heartbeat_timestamp", lastHeartbeatTimestamp)
            put("consecutive_failures", consecutiveFailures)
            put("target_interval_seconds", resolveTargetIntervalSeconds())
            put("telemetry", lastKnownTelemetry?.toJsonObject() ?: JSONObject.NULL)
        }
    }
}
