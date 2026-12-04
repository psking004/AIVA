package com.aiva.personal.ai.node

import android.content.Context
import android.os.Build
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import org.json.JSONObject
import java.io.File
import java.security.KeyStore
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * AndroidKeyStoreManager
 *
 * Hardware-backed (AndroidKeyStore) AES-256-GCM encryption manager.
 * Securely stores cluster tokens, node identity secrets, and authentication keys.
 * Cluster secrets are NEVER stored in plaintext SharedPreferences.
 */
class AndroidKeyStoreManager(private val context: Context) {

    companion object {
        private const val TAG = "AivaKeyStore"
        private const val ANDROID_KEYSTORE = "AndroidKeyStore"
        private const val MASTER_KEY_ALIAS = "aiva_node_master_key_v1"
        private const val CIPHER_TRANSFORMATION = "AES/GCM/NoPadding"
        private const val GCM_TAG_LENGTH = 128
        private const val VAULT_FILE_NAME = "aiva_secure_keystore_vault.enc"
    }

    private val isAndroidKeyStoreAvailable: Boolean by lazy {
        try {
            val ks = KeyStore.getInstance(ANDROID_KEYSTORE)
            ks.load(null)
            true
        } catch (_: Exception) {
            false
        }
    }

    // In-memory fallback key for testing environments where AndroidKeyStore provider is absent
    private var testFallbackKey: SecretKey? = null

    init {
        ensureMasterKey()
    }

    private fun ensureMasterKey() {
        try {
            if (isAndroidKeyStoreAvailable) {
                val keyStore = KeyStore.getInstance(ANDROID_KEYSTORE)
                keyStore.load(null)
                if (!keyStore.containsAlias(MASTER_KEY_ALIAS)) {
                    val keyGenerator = KeyGenerator.getInstance(
                        KeyProperties.KEY_ALGORITHM_AES,
                        ANDROID_KEYSTORE
                    )
                    val spec = KeyGenParameterSpec.Builder(
                        MASTER_KEY_ALIAS,
                        KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
                    )
                        .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                        .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                        .setKeySize(256)
                        .setRandomizedEncryptionRequired(true)
                        .build()
                    keyGenerator.init(spec)
                    keyGenerator.generateKey()
                    Log.i(TAG, "Initialized new hardware-backed AES-256 master key in AndroidKeyStore.")
                }
            } else {
                if (testFallbackKey == null) {
                    val randomBytes = ByteArray(32)
                    SecureRandom().nextBytes(randomBytes)
                    testFallbackKey = SecretKeySpec(randomBytes, "AES")
                }
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error ensuring master key in KeyStore: ${e.message}")
        }
    }

    private fun getSecretKey(): SecretKey {
        return if (isAndroidKeyStoreAvailable) {
            val keyStore = KeyStore.getInstance(ANDROID_KEYSTORE)
            keyStore.load(null)
            keyStore.getKey(MASTER_KEY_ALIAS, null) as? SecretKey
                ?: throw IllegalStateException("Failed to load master key from AndroidKeyStore")
        } else {
            testFallbackKey ?: throw IllegalStateException("Fallback test key is uninitialized")
        }
    }

    /**
     * Encrypts plaintext string using AES-256-GCM.
     * Returns Base64-encoded JSON containing IV and ciphertext.
     */
    fun encrypt(plaintext: String): String {
        val secretKey = getSecretKey()
        val cipher = Cipher.getInstance(CIPHER_TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, secretKey)
        val iv = cipher.iv
        val ciphertext = cipher.doFinal(plaintext.toByteArray(Charsets.UTF_8))

        val payload = JSONObject().apply {
            put("iv", Base64.encodeToString(iv, Base64.NO_WRAP))
            put("data", Base64.encodeToString(ciphertext, Base64.NO_WRAP))
            put("created_at", System.currentTimeMillis())
        }
        return Base64.encodeToString(payload.toString().toByteArray(Charsets.UTF_8), Base64.NO_WRAP)
    }

    /**
     * Decrypts Base64-encoded encrypted payload using AES-256-GCM.
     */
    fun decrypt(encryptedBase64: String): String {
        val decodedJsonStr = String(Base64.decode(encryptedBase64, Base64.NO_WRAP), Charsets.UTF_8)
        val payload = JSONObject(decodedJsonStr)
        val iv = Base64.decode(payload.getString("iv"), Base64.NO_WRAP)
        val ciphertext = Base64.decode(payload.getString("data"), Base64.NO_WRAP)

        val secretKey = getSecretKey()
        val cipher = Cipher.getInstance(CIPHER_TRANSFORMATION)
        val spec = GCMParameterSpec(GCM_TAG_LENGTH, iv)
        cipher.init(Cipher.DECRYPT_MODE, secretKey, spec)
        val decryptedBytes = cipher.doFinal(ciphertext)
        return String(decryptedBytes, Charsets.UTF_8)
    }

    /**
     * Persists an encrypted key-value pair to the private app storage vault.
     */
    @Synchronized
    fun storeSecret(key: String, secretValue: String) {
        val vaultFile = File(context.filesDir, VAULT_FILE_NAME)
        val vaultJson = if (vaultFile.exists()) {
            try {
                JSONObject(vaultFile.readText(Charsets.UTF_8))
            } catch (_: Exception) {
                JSONObject()
            }
        } else {
            JSONObject()
        }

        val encryptedVal = encrypt(secretValue)
        vaultJson.put(key, encryptedVal)
        vaultFile.writeText(vaultJson.toString(), Charsets.UTF_8)
    }

    /**
     * Reads and decrypts a secret from the private app storage vault.
     */
    @Synchronized
    fun getSecret(key: String): String? {
        val vaultFile = File(context.filesDir, VAULT_FILE_NAME)
        if (!vaultFile.exists()) return null
        return try {
            val vaultJson = JSONObject(vaultFile.readText(Charsets.UTF_8))
            if (!vaultJson.has(key)) return null
            val encryptedVal = vaultJson.getString(key)
            decrypt(encryptedVal)
        } catch (e: Exception) {
            Log.w(TAG, "Failed to read secret [$key] from vault: ${e.message}")
            null
        }
    }

    /**
     * Removes a secret from the vault.
     */
    @Synchronized
    fun removeSecret(key: String) {
        val vaultFile = File(context.filesDir, VAULT_FILE_NAME)
        if (!vaultFile.exists()) return
        try {
            val vaultJson = JSONObject(vaultFile.readText(Charsets.UTF_8))
            vaultJson.remove(key)
            vaultFile.writeText(vaultJson.toString(), Charsets.UTF_8)
        } catch (_: Exception) {}
    }

    /**
     * Wipes the entire vault and deletes the KeyStore master key (Revocation).
     */
    @Synchronized
    fun wipeAllAndRevoke() {
        val vaultFile = File(context.filesDir, VAULT_FILE_NAME)
        if (vaultFile.exists()) {
            vaultFile.delete()
        }
        try {
            if (isAndroidKeyStoreAvailable) {
                val keyStore = KeyStore.getInstance(ANDROID_KEYSTORE)
                keyStore.load(null)
                if (keyStore.containsAlias(MASTER_KEY_ALIAS)) {
                    keyStore.deleteEntry(MASTER_KEY_ALIAS)
                }
            }
            testFallbackKey = null
            Log.i(TAG, "KeyStore master key and encrypted vault wiped clean.")
        } catch (e: Exception) {
            Log.e(TAG, "Error wiping KeyStore master key: ${e.message}")
        }
    }
}
