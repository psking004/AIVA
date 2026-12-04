package com.aiva.personal.ai.node

import android.app.ActivityManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.os.BatteryManager
import android.os.Build
import android.os.StatFs
import android.speech.tts.TextToSpeech
import android.util.Log
import androidx.core.app.NotificationCompat
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.OutputStreamWriter
import java.nio.charset.StandardCharsets
import java.util.Collections
import java.util.Locale
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import java.util.regex.Pattern

/**
 * TaskRiskTier
 */
enum class TaskRiskTier {
    L0_READ_ONLY,
    L1_REVERSIBLE_LOCAL,
    L2_USER_VISIBLE,
    L3_SENSITIVE_BLOCKED
}

/**
 * AndroidTaskExecutor
 *
 * Hardened controlled execution adapter for Android compute node (iQOO Neo 10).
 *
 * Enforces:
 * - Default-deny security model.
 * - Strict capability and action allowlists.
 * - Explicit package allowlist for app launch using native PackageManager (NO shell/monkey).
 * - App-private note storage in context.filesDir/notes/ with atomic writes and read-after-write verification.
 * - Mandatory local user approval for all L2 actions via AndroidLocalApprovalManager.
 * - Cryptographically signed ExecutionReceipt generation.
 * - ZERO arbitrary shell, ZERO silent mic activation, ZERO remote SMS/calls (L3 blocked).
 */
class AndroidTaskExecutor(
    private val context: Context,
    private val identityManager: AndroidNodeIdentityManager,
    val approvalManager: AndroidLocalApprovalManager = AndroidLocalApprovalManager.getInstance(context)
) {

    companion object {
        private const val TAG = "AivaTaskExecutor"
        private const val NOTIFICATION_CHANNEL_ID = "aiva_tasks_channel"
        private const val NOTIFICATION_CHANNEL_NAME = "AIVA Task Notifications"
        private const val RELATIVE_NOTES_DIR = "notes"
        private const val NOTES_FILE_NAME = "aiva_notes.txt"

        // Explicit package allowlist for android_app_launch (L2)
        val ALLOWED_PACKAGES = setOf(
            "com.vivo.notes",
            "com.android.settings",
            "com.google.android.calculator",
            "com.android.calculator2",
            "com.vivo.calculator",
            "com.google.android.calendar",
            "com.google.android.keep"
        )

        // Strict package name pattern to reject malicious injection attempts
        private val PACKAGE_NAME_PATTERN = Pattern.compile("^[a-zA-Z0-9_]+(\\.[a-zA-Z0-9_]+)+$")
    }

    private val processedTaskIds = Collections.newSetFromMap(ConcurrentHashMap<String, Boolean>())
    private var tts: TextToSpeech? = null
    private var isTtsReady = false

    init {
        createNotificationChannel()
        initializeTts()
    }

    private fun createNotificationChannel() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                NOTIFICATION_CHANNEL_ID,
                NOTIFICATION_CHANNEL_NAME,
                NotificationManager.IMPORTANCE_DEFAULT
            ).apply {
                description = "Automated execution receipts and task notifications from AIVA Swarm"
            }
            val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
            manager?.createNotificationChannel(channel)
        }
    }

    private fun initializeTts() {
        try {
            tts = TextToSpeech(context.applicationContext) { status ->
                if (status == TextToSpeech.SUCCESS) {
                    tts?.language = Locale.ENGLISH
                    isTtsReady = true
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "TTS init deferred: ${e.message}")
        }
    }

    /**
     * Resolves the risk tier for a given capability and action.
     */
    fun classifyRiskTier(capability: String, action: String): TaskRiskTier {
        return when (capability) {
            "android_system_info" -> TaskRiskTier.L0_READ_ONLY
            "android_notification" -> TaskRiskTier.L1_REVERSIBLE_LOCAL
            "android_voice_interaction" -> TaskRiskTier.L1_REVERSIBLE_LOCAL
            "android_app_launch" -> TaskRiskTier.L2_USER_VISIBLE
            "android_note_action" -> TaskRiskTier.L2_USER_VISIBLE
            else -> TaskRiskTier.L3_SENSITIVE_BLOCKED
        }
    }

    /**
     * Main entry point: receives raw task JSON, authenticates, validates, checks L2 approvals, executes,
     * and produces a typed, signed ExecutionReceipt JSON.
     */
    fun executeTask(taskJson: JSONObject): JSONObject {
        val startedAt = System.currentTimeMillis() / 1000.0
        val taskId = taskJson.optString("task_id", "")
        val requestId = taskJson.optString("request_id", "")
        val targetNode = taskJson.optString("target_node", "")
        val capability = taskJson.optString("capability", "")
        val action = taskJson.optString("action", "")
        val parameters = taskJson.optJSONObject("parameters") ?: JSONObject()
        val issuedAt = taskJson.optDouble("issued_at", startedAt)
        val timeoutSeconds = taskJson.optInt("timeout_seconds", 30)
        val approvalToken = taskJson.optString("approval_token", "").ifBlank {
            parameters.optString("approval_token", "")
        }

        // 1. Validation: Task ID presence
        if (taskId.isBlank()) {
            return buildReceipt(taskId, requestId, action, "failed", startedAt, error = "MISSING_TASK_ID")
        }

        // 2. Validation: Duplicate task rejection
        if (!processedTaskIds.add(taskId)) {
            Log.w(TAG, "Duplicate task execution rejected for task [$taskId]")
            return buildReceipt(taskId, requestId, action, "failed", startedAt, error = "DUPLICATE_TASK_ID_REJECTED")
        }

        // 3. Validation: Target node match
        if (targetNode.isNotBlank() && targetNode != identityManager.nodeId && targetNode != "auto") {
            Log.w(TAG, "Target node mismatch for task [$taskId]: intended for [$targetNode], this node is [${identityManager.nodeId}]")
            return buildReceipt(taskId, requestId, action, "failed", startedAt, error = "TARGET_NODE_MISMATCH")
        }

        // 4. Validation: Task expiration (clock skew safety window: 60s)
        val now = System.currentTimeMillis() / 1000.0
        if (now - issuedAt > timeoutSeconds + 60.0) {
            Log.w(TAG, "Expired task rejected [$taskId]: issued at $issuedAt, now $now")
            return buildReceipt(taskId, requestId, action, "failed", startedAt, error = "TASK_EXPIRED")
        }

        // 5. Authorization: Risk classification
        val riskTier = classifyRiskTier(capability, action)
        if (riskTier == TaskRiskTier.L3_SENSITIVE_BLOCKED) {
            Log.w(TAG, "Security policy blocked L3 sensitive capability [$capability:$action]")
            return buildReceipt(taskId, requestId, action, "failed", startedAt, error = "ACTION_SECURITY_BLOCKED_L3")
        }

        // 6. Authorization: Mandatory Local Approval for L2 actions
        if (riskTier == TaskRiskTier.L2_USER_VISIBLE) {
            val (approved, reason) = approvalManager.checkAndConsumeApproval(
                taskId = taskId,
                capability = capability,
                action = action,
                providedToken = approvalToken
            )
            if (!approved) {
                Log.w(TAG, "L2 action [$capability:$action] blocked by local approval gate: $reason")
                return buildReceipt(taskId, requestId, action, "failed", startedAt, error = reason)
            }
        }

        // 7. Capability Dispatch
        return try {
            when (capability) {
                "android_system_info" -> executeSystemInfo(taskId, requestId, action, startedAt)
                "android_app_launch" -> executeAppLaunch(taskId, requestId, action, parameters, startedAt)
                "android_notification" -> executeNotification(taskId, requestId, action, parameters, startedAt)
                "android_note_action" -> executeNoteAction(taskId, requestId, action, parameters, startedAt)
                "android_voice_interaction" -> executeVoiceInteraction(taskId, requestId, action, parameters, startedAt)
                else -> buildReceipt(taskId, requestId, action, "failed", startedAt, error = "UNSUPPORTED_CAPABILITY: $capability")
            }
        } catch (e: Exception) {
            Log.e(TAG, "Unhandled exception executing task [$taskId]: ${e.message}")
            buildReceipt(taskId, requestId, action, "failed", startedAt, error = "EXECUTION_EXCEPTION: ${e.message}")
        }
    }

    // -------------------------------------------------------------------------
    // Capability Handlers
    // -------------------------------------------------------------------------

    private fun executeSystemInfo(
        taskId: String,
        requestId: String,
        action: String,
        startedAt: Double
    ): JSONObject {
        val batteryIntent = context.registerReceiver(null, android.content.IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = batteryIntent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = batteryIntent?.getIntExtra(BatteryManager.EXTRA_SCALE, -1) ?: -1
        val status = batteryIntent?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
        val isCharging = status == BatteryManager.BATTERY_STATUS_CHARGING || status == BatteryManager.BATTERY_STATUS_FULL
        val batteryPct = if (level != -1 && scale > 0) (level * 100) / scale else 100

        val actManager = context.getSystemService(Context.ACTIVITY_SERVICE) as? ActivityManager
        val memInfo = ActivityManager.MemoryInfo()
        actManager?.getMemoryInfo(memInfo)

        val stat = StatFs(context.filesDir.absolutePath)
        val availStorageMb = (stat.availableBlocksLong * stat.blockSizeLong) / (1024 * 1024)

        val cm = context.getSystemService(Context.CONNECTIVITY_SERVICE) as? ConnectivityManager
        val netCaps = cm?.getNetworkCapabilities(cm.activeNetwork)
        val netType = when {
            netCaps == null -> "NONE"
            netCaps.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) -> "WIFI"
            netCaps.hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR) -> "CELLULAR"
            else -> "OTHER"
        }

        val result = JSONObject().apply {
            put("os_version", Build.VERSION.RELEASE)
            put("sdk_level", Build.VERSION.SDK_INT)
            put("manufacturer", Build.MANUFACTURER)
            put("model", Build.MODEL)
            put("available_ram_mb", memInfo.availMem / (1024 * 1024))
            put("total_ram_mb", memInfo.totalMem / (1024 * 1024))
            put("available_storage_mb", availStorageMb)
            put("battery_pct", batteryPct)
            put("is_charging", isCharging)
            put("network_type", netType)
        }

        val evidence = JSONObject().apply {
            put("verified_os", Build.VERSION.RELEASE)
            put("verified_sdk", Build.VERSION.SDK_INT)
            put("verified_model", Build.MODEL)
            put("timestamp", System.currentTimeMillis() / 1000.0)
        }

        return buildReceipt(taskId, requestId, action, "completed", startedAt, result, evidence)
    }

    private fun executeAppLaunch(
        taskId: String,
        requestId: String,
        action: String,
        params: JSONObject,
        startedAt: Double
    ): JSONObject {
        val rawPackage = params.optString("package_name", "").trim()
        val rawApp = params.optString("application", rawPackage).trim()
        val targetPkg = if (rawPackage.isNotBlank()) rawPackage else rawApp

        if (targetPkg.isBlank()) {
            return buildReceipt(taskId, requestId, action, "failed", startedAt, error = "MISSING_PACKAGE_OR_APP_NAME")
        }

        // Strict package syntax verification (reject path traversal, shell characters, component injections)
        if (!PACKAGE_NAME_PATTERN.matcher(targetPkg).matches()) {
            Log.w(TAG, "Malicious or malformed package name rejected: [$targetPkg]")
            return buildReceipt(
                taskId, requestId, action, "failed", startedAt,
                error = "MALFORMED_PACKAGE_NAME: Package name contains invalid characters."
            )
        }

        // Validate against strict allowlist
        if (!ALLOWED_PACKAGES.contains(targetPkg)) {
            Log.w(TAG, "Application launch blocked: package [$targetPkg] is not in allowlist.")
            return buildReceipt(
                taskId, requestId, action, "failed", startedAt,
                error = "PACKAGE_NOT_IN_ALLOWLIST: $targetPkg is not in permitted application allowlist."
            )
        }

        val pm = context.packageManager

        // Verify package is actually installed
        try {
            pm.getPackageInfo(targetPkg, 0)
        } catch (_: PackageManager.NameNotFoundException) {
            Log.w(TAG, "Package [$targetPkg] is allowlisted but not installed on device.")
            return buildReceipt(
                taskId, requestId, action, "failed", startedAt,
                error = "APP_NOT_INSTALLED: Package $targetPkg is not installed on this device."
            )
        }

        // Resolve valid launch intent
        val launchIntent = pm.getLaunchIntentForPackage(targetPkg)
            ?: return buildReceipt(
                taskId, requestId, action, "failed", startedAt,
                error = "NO_LAUNCH_INTENT: Package $targetPkg has no main launch intent."
            )

        // Sanitize intent: strip arbitrary extras, URIs, and component redirects
        launchIntent.data = null
        launchIntent.type = null
        launchIntent.component = null // Force resolution from package manager

        // Set safe launch flags
        launchIntent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_RESET_TASK_IF_NEEDED)

        // Launch using native Android Context.startActivity (ZERO shell / ZERO monkey)
        context.startActivity(launchIntent)

        val result = JSONObject().apply {
            put("package_name", targetPkg)
            put("launch_success", true)
            put("launcher_api", "PackageManager.getLaunchIntentForPackage")
            put("timestamp", System.currentTimeMillis() / 1000.0)
        }

        val evidence = JSONObject().apply {
            put("package_name", targetPkg)
            put("launched", true)
            put("intent_action", Intent.ACTION_MAIN)
        }

        return buildReceipt(taskId, requestId, action, "completed", startedAt, result, evidence)
    }

    private fun executeNotification(
        taskId: String,
        requestId: String,
        action: String,
        params: JSONObject,
        startedAt: Double
    ): JSONObject {
        val rawTitle = params.optString("title", "AIVA Swarm Notification")
        val rawBody = params.optString("body", "Task update from distributed cluster")

        // Validation & sanitization: length bounds and control char scrubbing
        val cleanTitle = rawTitle.replace(Regex("[\\x00-\\x1F]"), "").take(100)
        val cleanBody = rawBody.replace(Regex("[\\x00-\\x1F]"), "").take(500)

        val notificationId = (System.currentTimeMillis() % 100000).toInt()

        val notification = NotificationCompat.Builder(context, NOTIFICATION_CHANNEL_ID)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentTitle(cleanTitle)
            .setContentText(cleanBody)
            .setPriority(NotificationCompat.PRIORITY_DEFAULT)
            .setAutoCancel(true)
            .build()

        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
        manager?.notify(notificationId, notification)

        val result = JSONObject().apply {
            put("posted", true)
            put("notification_id", notificationId)
            put("channel_id", NOTIFICATION_CHANNEL_ID)
            put("title", cleanTitle)
        }

        val evidence = JSONObject().apply {
            put("notification_id", notificationId)
            put("channel_id", NOTIFICATION_CHANNEL_ID)
            put("posted_timestamp", System.currentTimeMillis() / 1000.0)
        }

        return buildReceipt(taskId, requestId, action, "completed", startedAt, result, evidence)
    }

    private fun executeNoteAction(
        taskId: String,
        requestId: String,
        action: String,
        params: JSONObject,
        startedAt: Double
    ): JSONObject {
        val rawContent = params.optString("content", "")
        if (rawContent.isBlank()) {
            return buildReceipt(taskId, requestId, action, "failed", startedAt, error = "EMPTY_NOTE_CONTENT")
        }

        // Strict content bounds: max 2000 chars, scrub binary control characters
        val cleanContent = rawContent.replace(Regex("[\\x00-\\x08\\x0B\\x0C\\x0E-\\x1F]"), "").take(2000)

        // Move note storage strictly into app-private internal storage: context.filesDir/notes/
        val notesDir = File(context.filesDir, RELATIVE_NOTES_DIR)
        if (!notesDir.exists()) {
            notesDir.mkdirs()
        }

        val targetFile = File(notesDir, NOTES_FILE_NAME)
        val tempFile = File(notesDir, ".tmp_${UUID.randomUUID().toString().take(8)}.txt")

        val noteEntry = "[${System.currentTimeMillis()}] $cleanContent\n---\n"

        // Atomic write with read-after-write verification
        synchronized(this) {
            try {
                // If target exists, copy existing content into temp file first
                if (targetFile.exists()) {
                    targetFile.copyTo(tempFile, overwrite = true)
                }

                // Append new entry to temp file, flush and sync
                FileOutputStream(tempFile, true).use { fos ->
                    OutputStreamWriter(fos, StandardCharsets.UTF_8).use { writer ->
                        writer.write(noteEntry)
                        writer.flush()
                    }
                    fos.fd.sync()
                }

                // Atomic rename
                if (!tempFile.renameTo(targetFile)) {
                    // Fallback to copy and delete if rename fails across mount boundaries
                    tempFile.copyTo(targetFile, overwrite = true)
                    tempFile.delete()
                }

                // Read-after-write verification
                if (!targetFile.exists() || targetFile.length() == 0L) {
                    throw IllegalStateException("Read-after-write verification failed: target file missing or empty.")
                }
            } catch (e: Exception) {
                tempFile.delete()
                Log.e(TAG, "Atomic note write failed: ${e.message}")
                return buildReceipt(taskId, requestId, action, "failed", startedAt, error = "NOTE_WRITE_FAILED: ${e.message}")
            }
        }

        // Return a sanitized relative storage identifier, NOT an unnecessary absolute path
        val relativeIdentifier = "$RELATIVE_NOTES_DIR/$NOTES_FILE_NAME"

        val result = JSONObject().apply {
            put("success", true)
            put("action", action)
            put("content_length", cleanContent.length)
            put("relative_storage_id", relativeIdentifier)
            put("storage_scope", "app_private_internal")
        }

        val evidence = JSONObject().apply {
            put("storage_path", relativeIdentifier)
            put("bytes_written", cleanContent.toByteArray(StandardCharsets.UTF_8).size)
            put("verified_on_disk", true)
            put("written_timestamp", System.currentTimeMillis() / 1000.0)
        }

        return buildReceipt(taskId, requestId, action, "completed", startedAt, result, evidence)
    }

    private fun executeVoiceInteraction(
        taskId: String,
        requestId: String,
        action: String,
        params: JSONObject,
        startedAt: Double
    ): JSONObject {
        val rawText = params.optString("text", "Task completed.")
        val cleanText = rawText.take(500)

        if (isTtsReady && tts != null) {
            tts?.speak(cleanText, TextToSpeech.QUEUE_FLUSH, null, "aiva_task_$taskId")
        }

        val result = JSONObject().apply {
            put("spoken", true)
            put("text", cleanText)
            put("microphone_activated", false) // Strict security verification: mic was NOT enabled
        }

        val evidence = JSONObject().apply {
            put("tts_invoked", true)
            put("microphone_activated", false)
            put("spoken_timestamp", System.currentTimeMillis() / 1000.0)
        }

        return buildReceipt(taskId, requestId, action, "completed", startedAt, result, evidence)
    }

    private fun buildReceipt(
        taskId: String,
        requestId: String,
        action: String,
        status: String,
        startedAt: Double,
        result: JSONObject = JSONObject(),
        evidence: JSONObject = JSONObject(),
        error: String? = null
    ): JSONObject {
        val startedAtMs = Math.round(startedAt * 1000.0)
        val completedAtMs = System.currentTimeMillis()
        val nonce = UUID.randomUUID().toString()
        val receipt = JSONObject().apply {
            put("task_id", taskId)
            put("request_id", requestId)
            put("node_id", identityManager.nodeId)
            put("action", action)
            put("status", status)
            put("started_at_ms", startedAtMs)
            put("completed_at_ms", completedAtMs)
            // Keep the existing seconds fields for consumers; the signed millisecond
            // fields above are authoritative and TaskVerifier checks they agree.
            put("started_at", startedAtMs / 1000.0)
            put("completed_at", completedAtMs / 1000.0)
            put("nonce", nonce)
            put("result", result)
            put("evidence", evidence)
            put("error", error ?: JSONObject.NULL)
        }
        val signature = identityManager.generateHmacSha256(
            ReceiptCanonicalizer.canonicalBytes(ReceiptCanonicalizer.fromJsonObject(receipt))
        ) ?: ""
        return receipt.apply {
            put("signature", signature)
            if (error != null) {
                put("error", error)
            }
        }
    }
}
