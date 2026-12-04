package com.aiva.personal.ai.node

import android.content.Context
import android.util.Log
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap

enum class LocalApprovalPolicy {
    MANUAL,
    ALWAYS_DENY,
    AUTO_APPROVE_TESTING
}

data class LocalApprovalGrant(
    val approvalToken: String,
    val taskId: String,
    val capability: String,
    val action: String,
    val grantedAt: Double,
    val expiresAt: Double,
    var status: String = "GRANTED", // GRANTED, DENIED, CONSUMED, EXPIRED
    var consumedAt: Double? = null
)

/**
 * AndroidLocalApprovalManager
 *
 * Local approval security gate enforcing user consent on L2 actions
 * (e.g., application launches and private note persistence).
 *
 * Security Invariants:
 * - A remote coordinator CANNOT bypass local approval.
 * - Approvals are strictly task-bound (token must match taskId).
 * - Approvals expire after TTL (default 120s).
 * - Single-use enforcement: replayed tokens are rejected.
 */
class AndroidLocalApprovalManager(private val context: Context) {

    companion object {
        private const val TAG = "AivaApprovalManager"

        @Volatile
        private var instance: AndroidLocalApprovalManager? = null

        fun getInstance(context: Context): AndroidLocalApprovalManager {
            return instance ?: synchronized(this) {
                instance ?: AndroidLocalApprovalManager(context.applicationContext).also { instance = it }
            }
        }
    }

    var policy: LocalApprovalPolicy = LocalApprovalPolicy.MANUAL

    // In-memory approval grants: { taskId -> LocalApprovalGrant }
    private val grantsByTaskId = ConcurrentHashMap<String, LocalApprovalGrant>()
    // In-memory approval grants: { approvalToken -> LocalApprovalGrant }
    private val grantsByToken = ConcurrentHashMap<String, LocalApprovalGrant>()

    /**
     * Creates an approved grant for a given task ID (e.g. via local UI prompt).
     */
    fun createApprovalGrant(
        taskId: String,
        capability: String,
        action: String,
        ttlSeconds: Int = 120
    ): LocalApprovalGrant {
        val token = "grant-${UUID.randomUUID()}"
        val now = System.currentTimeMillis() / 1000.0
        val grant = LocalApprovalGrant(
            approvalToken = token,
            taskId = taskId,
            capability = capability,
            action = action,
            grantedAt = now,
            expiresAt = now + ttlSeconds,
            status = "GRANTED"
        )
        grantsByTaskId[taskId] = grant
        grantsByToken[token] = grant
        Log.i(TAG, "Created local approval grant for task [$taskId], token [$token], expires in ${ttlSeconds}s")
        return grant
    }

    /**
     * Explicitly records user denial for a task ID.
     */
    fun recordDenial(taskId: String, capability: String = "", action: String = "") {
        val now = System.currentTimeMillis() / 1000.0
        val token = "denial-${UUID.randomUUID()}"
        val grant = LocalApprovalGrant(
            approvalToken = token,
            taskId = taskId,
            capability = capability,
            action = action,
            grantedAt = now,
            expiresAt = now + 120,
            status = "DENIED"
        )
        grantsByTaskId[taskId] = grant
        grantsByToken[token] = grant
        Log.w(TAG, "Recorded local approval DENIAL for task [$taskId]")
    }

    /**
     * Checks if a decision (GRANT or DENY) has already been reached for a taskId.
     */
    fun hasDecision(taskId: String): Boolean {
        val grant = grantsByTaskId[taskId] ?: return false
        return grant.status == "GRANTED" || grant.status == "DENIED"
    }

    /**
     * Verifies and atomically consumes approval for an L2 task.
     * Returns Pair(isApproved, reason).
     */
    @Synchronized
    fun checkAndConsumeApproval(
        taskId: String,
        capability: String,
        action: String,
        providedToken: String?
    ): Pair<Boolean, String> {
        val now = System.currentTimeMillis() / 1000.0

        if (policy == LocalApprovalPolicy.ALWAYS_DENY) {
            return Pair(false, "L2_APPROVAL_DENIED: Device policy is configured to ALWAYS_DENY.")
        }

        if (policy == LocalApprovalPolicy.AUTO_APPROVE_TESTING) {
            return Pair(true, "AUTO_APPROVED_TESTING")
        }

        // Locate grant by taskId or provided token
        val grant = grantsByTaskId[taskId]
            ?: (if (!providedToken.isNullOrBlank()) grantsByToken[providedToken] else null)

        if (grant == null) {
            Log.w(TAG, "No local approval grant found for L2 task [$taskId]. Blocking execution.")
            return Pair(false, "L2_APPROVAL_REQUIRED: Local user approval required for L2 action '$action'.")
        }

        // Check task ID binding
        if (grant.taskId != taskId) {
            Log.w(TAG, "Approval grant task ID mismatch: token bound to [${grant.taskId}], attempted on [$taskId]")
            return Pair(false, "L2_APPROVAL_TASK_ID_MISMATCH: Approval token is bound to '${grant.taskId}', not '$taskId'.")
        }

        // Check denial
        if (grant.status == "DENIED") {
            Log.w(TAG, "L2 task [$taskId] was explicitly denied by local user.")
            return Pair(false, "L2_APPROVAL_DENIED: Local user denied execution of task '$taskId'.")
        }

        // Check consumed (replay)
        if (grant.status == "CONSUMED") {
            Log.w(TAG, "Replayed approval grant rejected for task [$taskId]")
            return Pair(false, "L2_APPROVAL_REPLAYED: Approval grant has already been consumed.")
        }

        // Check expiration
        if (now > grant.expiresAt) {
            grant.status = "EXPIRED"
            Log.w(TAG, "Expired approval grant rejected for task [$taskId]")
            return Pair(false, "L2_APPROVAL_EXPIRED: Local approval grant expired at ${grant.expiresAt}, current time is $now.")
        }

        // Atomically consume grant
        grant.status = "CONSUMED"
        grant.consumedAt = now
        Log.i(TAG, "Local approval grant successfully consumed for task [$taskId].")
        return Pair(true, "OK")
    }

    fun clearGrants() {
        grantsByTaskId.clear()
        grantsByToken.clear()
    }
}
