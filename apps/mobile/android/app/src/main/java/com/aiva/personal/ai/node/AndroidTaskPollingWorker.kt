package com.aiva.personal.ai.node

import android.content.Context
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
 * AndroidTaskPollingWorker
 *
 * Outbound task retrieval and execution worker.
 * Connects periodically to PC-B Task Gateway (:5051) to pull tasks specifically
 * assigned to this Android node identity, executes them through AndroidTaskExecutor,
 * and submits back cryptographic execution receipts.
 *
 * Guarantees:
 * - 100% outbound communication; zero inbound ports.
 * - Battery-aware polling frequencies.
 * - Anti-replay authenticated headers on every poll and receipt.
 * - Duplicate worker prevention.
 */
class AndroidTaskPollingWorker(
    private val context: Context,
    private val identityManager: AndroidNodeIdentityManager,
    private val taskExecutor: AndroidTaskExecutor
) {

    companion object {
        private const val TAG = "AivaTaskWorker"
        private val random = Random()

        @Volatile
        private var instance: AndroidTaskPollingWorker? = null

        fun getInstance(
            context: Context,
            identityManager: AndroidNodeIdentityManager,
            taskExecutor: AndroidTaskExecutor
        ): AndroidTaskPollingWorker {
            return instance ?: synchronized(this) {
                instance ?: AndroidTaskPollingWorker(
                    context.applicationContext,
                    identityManager,
                    taskExecutor
                ).also { instance = it }
            }
        }
    }

    private val isRunning = AtomicBoolean(false)
    private var workerThread: Thread? = null

    @Volatile
    var gatewayUrl: String? = null
        private set

    @Volatile
    var lastPollTimestamp: Double = 0.0
        private set

    @Volatile
    var totalTasksExecuted: Int = 0
        private set

    private val batteryManager: BatteryOptimizationManager by lazy {
        BatteryOptimizationManager(context) { _, _ -> }
    }

    fun resolvePollingIntervalSeconds(): Int {
        return when (batteryManager.getMode()) {
            BatteryMode.PERFORMANCE -> 3
            BatteryMode.BALANCED -> 5
            BatteryMode.BATTERY_SAVER -> 15
            BatteryMode.ULTRA_LOW_POWER -> 60
        }
    }

    @Synchronized
    fun startWorker(targetGatewayUrl: String) {
        val cleanUrl = targetGatewayUrl.trim().removeSuffix("/")
        gatewayUrl = cleanUrl

        if (isRunning.get()) {
            Log.i(TAG, "Task polling worker already running. Updated gateway: $cleanUrl")
            return
        }

        if (identityManager.registrationState == NodeRegistrationState.REVOKED) {
            Log.w(TAG, "Cannot start task polling worker for REVOKED node.")
            return
        }

        isRunning.set(true)

        workerThread = Thread({
            Log.i(TAG, "Android Task Polling Worker started for gateway: $cleanUrl")
            while (isRunning.get()) {
                val interval = resolvePollingIntervalSeconds()
                try {
                    pollAndExecuteNextTask()
                } catch (e: Exception) {
                    Log.w(TAG, "Error in task polling cycle: ${e.message}")
                }

                try {
                    Thread.sleep(interval * 1000L)
                } catch (_: InterruptedException) {
                    break
                }
            }
            Log.i(TAG, "Android Task Polling Worker stopped.")
        }, "AIVA-Task-Polling-Worker").apply {
            isDaemon = true
            start()
        }
    }

    @Synchronized
    fun stopWorker() {
        if (!isRunning.get()) return
        isRunning.set(false)
        workerThread?.interrupt()
        workerThread = null
        Log.i(TAG, "Task polling worker halted.")
    }

    fun isRunning(): Boolean = isRunning.get()

    /**
     * Polls gateway for next pending task and executes it.
     */
    fun pollAndExecuteNextTask(): Boolean {
        val gw = gatewayUrl ?: return false
        val token = identityManager.getDecryptedClusterToken()
        if (identityManager.registrationState != NodeRegistrationState.REGISTERED || token.isNullOrBlank()) {
            return false
        }

        lastPollTimestamp = System.currentTimeMillis() / 1000.0

        // 1. Poll Gateway for task
        val pollEndpoint = "$gw/nodes/tasks/poll"
        val pollPayload = JSONObject().apply {
            put("node_id", identityManager.nodeId)
            put("installation_id", identityManager.installationId)
        }

        val taskJson = try {
            val url = URL(pollEndpoint)
            val conn = url.openConnection() as HttpURLConnection
            conn.requestMethod = "POST"
            conn.setRequestProperty("Content-Type", "application/json")
            conn.connectTimeout = 5000
            conn.readTimeout = 5000
            conn.doOutput = true

            val headers = identityManager.createAuthHeaders()
            for ((k, v) in headers) {
                conn.setRequestProperty(k, v)
            }

            OutputStreamWriter(conn.outputStream, "UTF-8").use {
                it.write(pollPayload.toString())
                it.flush()
            }

            if (conn.responseCode in 200..299) {
                val respStr = BufferedReader(InputStreamReader(conn.inputStream, "UTF-8")).use { it.readText() }
                val respJson = JSONObject(respStr)
                if (respJson.optString("status") == "task_assigned" && !respJson.isNull("task")) {
                    respJson.getJSONObject("task")
                } else {
                    null
                }
            } else if (conn.responseCode == 401) {
                Log.e(TAG, "Task poll returned 401: credentials invalid or revoked. Halting worker.")
                stopWorker()
                return false
            } else {
                null
            }
        } catch (_: Exception) {
            null
        } ?: return false

        // 2. Risk check & L2 Approval Notification
        val taskId = taskJson.optString("task_id", "")
        val capability = taskJson.optString("capability", "")
        val action = taskJson.optString("action", "")
        val riskTier = taskExecutor.classifyRiskTier(capability, action)

        if (riskTier == TaskRiskTier.L2_USER_VISIBLE) {
            try {
                val paramsMap = com.facebook.react.bridge.Arguments.createMap().apply {
                    putString("task_id", taskId)
                    putString("capability", capability)
                    putString("action", action)
                    putString("parameters", taskJson.optJSONObject("parameters")?.toString() ?: "{}")
                }
                AivaNodeModule.getInstance()?.sendEvent("AivaL2ApprovalRequested", paramsMap)
            } catch (e: Exception) {
                Log.w(TAG, "Could not emit L2 approval request event: ${e.message}")
            }

            if (taskExecutor.approvalManager.policy == LocalApprovalPolicy.MANUAL) {
                val startWait = System.currentTimeMillis()
                while (System.currentTimeMillis() - startWait < 15000L) {
                    if (taskExecutor.approvalManager.hasDecision(taskId)) {
                        break
                    }
                    try {
                        Thread.sleep(250L)
                    } catch (_: InterruptedException) {
                        break
                    }
                }
            }
        }

        // 3. Execute task through controlled adapter
        Log.i(TAG, "Retrieved authorized task [$taskId] from gateway. Executing...")
        val receiptJson = taskExecutor.executeTask(taskJson)
        totalTasksExecuted++

        // 3. Submit receipt back to Gateway
        val receiptEndpoint = "$gw/nodes/tasks/receipt"
        try {
            val url = URL(receiptEndpoint)
            val conn = url.openConnection() as HttpURLConnection
            conn.requestMethod = "POST"
            conn.setRequestProperty("Content-Type", "application/json")
            conn.connectTimeout = 6000
            conn.readTimeout = 6000
            conn.doOutput = true

            val headers = identityManager.createAuthHeaders()
            for ((k, v) in headers) {
                conn.setRequestProperty(k, v)
            }

            OutputStreamWriter(conn.outputStream, "UTF-8").use {
                it.write(receiptJson.toString())
                it.flush()
            }

            if (conn.responseCode in 200..299) {
                Log.i(TAG, "Execution receipt for [$taskId] acknowledged by Gateway.")
                return true
            } else {
                Log.w(TAG, "Receipt submission for [$taskId] returned HTTP ${conn.responseCode}")
                return false
            }
        } catch (e: Exception) {
            Log.e(TAG, "Failed to submit execution receipt: ${e.message}")
            return false
        }
    }

    fun getStatusJson(): JSONObject {
        return JSONObject().apply {
            put("is_running", isRunning.get())
            put("gateway_url", gatewayUrl ?: JSONObject.NULL)
            put("last_poll_timestamp", lastPollTimestamp)
            put("total_tasks_executed", totalTasksExecuted)
            put("polling_interval_seconds", resolvePollingIntervalSeconds())
        }
    }
}
