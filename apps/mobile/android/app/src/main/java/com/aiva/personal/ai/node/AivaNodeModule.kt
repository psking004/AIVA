package com.aiva.personal.ai.node

import android.util.Log
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.bridge.ReadableMap
import com.facebook.react.bridge.WritableMap
import org.json.JSONObject
import java.io.BufferedReader
import java.io.InputStreamReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import kotlin.concurrent.thread

/**
 * AivaNodeModule
 *
 * React Native bridge exposing secure Android Node Identity,
 * KeyStore management, authenticated registration, and credential rotation.
 */
class AivaNodeModule(private val reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext) {

    companion object {
        const val MODULE_NAME = "AivaNodeModule"
        private const val TAG = "AivaNodeModule"

        @Volatile
        private var instance: AivaNodeModule? = null

        fun getInstance(): AivaNodeModule? = instance
    }

    init {
        instance = this
    }

    fun sendEvent(eventName: String, params: WritableMap?) {
        try {
            if (reactContext.hasActiveReactInstance()) {
                reactContext
                    .getJSModule(com.facebook.react.modules.core.DeviceEventManagerModule.RCTDeviceEventEmitter::class.java)
                    .emit(eventName, params)
            }
        } catch (e: Exception) {
            Log.w(TAG, "Error emitting event $eventName: ${e.message}")
        }
    }

    private val identityManager: AndroidNodeIdentityManager by lazy {
        AndroidNodeIdentityManager(reactContext)
    }

    private val heartbeatManager: AndroidHeartbeatManager by lazy {
        AndroidHeartbeatManager.getInstance(reactContext, identityManager)
    }

    private val taskExecutor: AndroidTaskExecutor by lazy {
        AndroidTaskExecutor(reactContext, identityManager)
    }

    private val taskWorker: AndroidTaskPollingWorker by lazy {
        AndroidTaskPollingWorker.getInstance(reactContext, identityManager, taskExecutor)
    }

    override fun getName(): String = MODULE_NAME

    @ReactMethod
    fun getIdentity(promise: Promise) {
        try {
            val identityJson = identityManager.getNodeIdentityPayload()
            val map = Arguments.createMap()
            val keys = identityJson.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                when (val value = identityJson.get(key)) {
                    is String -> map.putString(key, value)
                    is Int -> map.putInt(key, value)
                    is Double -> map.putDouble(key, value)
                    is Boolean -> map.putBoolean(key, value)
                    else -> map.putString(key, value.toString())
                }
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("IDENTITY_ERROR", e.message)
        }
    }

    @ReactMethod
    fun getPublicStatus(promise: Promise) {
        try {
            val statusJson = identityManager.getPublicStatus()
            val map = Arguments.createMap()
            val keys = statusJson.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                when (val value = statusJson.get(key)) {
                    is String -> map.putString(key, value)
                    is Boolean -> map.putBoolean(key, value)
                    is Int -> map.putInt(key, value)
                    else -> map.putString(key, value.toString())
                }
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("STATUS_ERROR", e.message)
        }
    }

    @ReactMethod
    fun createAuthHeaders(promise: Promise) {
        try {
            val headers = identityManager.createAuthHeaders()
            val map = Arguments.createMap()
            for ((k, v) in headers) {
                map.putString(k, v)
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("AUTH_HEADER_ERROR", e.message)
        }
    }

    @ReactMethod
    fun registerWithGateway(gatewayUrl: String, promise: Promise) {
        thread(start = true) {
            try {
                val cleanUrl = gatewayUrl.trim().removeSuffix("/")
                val registerEndpoint = "$cleanUrl/nodes/register"
                val identityPayload = identityManager.getNodeIdentityPayload()

                val url = URL(registerEndpoint)
                val conn = url.openConnection() as HttpURLConnection
                conn.requestMethod = "POST"
                conn.setRequestProperty("Content-Type", "application/json")
                conn.setRequestProperty("Accept", "application/json")
                conn.connectTimeout = 8000
                conn.readTimeout = 8000
                conn.doOutput = true

                val authHeaders = identityManager.createAuthHeaders()
                for ((k, v) in authHeaders) {
                    conn.setRequestProperty(k, v)
                }

                OutputStreamWriter(conn.outputStream, "UTF-8").use { writer ->
                    writer.write(identityPayload.toString())
                    writer.flush()
                }

                val responseCode = conn.responseCode
                if (responseCode in 200..299) {
                    val responseStr = BufferedReader(InputStreamReader(conn.inputStream, "UTF-8")).use {
                        it.readText()
                    }
                    val resJson = JSONObject(responseStr)
                    val clusterToken = resJson.optString("cluster_token", "")

                    if (clusterToken.isNotEmpty()) {
                        identityManager.commitRegistration(cleanUrl, clusterToken)
                    }

                    val resultMap = Arguments.createMap().apply {
                        putBoolean("success", true)
                        putString("node_id", identityManager.nodeId)
                        putString("status", "registered")
                        putString("gateway_url", cleanUrl)
                    }
                    promise.resolve(resultMap)
                } else {
                    val errStr = BufferedReader(InputStreamReader(conn.errorStream ?: conn.inputStream, "UTF-8")).use {
                        it.readText()
                    }
                    promise.reject("REGISTRATION_FAILED", "Gateway returned HTTP $responseCode: $errStr")
                }
            } catch (e: Exception) {
                Log.e(TAG, "Registration attempt failed: ${e.message}")
                promise.reject("REGISTRATION_ERROR", e.message)
            }
        }
    }

    @ReactMethod
    fun rotateClusterToken(newToken: String, promise: Promise) {
        try {
            identityManager.rotateClusterToken(newToken)
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("ROTATION_ERROR", e.message)
        }
    }

    @ReactMethod
    fun revokeIdentity(promise: Promise) {
        try {
            heartbeatManager.stopHeartbeat()
            identityManager.revokeNodeIdentity()
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("REVOCATION_ERROR", e.message)
        }
    }

    @ReactMethod
    fun startHeartbeat(gatewayUrl: String, promise: Promise) {
        try {
            heartbeatManager.startHeartbeat(gatewayUrl)
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("HEARTBEAT_START_ERROR", e.message)
        }
    }

    @ReactMethod
    fun stopHeartbeat(promise: Promise) {
        try {
            heartbeatManager.stopHeartbeat()
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("HEARTBEAT_STOP_ERROR", e.message)
        }
    }

    @ReactMethod
    fun getHeartbeatStatus(promise: Promise) {
        try {
            val status = heartbeatManager.getStatusJson()
            val map = Arguments.createMap()
            val keys = status.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                when (val value = status.get(key)) {
                    is Boolean -> map.putBoolean(key, value)
                    is Int -> map.putInt(key, value)
                    is Double -> map.putDouble(key, value)
                    is String -> map.putString(key, value)
                    else -> map.putString(key, value.toString())
                }
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("HEARTBEAT_STATUS_ERROR", e.message)
        }
    }

    @ReactMethod
    fun collectTelemetry(promise: Promise) {
        try {
            val telemetry = heartbeatManager.collectTelemetry()
            val map = Arguments.createMap().apply {
                putInt("battery_pct", telemetry.batteryPct)
                putBoolean("is_charging", telemetry.isCharging)
                putString("battery_mode", telemetry.batteryMode)
                putDouble("available_ram_mb", telemetry.availableRamMb.toDouble())
                putDouble("total_ram_mb", telemetry.totalRamMb.toDouble())
                putDouble("available_storage_mb", telemetry.availableStorageMb.toDouble())
                putString("network_type", telemetry.networkType)
                putInt("current_workload", telemetry.currentWorkload)
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("TELEMETRY_ERROR", e.message)
        }
    }

    @ReactMethod
    fun startTaskWorker(gatewayUrl: String, promise: Promise) {
        try {
            taskWorker.startWorker(gatewayUrl)
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("TASK_WORKER_START_ERROR", e.message)
        }
    }

    @ReactMethod
    fun stopTaskWorker(promise: Promise) {
        try {
            taskWorker.stopWorker()
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("TASK_WORKER_STOP_ERROR", e.message)
        }
    }

    @ReactMethod
    fun getTaskWorkerStatus(promise: Promise) {
        try {
            val status = taskWorker.getStatusJson()
            val map = Arguments.createMap()
            val keys = status.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                when (val value = status.get(key)) {
                    is Boolean -> map.putBoolean(key, value)
                    is Int -> map.putInt(key, value)
                    is Double -> map.putDouble(key, value)
                    is String -> map.putString(key, value)
                    else -> map.putString(key, value.toString())
                }
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("TASK_WORKER_STATUS_ERROR", e.message)
        }
    }

    @ReactMethod
    fun executeTaskLocally(taskJsonStr: String, promise: Promise) {
        try {
            val taskObj = JSONObject(taskJsonStr)
            val receipt = taskExecutor.executeTask(taskObj)
            val map = Arguments.createMap()
            val keys = receipt.keys()
            while (keys.hasNext()) {
                val key = keys.next()
                when (val value = receipt.get(key)) {
                    is String -> map.putString(key, value)
                    is Double -> map.putDouble(key, value)
                    is Boolean -> map.putBoolean(key, value)
                    is Int -> map.putInt(key, value)
                    is JSONObject -> map.putString(key, value.toString())
                    else -> map.putString(key, value.toString())
                }
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("LOCAL_TASK_EXECUTION_ERROR", e.message)
        }
    }

    @ReactMethod
    fun createApprovalGrant(taskId: String, capability: String, action: String, promise: Promise) {
        try {
            val grant = taskExecutor.approvalManager.createApprovalGrant(taskId, capability, action)
            val map = Arguments.createMap().apply {
                putString("approval_token", grant.approvalToken)
                putString("task_id", grant.taskId)
                putString("capability", grant.capability)
                putString("action", grant.action)
                putDouble("granted_at", grant.grantedAt)
                putDouble("expires_at", grant.expiresAt)
                putString("status", grant.status)
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("APPROVAL_GRANT_ERROR", e.message)
        }
    }

    @ReactMethod
    fun recordDenial(taskId: String, capability: String, action: String, promise: Promise) {
        try {
            taskExecutor.approvalManager.recordDenial(taskId, capability, action)
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("APPROVAL_DENIAL_ERROR", e.message)
        }
    }

    @ReactMethod
    fun setApprovalPolicy(policyName: String, promise: Promise) {
        try {
            val policy = when (policyName.uppercase()) {
                "ALWAYS_DENY" -> LocalApprovalPolicy.ALWAYS_DENY
                "AUTO_APPROVE_TESTING" -> LocalApprovalPolicy.AUTO_APPROVE_TESTING
                else -> LocalApprovalPolicy.MANUAL
            }
            taskExecutor.approvalManager.policy = policy
            promise.resolve(policy.name)
        } catch (e: Exception) {
            promise.reject("SET_POLICY_ERROR", e.message)
        }
    }
}
