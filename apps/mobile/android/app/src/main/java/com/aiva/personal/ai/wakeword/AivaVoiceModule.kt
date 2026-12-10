package com.aiva.personal.ai.wakeword

import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.CalendarContract
import android.provider.ContactsContract
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.telephony.SmsManager
import android.util.Log
import androidx.core.content.ContextCompat
import com.aiva.personal.ai.BuildConfig
import com.facebook.react.bridge.Arguments
import com.facebook.react.bridge.Promise
import com.facebook.react.bridge.ReactApplicationContext
import com.facebook.react.bridge.ReactContextBaseJavaModule
import com.facebook.react.bridge.ReactMethod
import com.facebook.react.modules.core.DeviceEventManagerModule
import java.net.URLEncoder
import java.util.Locale
import android.media.AudioDeviceInfo
import android.media.AudioDeviceCallback
import android.location.LocationManager
import android.location.Geocoder
import android.media.MediaPlayer
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import org.json.JSONObject
import java.util.concurrent.Executors
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import java.io.ByteArrayOutputStream

/**
 * AivaVoiceModule
 *
 * Full Native Android Voice Pipeline:
 * - Real-time STT using native SpeechRecognizer with clean recreate/destroy per session
 * - Native TTS playback with natural voice synthesis and utterance progression
 * - Acoustic settling window (400ms) ensuring zero mic feedback loop after TTS completion
 * - Clean main-thread lifecycle releasing all audio handles and preventing multi-turn drops
 * - Instant barge-in interruption: stops TTS and captures new speech on the fly
 * - Safe microphone resource coordination with AivaWakeWordForegroundService
 */
class AivaVoiceModule(private val reactContext: ReactApplicationContext) :
    ReactContextBaseJavaModule(reactContext), TextToSpeech.OnInitListener {

    companion object {
        private const val TAG = "AivaVoiceModule"
        const val MODULE_NAME = "AivaVoiceModule"
        private const val ACOUSTIC_SETTLING_DELAY_MS = 600L
        /** utteranceId suffix marking a non-final sentence chunk: keep the speaking session open after it. */
        private const val CHUNK_MORE_SUFFIX = "#more"
        private const val CLOUD_AUDIO_PREFIX = "aiva_cloud_"
        private const val CLOUD_AUDIO_STALE_MS = 10 * 60 * 1000L
        const val ACTION_VOICE_COMMAND = "com.aiva.action.VOICE_COMMAND"
    }

    override fun getName(): String = MODULE_NAME

    private val mainHandler = Handler(Looper.getMainLooper())
    private var speechRecognizer: SpeechRecognizer? = null
    private var tts: TextToSpeech? = null
    private var isTtsInitialized = false
    private var isListening = false
    private var isSpeaking = false
    private var lastTtsEndTime: Long = 0L
    private var voiceCommandReceiver: BroadcastReceiver? = null
    private var mediaPlayer: MediaPlayer? = null
    /** Promise of the clip currently in playAudioFileInternal; settled (false) if playback is stopped early. */
    private var pendingPlaybackPromise: Promise? = null
    private var currentPlaybackFile: File? = null
    /** Bumped by stopSpeaking/bargeIn so audio still being fetched is discarded instead of played. */
    @Volatile
    private var playbackGeneration = 0
    private val ttsExecutor = Executors.newSingleThreadExecutor()
    private val sttExecutor = Executors.newSingleThreadExecutor()
    private var hybridAudioRecord: AudioRecord? = null
    private var hybridRecordingThread: Thread? = null
    @Volatile
    private var isHybridRecording = false
    @Volatile
    private var isSessionActive = false

    private val audioManager: AudioManager? by lazy {
        reactContext.getSystemService(Context.AUDIO_SERVICE) as? AudioManager
    }
    private var audioFocusRequest: AudioFocusRequest? = null

    private fun requestTransientAudioFocus() {
        try {
            audioManager?.let { am ->
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    val playbackAttributes = AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANCE_ACCESSIBILITY)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                    val focusReq = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
                        .setAudioAttributes(playbackAttributes)
                        .setAcceptsDelayedFocusGain(false)
                        .setOnAudioFocusChangeListener { /* no-op */ }
                        .build()
                    audioFocusRequest = focusReq
                    am.requestAudioFocus(focusReq)
                } else {
                    @Suppress("DEPRECATION")
                    am.requestAudioFocus(null, AudioManager.STREAM_MUSIC, AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "requestTransientAudioFocus error: ${e.message}")
        }
    }

    private fun abandonAudioFocusInternal() {
        try {
            audioManager?.let { am ->
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    audioFocusRequest?.let { req ->
                        am.abandonAudioFocusRequest(req)
                        audioFocusRequest = null
                    }
                } else {
                    @Suppress("DEPRECATION")
                    am.abandonAudioFocus(null)
                }
            }
        } catch (e: Exception) {
            Log.w(TAG, "abandonAudioFocusInternal error: ${e.message}")
        }
    }

    init {
        mainHandler.post {
            try {
                tts = TextToSpeech(reactContext, this)
            } catch (e: Exception) {
                Log.e(TAG, "Failed to instantiate TextToSpeech: ${e.message}")
            }
        }
        registerVoiceCommandReceiver()
    }

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) {
            var result = tts?.setLanguage(Locale("en", "IN"))
            if (result == TextToSpeech.LANG_MISSING_DATA || result == TextToSpeech.LANG_NOT_SUPPORTED) {
                result = tts?.setLanguage(Locale.US)
                if (result == TextToSpeech.LANG_MISSING_DATA || result == TextToSpeech.LANG_NOT_SUPPORTED) {
                    result = tts?.setLanguage(Locale.getDefault())
                }
            }
            isTtsInitialized = true
            tts?.setPitch(0.98f)
            tts?.setSpeechRate(1.02f)

            // Select natural bold female voice if provided by the device engine (e.g. Google TTS)
            try {
                val voices = tts?.voices
                val femaleVoice = voices?.firstOrNull { voice ->
                    val name = voice.name.lowercase()
                    name.contains("en-in-x-ahf") ||
                    name.contains("en-us-x-sfg") ||
                    name.contains("en-us-x-tpf") ||
                    (voice.locale.language == "en" && (name.contains("female") || voice.features?.contains("female") == true))
                } ?: voices?.firstOrNull { voice ->
                    voice.name.contains("female", ignoreCase = true) || voice.features?.contains("female") == true
                }
                if (femaleVoice != null) {
                    tts?.voice = femaleVoice
                    Log.i(TAG, "Selected natural bold female TTS voice: ${femaleVoice.name}")
                }
            } catch (e: Exception) {
                Log.w(TAG, "Could not query or set female voice: ${e.message}")
            }

            setupTtsProgressListener()
            Log.i(TAG, "Android TextToSpeech engine initialized successfully")
        } else {
            Log.e(TAG, "TextToSpeech initialization failed with status: $status")
        }
    }

    private fun setupTtsProgressListener() {
        tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) {
                isSpeaking = true
                requestTransientAudioFocus()
                pauseWakeWordService()
                try {
                    AivaWakeWordForegroundService.resetDetectionDebounce()
                } catch (_: Exception) {}
                val params = Arguments.createMap().apply {
                    putString("utteranceId", utteranceId ?: "")
                }
                sendEvent("onTtsStart", params)
            }

            override fun onDone(utteranceId: String?) {
                isSpeaking = false
                abandonAudioFocusInternal()
                lastTtsEndTime = SystemClock.uptimeMillis()
                Log.i(TAG, "TTS onDone($utteranceId): applying 400ms acoustic settling window")

                // Mandatory 400ms acoustic settling delay before emitting onTtsDone and resuming wake word
                mainHandler.postDelayed({
                    resumeWakeWordService()
                    val params = Arguments.createMap().apply {
                        putString("utteranceId", utteranceId ?: "")
                    }
                    sendEvent("onTtsDone", params)
                }, ACOUSTIC_SETTLING_DELAY_MS)
            }

            @Deprecated("Deprecated in Java")
            override fun onError(utteranceId: String?) {
                isSpeaking = false
                abandonAudioFocusInternal()
                lastTtsEndTime = SystemClock.uptimeMillis()
                mainHandler.postDelayed({
                    resumeWakeWordService()
                    val params = Arguments.createMap().apply {
                        putString("utteranceId", utteranceId ?: "")
                        putString("error", "TTS synthesis playback error")
                    }
                    sendEvent("onTtsError", params)
                }, ACOUSTIC_SETTLING_DELAY_MS)
            }

            override fun onError(utteranceId: String?, errorCode: Int) {
                isSpeaking = false
                abandonAudioFocusInternal()
                lastTtsEndTime = SystemClock.uptimeMillis()
                mainHandler.postDelayed({
                    resumeWakeWordService()
                    val params = Arguments.createMap().apply {
                        putString("utteranceId", utteranceId ?: "")
                        putInt("errorCode", errorCode)
                        putString("error", "TTS playback failed with code $errorCode")
                    }
                    sendEvent("onTtsError", params)
                }, ACOUSTIC_SETTLING_DELAY_MS)
            }
        })
    }

    private fun sendEvent(eventName: String, params: Any?) {
        if (reactContext.hasActiveReactInstance()) {
            reactContext
                .getJSModule(DeviceEventManagerModule.RCTDeviceEventEmitter::class.java)
                .emit(eventName, params)
        }
    }

    private fun pauseWakeWordService() {
        try {
            AivaWakeWordForegroundService.pauseListening()
        } catch (e: Exception) {
            Log.w(TAG, "Could not pause wake word service: ${e.message}")
        }
    }

    private fun resumeWakeWordService() {
        if (isSessionActive) {
            Log.i(TAG, "resumeWakeWordService suppressed: conversation session is active")
            return
        }
        try {
            AivaWakeWordForegroundService.resumeListening()
        } catch (e: Exception) {
            Log.w(TAG, "Could not resume wake word service: ${e.message}")
        }
    }

    @ReactMethod
    fun setSessionActive(active: Boolean, promise: Promise? = null) {
        mainHandler.post {
            Log.i(TAG, "setSessionActive: $active (previous=$isSessionActive)")
            isSessionActive = active
            if (active) {
                pauseWakeWordService()
            } else {
                if (!isListening && !isSpeaking) {
                    resumeWakeWordService()
                }
            }
            promise?.resolve(true)
        }
    }

    @ReactMethod
    fun pauseWakeWord(promise: Promise? = null) {
        mainHandler.post {
            pauseWakeWordService()
            promise?.resolve(true)
        }
    }

    @ReactMethod
    fun resumeWakeWord(promise: Promise? = null) {
        mainHandler.post {
            if (!isSessionActive) {
                resumeWakeWordService()
            }
            promise?.resolve(true)
        }
    }

    private fun releaseSpeechRecognizer(onReleased: (() -> Unit)? = null) {
        mainHandler.post {
            isHybridRecording = false
            try {
                hybridAudioRecord?.stop()
                hybridAudioRecord?.release()
            } catch (_: Exception) {}
            hybridAudioRecord = null
            hybridRecordingThread = null

            try {
                speechRecognizer?.cancel()
                speechRecognizer?.destroy()
            } catch (e: Exception) {
                Log.w(TAG, "Error destroying speechRecognizer: ${e.message}")
            }
            speechRecognizer = null
            isListening = false
            abandonAudioFocusInternal()

            // Delay resuming wake-word service by 200ms to allow Android Audio HAL
            // to completely release the microphone resource before AudioRecord binds.
            mainHandler.postDelayed({
                resumeWakeWordService()
                onReleased?.invoke()
            }, 200L)
        }
    }

    @ReactMethod
    fun startListening(language: String?, promise: Promise) {
        val hasPermission = ContextCompat.checkSelfPermission(
            reactContext,
            android.Manifest.permission.RECORD_AUDIO
        ) == PackageManager.PERMISSION_GRANTED

        if (!hasPermission) {
            promise.reject("PERMISSION_DENIED", "Microphone permission RECORD_AUDIO is required")
            return
        }

        mainHandler.post {
            try {
                pauseWakeWordService()
                var delayMs = 0L

                // If TTS is currently speaking, halt playback cleanly to release audio focus
                if (isSpeaking || (tts != null && tts!!.isSpeaking)) {
                    Log.i(TAG, "startListening called while TTS is speaking: stopping TTS and waiting 400ms settling delay")
                    tts?.stop()
                    isSpeaking = false
                    lastTtsEndTime = SystemClock.uptimeMillis()
                    sendEvent("onInterrupted", Arguments.createMap().apply {
                        putString("reason", "speech_detected_during_tts")
                    })
                    delayMs = ACOUSTIC_SETTLING_DELAY_MS
                } else {
                    val timeSinceTts = SystemClock.uptimeMillis() - lastTtsEndTime
                    if (timeSinceTts < ACOUSTIC_SETTLING_DELAY_MS) {
                        delayMs = ACOUSTIC_SETTLING_DELAY_MS - timeSinceTts
                        Log.i(TAG, "startListening called within settling window: delaying start by ${delayMs}ms")
                    }
                }

                mainHandler.postDelayed({
                    executeStartListening(language, promise)
                }, delayMs)

            } catch (e: Exception) {
                isListening = false
                resumeWakeWordService()
                promise.reject("START_ERROR", "Failed to prepare speech recognition: ${e.message}")
            }
        }
    }

    private fun executeStartListening(language: String?, promise: Promise) {
        try {
            pauseWakeWordService()

            // Ensure previous resources are released cleanly
            isHybridRecording = false
            try {
                hybridAudioRecord?.stop()
                hybridAudioRecord?.release()
            } catch (_: Exception) {}
            hybridAudioRecord = null
            hybridRecordingThread = null

            try {
                speechRecognizer?.cancel()
                speechRecognizer?.destroy()
            } catch (e: Exception) {
                Log.w(TAG, "Error destroying prior speechRecognizer: ${e.message}")
            }
            speechRecognizer = null

            // 1. Primary Route: Direct High-Fidelity AudioRecord + PC-B Whisper STT
            val started = startHybridAudioCapture(promise)
            if (!started) {
                Log.w(TAG, "[Hybrid STT] AudioRecord init failed, falling back to native SpeechRecognizer")
                executeFallbackSpeechRecognizer(language, promise)
            }
        } catch (e: Exception) {
            isListening = false
            abandonAudioFocusInternal()
            resumeWakeWordService()
            promise.reject("START_ERROR", "Failed to start speech recognition: ${e.message}")
        }
    }

    private fun startHybridAudioCapture(promise: Promise?): Boolean {
        try {
            val sampleRate = 16000
            val channelConfig = AudioFormat.CHANNEL_IN_MONO
            val audioFormat = AudioFormat.ENCODING_PCM_16BIT
            val minBufSize = AudioRecord.getMinBufferSize(sampleRate, channelConfig, audioFormat)
            if (minBufSize <= 0) return false

            val recordBufSize = maxOf(minBufSize * 2, 4096)
            var record: AudioRecord? = null

            val sources = intArrayOf(
                MediaRecorder.AudioSource.VOICE_RECOGNITION,
                MediaRecorder.AudioSource.MIC
            )
            for (source in sources) {
                try {
                    val r = AudioRecord(source, sampleRate, channelConfig, audioFormat, recordBufSize)
                    if (r.state == AudioRecord.STATE_INITIALIZED) {
                        record = r
                        break
                    } else {
                        r.release()
                    }
                } catch (_: Exception) {}
            }

            if (record == null) return false

            hybridAudioRecord = record
            isHybridRecording = true
            isListening = true

            record.startRecording()
            Log.i(TAG, "[Hybrid STT] AudioRecord capture active (16kHz mono PCM). Listening begins.")
            sendEvent("onSpeechReady", Arguments.createMap())
            promise?.resolve(true)

            hybridRecordingThread = Thread({
                val buffer = ShortArray(640) // 40ms frame at 16kHz
                val byteBuffer = ByteArrayOutputStream()
                val startTime = SystemClock.uptimeMillis()
                var hasSpeechStarted = false
                var lastSpeechTime = startTime
                val speechEnergyThreshold = 0.025
                val silenceTimeoutMs = 1200L
                val maxTurnDurationMs = 12000L
                val maxInitialSilenceMs = 5500L

                while (isHybridRecording && record.recordingState == AudioRecord.RECORDSTATE_RECORDING) {
                    val readSamples = record.read(buffer, 0, buffer.size)
                    if (readSamples > 0) {
                        for (i in 0 until readSamples) {
                            val s = buffer[i].toInt()
                            byteBuffer.write(s and 0xFF)
                            byteBuffer.write((s shr 8) and 0xFF)
                        }

                        var sum = 0.0
                        for (i in 0 until readSamples) {
                            sum += buffer[i] * buffer[i]
                        }
                        val rms = Math.sqrt(sum / readSamples)
                        val normLevel = (rms / 32768.0).coerceIn(0.0, 1.0)

                        val rmsParams = Arguments.createMap().apply {
                            putDouble("audioLevel", normLevel)
                        }
                        sendEvent("onSpeechRms", rmsParams)

                        val now = SystemClock.uptimeMillis()

                        if (normLevel > speechEnergyThreshold) {
                            if (!hasSpeechStarted) {
                                hasSpeechStarted = true
                                Log.i(TAG, "[Hybrid STT] Speech energy detected (RMS: $normLevel)")
                                sendEvent("onSpeechStart", Arguments.createMap())
                            }
                            lastSpeechTime = now
                        }

                        if (hasSpeechStarted && (now - lastSpeechTime > silenceTimeoutMs)) {
                            Log.i(TAG, "[Hybrid STT] End of speech silence window detected (${now - lastSpeechTime}ms)")
                            break
                        }

                        if (now - startTime > maxTurnDurationMs) {
                            Log.i(TAG, "[Hybrid STT] Max turn duration reached (${now - startTime}ms)")
                            break
                        }

                        if (!hasSpeechStarted && (now - startTime > maxInitialSilenceMs)) {
                            Log.i(TAG, "[Hybrid STT] Initial silence timeout reached (${now - startTime}ms)")
                            break
                        }
                    } else if (readSamples < 0) {
                        Log.w(TAG, "[Hybrid STT] AudioRecord read error: $readSamples")
                        break
                    }
                }

                try {
                    record.stop()
                    record.release()
                } catch (_: Exception) {}
                hybridAudioRecord = null
                isHybridRecording = false
                isListening = false

                sendEvent("onSpeechEnd", Arguments.createMap())

                val pcmData = byteBuffer.toByteArray()
                Log.i(TAG, "[Hybrid STT] Audio capture concluded: ${pcmData.size} bytes (${pcmData.size / 32000.0}s, speechDetected=$hasSpeechStarted)")

                if (!hasSpeechStarted || pcmData.size < 4800) {
                    Log.i(TAG, "[Hybrid STT] No speech detected during turn, emitting silence turn")
                    val errParams = Arguments.createMap().apply {
                        putInt("errorCode", 7)
                        putString("errorMessage", "No speech recognized")
                    }
                    sendEvent("onSpeechError", errParams)
                    releaseSpeechRecognizer()
                    return@Thread
                }

                dispatchAudioToPcbWhisper(pcmData)
            }, "AivaHybridAudioCapture")

            hybridRecordingThread?.priority = Thread.MAX_PRIORITY
            hybridRecordingThread?.start()
            return true
        } catch (e: Exception) {
            Log.e(TAG, "[Hybrid STT] Error starting AudioRecord capture: ${e.message}")
            return false
        }
    }

    private fun dispatchAudioToPcbWhisper(pcmData: ByteArray) {
        sttExecutor.execute {
            var transcribedText = ""
            var success = false
            val pcbUrl = "http://10.16.177.59:5050/api/stt"

            try {
                val url = URL(pcbUrl)
                val conn = url.openConnection() as HttpURLConnection
                conn.requestMethod = "POST"
                conn.connectTimeout = 2000
                conn.readTimeout = 4000
                conn.doOutput = true
                conn.setRequestProperty("Content-Type", "audio/pcm")
                conn.setRequestProperty("Content-Length", pcmData.size.toString())

                conn.outputStream.use { os ->
                    os.write(pcmData)
                    os.flush()
                }

                val responseCode = conn.responseCode
                if (responseCode == 200) {
                    val respText = conn.inputStream.bufferedReader().use { it.readText() }
                    val json = JSONObject(respText)
                    if (json.optBoolean("success", false)) {
                        transcribedText = json.optString("text", "").trim()
                        val latency = json.optInt("latencyMs", 0)
                        Log.i(TAG, "[Hybrid STT SUCCESS] PC-B Whisper transcribed: '$transcribedText' in ${latency}ms")
                        success = true
                    }
                } else {
                    Log.w(TAG, "[Hybrid STT] PC-B returned HTTP $responseCode")
                }
            } catch (e: Exception) {
                Log.w(TAG, "[Hybrid STT] PC-B Whisper dispatch failed: ${e.message}")
            }

            mainHandler.post {
                if (success && transcribedText.isNotBlank()) {
                    val matchesArray = Arguments.createArray().apply {
                        pushString(transcribedText)
                    }
                    val resultsMapPlural = Arguments.createMap().apply {
                        putArray("value", matchesArray)
                        putString("text", transcribedText)
                        putBoolean("isFinal", true)
                    }
                    val resultsMapSingular = Arguments.createMap().apply {
                        putString("text", transcribedText)
                        putBoolean("isFinal", true)
                    }
                    sendEvent("onSpeechResults", resultsMapPlural)
                    sendEvent("onSpeechResult", resultsMapSingular)
                } else if (success && transcribedText.isBlank()) {
                    val errParams = Arguments.createMap().apply {
                        putInt("errorCode", 7)
                        putString("errorMessage", "No speech recognized")
                    }
                    sendEvent("onSpeechError", errParams)
                } else {
                    Log.i(TAG, "[Hybrid STT] PC-B unreachable, attempting native SpeechRecognizer fallback...")
                    executeFallbackSpeechRecognizer("en-US", null)
                }
                releaseSpeechRecognizer()
            }
        }
    }

    private fun executeFallbackSpeechRecognizer(language: String?, promise: Promise?) {
        mainHandler.post {
            try {
                if (!SpeechRecognizer.isRecognitionAvailable(reactContext)) {
                    val errParams = Arguments.createMap().apply {
                        putInt("errorCode", SpeechRecognizer.ERROR_CLIENT)
                        putString("errorMessage", "Recognition service unavailable")
                    }
                    sendEvent("onSpeechError", errParams)
                    promise?.reject("UNAVAILABLE", "Android SpeechRecognizer is not available")
                    return@post
                }

                speechRecognizer = SpeechRecognizer.createSpeechRecognizer(reactContext)
                speechRecognizer?.setRecognitionListener(object : RecognitionListener {
                    override fun onReadyForSpeech(params: Bundle?) {
                        isListening = true
                        Log.i(TAG, "Fallback SpeechRecognizer: onReadyForSpeech")
                        sendEvent("onSpeechReady", Arguments.createMap())
                    }

                    override fun onBeginningOfSpeech() {
                        Log.i(TAG, "Fallback SpeechRecognizer: onBeginningOfSpeech")
                        sendEvent("onSpeechStart", Arguments.createMap())
                    }

                    override fun onRmsChanged(rmsdB: Float) {
                        val normalized = ((rmsdB + 2.0f) / 12.0f).coerceIn(0.0f, 1.0f)
                        val params = Arguments.createMap().apply {
                            putDouble("audioLevel", normalized.toDouble())
                        }
                        sendEvent("onSpeechRms", params)
                    }

                    override fun onBufferReceived(buffer: ByteArray?) {}

                    override fun onEndOfSpeech() {
                        isListening = false
                        Log.i(TAG, "Fallback SpeechRecognizer: onEndOfSpeech")
                        sendEvent("onSpeechEnd", Arguments.createMap())
                    }

                    override fun onError(error: Int) {
                        isListening = false
                        val errorMsg = when (error) {
                            SpeechRecognizer.ERROR_AUDIO -> "Audio recording error"
                            SpeechRecognizer.ERROR_CLIENT -> "Client error"
                            SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "Insufficient permissions"
                            SpeechRecognizer.ERROR_NETWORK -> "Network error"
                            SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> "Network timeout"
                            SpeechRecognizer.ERROR_NO_MATCH -> "No speech recognized"
                            SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> "Recognition service busy"
                            SpeechRecognizer.ERROR_SERVER -> "Server error"
                            SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "No speech input timeout"
                            else -> "Speech recognition error ($error)"
                        }
                        Log.w(TAG, "Fallback SpeechRecognizer onError: code=$error ($errorMsg)")
                        val params = Arguments.createMap().apply {
                            putInt("errorCode", error)
                            putString("errorMessage", errorMsg)
                        }
                        sendEvent("onSpeechError", params)
                        sendEvent("onSpeechEnd", Arguments.createMap())
                        releaseSpeechRecognizer()
                    }

                    override fun onResults(results: Bundle?) {
                        isListening = false
                        val matches = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                        val text = matches?.firstOrNull() ?: ""
                        Log.i(TAG, "Fallback SpeechRecognizer final transcript: '$text'")

                        val matchesArrayPlural = Arguments.createArray()
                        matches?.forEach { matchesArrayPlural.pushString(it) }
                        val resultsMapPlural = Arguments.createMap().apply {
                            putArray("value", matchesArrayPlural)
                            putString("text", text)
                            putBoolean("isFinal", true)
                        }
                        val resultsMapSingular = Arguments.createMap().apply {
                            putString("text", text)
                            putBoolean("isFinal", true)
                        }
                        sendEvent("onSpeechResults", resultsMapPlural)
                        sendEvent("onSpeechResult", resultsMapSingular)
                        sendEvent("onSpeechEnd", Arguments.createMap())
                        releaseSpeechRecognizer()
                    }

                    override fun onPartialResults(partialResults: Bundle?) {
                        val matches = partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                        val text = matches?.firstOrNull() ?: ""
                        if (text.isNotEmpty()) {
                            val matchesArrayPlural = Arguments.createArray()
                            matches?.forEach { matchesArrayPlural.pushString(it) }
                            val partialMapPlural = Arguments.createMap().apply {
                                putArray("value", matchesArrayPlural)
                                putString("text", text)
                            }
                            sendEvent("onSpeechPartialResults", partialMapPlural)

                            val partialMapSingular = Arguments.createMap().apply {
                                putString("text", text)
                            }
                            sendEvent("onSpeechPartialResult", partialMapSingular)
                        }
                    }

                    override fun onEvent(eventType: Int, params: Bundle?) {}
                })

                val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                    putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, reactContext.packageName)
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE, language ?: "en-US")
                    putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                    putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3)
                }

                speechRecognizer?.startListening(intent)
                promise?.resolve(true)
            } catch (e: Exception) {
                Log.e(TAG, "Fallback SpeechRecognizer failed: ${e.message}")
                promise?.reject("FALLBACK_ERROR", e.message)
            }
        }
    }

    @ReactMethod
    fun stopListening(promise: Promise) {
        releaseSpeechRecognizer {
            promise.resolve(true)
        }
    }

    @ReactMethod
    fun cancelListening(promise: Promise) {
        releaseSpeechRecognizer {
            promise.resolve(true)
        }
    }

    private fun stopCurrentPlayback() {
        try {
            mediaPlayer?.let { mp ->
                if (mp.isPlaying) {
                    mp.stop()
                }
                mp.reset()
                mp.release()
            }
        } catch (e: Exception) {
            Log.w(TAG, "stopCurrentPlayback error: ${e.message}")
        } finally {
            mediaPlayer = null
        }
        // A clip stopped before completion never fires its completion listener: settle its promise
        // so JS awaiting speakNeural/speakCloud (and chunked playback) does not hang forever.
        pendingPlaybackPromise?.let { p ->
            pendingPlaybackPromise = null
            try { p.resolve(false) } catch (_: Exception) {}
        }
        currentPlaybackFile?.let { f ->
            currentPlaybackFile = null
            try { f.delete() } catch (_: Exception) {}
        }
        try {
            tts?.stop()
        } catch (_: Exception) {}
        isSpeaking = false
        abandonAudioFocusInternal()
    }

    private fun extractWavEnvelope(audioFile: File, frameMs: Int = 20): com.facebook.react.bridge.WritableArray {
        val result = Arguments.createArray()
        try {
            val bytes = audioFile.readBytes()
            if (bytes.size <= 44) return result
            val dataBytes = bytes.size - 44
            val numSamples = dataBytes / 2
            val sampleRate = 24000
            val samplesPerFrame = (sampleRate * frameMs) / 1000 // 480
            val numFrames = numSamples / samplesPerFrame

            var offset = 44
            for (f in 0 until numFrames) {
                var sumSquares = 0.0
                for (i in 0 until samplesPerFrame) {
                    if (offset + 1 >= bytes.size) break
                    val low = bytes[offset].toInt() and 0xFF
                    val high = bytes[offset + 1].toInt()
                    val sample = (high shl 8) or low
                    sumSquares += (sample.toDouble() * sample.toDouble())
                    offset += 2
                }
                val rms = Math.sqrt(sumSquares / samplesPerFrame) / 32768.0
                val level = Math.min(1.0, rms * 4.5)
                result.pushDouble(level)
            }
        } catch (e: Exception) {
            Log.w(TAG, "extractWavEnvelope error: ${e.message}")
        }
        return result
    }

    private fun playAudioFileInternal(
        audioFile: File,
        utteranceId: String,
        promise: Promise,
        engine: String = "KOKORO_NEURAL",
        voiceName: String = "af_bella",
    ) {
        // Resolves only after playback has really ended (completion listener + settling delay),
        // or with false when stopped early (see stopCurrentPlayback).
        val isIntermediateChunk = utteranceId.endsWith(CHUNK_MORE_SUFFIX)
        try {
            stopCurrentPlayback()
            pendingPlaybackPromise = promise
            currentPlaybackFile = audioFile
            val mp = MediaPlayer().apply {
                setAudioAttributes(
                    AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ASSISTANCE_ACCESSIBILITY)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                        .build()
                )
                setDataSource(audioFile.absolutePath)
                setOnPreparedListener { player ->
                    val envelope = extractWavEnvelope(audioFile, 20)
                    requestTransientAudioFocus()
                    pauseWakeWordService()
                    isSpeaking = true
                    player.start()
                    val params = Arguments.createMap().apply {
                        putString("utteranceId", utteranceId)
                        putString("engine", engine)
                        putString("voice", voiceName)
                        putInt("durationMs", player.duration)
                        putArray("envelope", envelope)
                    }
                    sendEvent("onTtsStart", params)
                }
                setOnCompletionListener { player ->
                    if (pendingPlaybackPromise === promise) pendingPlaybackPromise = null
                    if (currentPlaybackFile === audioFile) currentPlaybackFile = null
                    player.reset()
                    player.release()
                    mediaPlayer = null
                    try { audioFile.delete() } catch (_: Exception) {}

                    if (isIntermediateChunk) {
                        // More sentences follow: keep audio focus, keep wake word paused, no settling
                        // delay, and do not emit onTtsDone (JS stays SPEAKING until the last chunk).
                        val params = Arguments.createMap().apply {
                            putString("utteranceId", utteranceId)
                            putString("engine", engine)
                        }
                        sendEvent("onTtsChunkDone", params)
                        promise.resolve(true)
                        return@setOnCompletionListener
                    }

                    isSpeaking = false
                    abandonAudioFocusInternal()
                    mainHandler.postDelayed({
                        if (!isListening) {
                            resumeWakeWordService()
                        }
                        val params = Arguments.createMap().apply {
                            putString("utteranceId", utteranceId)
                            putString("engine", engine)
                        }
                        sendEvent("onTtsDone", params)
                        promise.resolve(true)
                    }, ACOUSTIC_SETTLING_DELAY_MS)
                }
                setOnErrorListener { player, what, extra ->
                    if (pendingPlaybackPromise === promise) pendingPlaybackPromise = null
                    if (currentPlaybackFile === audioFile) currentPlaybackFile = null
                    isSpeaking = false
                    abandonAudioFocusInternal()
                    player.reset()
                    player.release()
                    mediaPlayer = null
                    try { audioFile.delete() } catch (_: Exception) {}
                    resumeWakeWordService()
                    val params = Arguments.createMap().apply {
                        putString("utteranceId", utteranceId)
                        putString("error", "MediaPlayer error: what=$what extra=$extra")
                    }
                    sendEvent("onTtsError", params)
                    promise.reject("PLAYBACK_ERROR", "MediaPlayer error: what=$what extra=$extra")
                    true
                }
            }
            mediaPlayer = mp
            mp.prepareAsync()
        } catch (e: Exception) {
            Log.e(TAG, "playAudioFileInternal error: ${e.message}")
            if (pendingPlaybackPromise === promise) pendingPlaybackPromise = null
            if (currentPlaybackFile === audioFile) currentPlaybackFile = null
            try { audioFile.delete() } catch (_: Exception) {}
            promise.reject("PLAYBACK_INIT_FAILED", e.message ?: "Failed to initialize playback")
        }
    }

    @ReactMethod
    fun speakNeural(text: String, kokoroUrl: String, voice: String, speed: Float, utteranceId: String, promise: Promise) {
        val clean = text.trim()
        if (clean.isEmpty()) {
            promise.resolve(true)
            return
        }

        stopCurrentPlayback()
        val generation = playbackGeneration

        ttsExecutor.execute {
            var tempFile: File? = null
            try {
                val synthEndpoint = if (kokoroUrl.endsWith("/")) "${kokoroUrl}synthesize" else "$kokoroUrl/synthesize"
                val url = URL(synthEndpoint)
                val conn = url.openConnection() as HttpURLConnection
                conn.requestMethod = "POST"
                conn.setRequestProperty("Content-Type", "application/json")
                conn.setRequestProperty("Accept", "audio/wav")
                conn.connectTimeout = 3500
                conn.readTimeout = 12000
                conn.doOutput = true

                val jsonPayload = JSONObject().apply {
                    put("text", clean)
                    put("voice", if (voice.isNotEmpty()) voice else "af_bella")
                    put("speed", if (speed > 0f) speed else 1.05f)
                }

                val payloadBytes = jsonPayload.toString().toByteArray(Charsets.UTF_8)
                conn.setFixedLengthStreamingMode(payloadBytes.size)
                conn.setRequestProperty("Content-Length", payloadBytes.size.toString())

                conn.outputStream.use { os ->
                    os.write(payloadBytes)
                    os.flush()
                }

                val responseCode = conn.responseCode
                if (responseCode != 200) {
                    val err = conn.errorStream?.bufferedReader()?.use { it.readText() } ?: "HTTP $responseCode"
                    mainHandler.post {
                        promise.reject("NEURAL_HTTP_ERROR", "Kokoro returned HTTP $responseCode: $err")
                    }
                    return@execute
                }

                tempFile = File.createTempFile("aiva_neural_", ".wav", reactContext.cacheDir)
                conn.inputStream.use { input ->
                    FileOutputStream(tempFile).use { output ->
                        input.copyTo(output)
                    }
                }

                val audioFile = tempFile
                mainHandler.post {
                    if (generation != playbackGeneration) {
                        // Stopped / barged-in while synthesising: drop the audio.
                        try { audioFile.delete() } catch (_: Exception) {}
                        promise.resolve(false)
                    } else {
                        playAudioFileInternal(audioFile, utteranceId, promise)
                    }
                }
            } catch (e: Exception) {
                Log.w(TAG, "Neural TTS fetch failed: ${e.message}")
                tempFile?.delete()
                mainHandler.post {
                    promise.reject("NEURAL_FETCH_FAILED", e.message ?: "Failed to fetch neural audio")
                }
            }
        }
    }

    // ── Cloud TTS (AIVA backend POST /voice/speak → Gemini TTS) ────────────────────────────────
    // Natural voice when PC-B (Kokoro) is unreachable, e.g. away from home.

    private class CloudTtsException(val code: String, message: String) : Exception(message)

    private fun cloudSpeakEndpoint(url: String): String {
        val trimmed = url.trimEnd('/')
        return if (trimmed.endsWith("/voice/speak")) trimmed else "$trimmed/voice/speak"
    }

    private fun purgeStaleCloudAudio() {
        try {
            val now = System.currentTimeMillis()
            reactContext.cacheDir.listFiles()?.forEach { f ->
                if (f.name.startsWith(CLOUD_AUDIO_PREFIX) && now - f.lastModified() > CLOUD_AUDIO_STALE_MS) {
                    f.delete()
                }
            }
        } catch (_: Exception) {}
    }

    /** Blocking: call from ttsExecutor. Returns a WAV file in cacheDir or throws CloudTtsException. */
    private fun fetchCloudWav(text: String, url: String, bearer: String, deviceId: String): File {
        purgeStaleCloudAudio()
        var conn: HttpURLConnection? = null
        var tempFile: File? = null
        try {
            conn = URL(cloudSpeakEndpoint(url)).openConnection() as HttpURLConnection
            conn.requestMethod = "POST"
            conn.setRequestProperty("Content-Type", "application/json")
            conn.setRequestProperty("Accept", "audio/wav")
            if (bearer.isNotEmpty()) conn.setRequestProperty("Authorization", "Bearer $bearer")
            if (deviceId.isNotEmpty()) conn.setRequestProperty("x-device-id", deviceId)
            conn.setRequestProperty("x-client-platform", "android")
            conn.connectTimeout = 5000
            conn.readTimeout = 20000
            conn.doOutput = true

            val payloadBytes = JSONObject().apply { put("text", text) }
                .toString().toByteArray(Charsets.UTF_8)
            conn.setFixedLengthStreamingMode(payloadBytes.size)
            conn.outputStream.use { os ->
                os.write(payloadBytes)
                os.flush()
            }

            val responseCode = conn.responseCode
            if (responseCode != 200) {
                // Body is our own JSON {code, message}; never contains secrets.
                val body = try { conn.errorStream?.bufferedReader()?.use { it.readText() } } catch (_: Exception) { null }
                val code = try { body?.let { JSONObject(it).optString("code", "") } } catch (_: Exception) { null }
                throw CloudTtsException(
                    if (!code.isNullOrEmpty()) code else "CLOUD_HTTP_$responseCode",
                    "Cloud voice returned HTTP $responseCode",
                )
            }

            val file = File.createTempFile(CLOUD_AUDIO_PREFIX, ".wav", reactContext.cacheDir)
            tempFile = file
            conn.inputStream.use { input ->
                FileOutputStream(file).use { output -> input.copyTo(output) }
            }
            if (file.length() <= 44L) {
                throw CloudTtsException("CLOUD_EMPTY_AUDIO", "Cloud voice returned no audio")
            }
            return file
        } catch (e: CloudTtsException) {
            tempFile?.delete()
            throw e
        } catch (e: Exception) {
            tempFile?.delete()
            throw CloudTtsException("CLOUD_FETCH_FAILED", e.message ?: "Failed to fetch cloud audio")
        } finally {
            try { conn?.disconnect() } catch (_: Exception) {}
        }
    }

    @ReactMethod
    fun speakCloud(text: String, url: String, bearer: String, deviceId: String, utteranceId: String, promise: Promise) {
        val clean = text.trim()
        if (clean.isEmpty()) {
            promise.resolve(true)
            return
        }
        val generation = playbackGeneration
        ttsExecutor.execute {
            try {
                val audioFile = fetchCloudWav(clean, url, bearer, deviceId)
                mainHandler.post {
                    if (generation != playbackGeneration) {
                        try { audioFile.delete() } catch (_: Exception) {}
                        promise.resolve(false)
                    } else {
                        playAudioFileInternal(audioFile, utteranceId, promise, "GEMINI_CLOUD", "cloud")
                    }
                }
            } catch (e: CloudTtsException) {
                Log.w(TAG, "Cloud TTS failed: ${e.code}")
                mainHandler.post { promise.reject(e.code, e.message ?: "Cloud voice failed") }
            }
        }
    }

    /** Fetch cloud audio without playing it (sentence-chunk prefetch). Resolves the cached file path. */
    @ReactMethod
    fun prefetchCloud(text: String, url: String, bearer: String, deviceId: String, promise: Promise) {
        val clean = text.trim()
        if (clean.isEmpty()) {
            promise.reject("CLOUD_EMPTY_TEXT", "Nothing to synthesise")
            return
        }
        ttsExecutor.execute {
            try {
                val audioFile = fetchCloudWav(clean, url, bearer, deviceId)
                mainHandler.post { promise.resolve(audioFile.absolutePath) }
            } catch (e: CloudTtsException) {
                Log.w(TAG, "Cloud TTS prefetch failed: ${e.code}")
                mainHandler.post { promise.reject(e.code, e.message ?: "Cloud voice failed") }
            }
        }
    }

    /** Play a file previously returned by prefetchCloud. Resolves true when finished, false if stopped. */
    @ReactMethod
    fun playCachedAudio(path: String, utteranceId: String, promise: Promise) {
        val file = File(path)
        val cacheRoot = reactContext.cacheDir.absolutePath
        if (!file.absolutePath.startsWith(cacheRoot) || !file.name.startsWith(CLOUD_AUDIO_PREFIX) || !file.exists()) {
            promise.reject("CACHED_AUDIO_MISSING", "Cached audio not found")
            return
        }
        mainHandler.post {
            playAudioFileInternal(file, utteranceId, promise, "GEMINI_CLOUD", "cloud")
        }
    }

    /** Delete a prefetched file that will not be played (e.g. after barge-in). */
    @ReactMethod
    fun discardCachedAudio(path: String, promise: Promise) {
        try {
            val file = File(path)
            if (file.absolutePath.startsWith(reactContext.cacheDir.absolutePath) && file.name.startsWith(CLOUD_AUDIO_PREFIX)) {
                file.delete()
            }
        } catch (_: Exception) {}
        promise.resolve(true)
    }

    @ReactMethod
    fun checkNeuralVoiceHealth(kokoroUrl: String, promise: Promise) {
        ttsExecutor.execute {
            try {
                val healthEndpoint = if (kokoroUrl.endsWith("/")) "${kokoroUrl}health" else "$kokoroUrl/health"
                val url = URL(healthEndpoint)
                val conn = url.openConnection() as HttpURLConnection
                conn.requestMethod = "GET"
                conn.connectTimeout = 1500
                conn.readTimeout = 1500
                val code = conn.responseCode
                val isOk = (code == 200)
                mainHandler.post {
                    promise.resolve(isOk)
                }
            } catch (e: Exception) {
                mainHandler.post {
                    promise.resolve(false)
                }
            }
        }
    }

    @ReactMethod
    fun speak(text: String, utteranceId: String, promise: Promise) {
        if (!isTtsInitialized || tts == null) {
            promise.reject("TTS_NOT_INITIALIZED", "TextToSpeech engine is not initialized")
            return
        }

        mainHandler.post {
            try {
                stopCurrentPlayback()
                pauseWakeWordService()
                isSpeaking = true
                val params = Bundle().apply {
                    putString(TextToSpeech.Engine.KEY_PARAM_UTTERANCE_ID, utteranceId)
                }

                val result = tts?.speak(text, TextToSpeech.QUEUE_FLUSH, params, utteranceId)
                if (result == TextToSpeech.SUCCESS) {
                    promise.resolve(true)
                } else {
                    isSpeaking = false
                    promise.reject("SPEAK_ERROR", "TTS speak failed with code $result")
                }
            } catch (e: Exception) {
                isSpeaking = false
                promise.reject("SPEAK_ERROR", "TTS speak exception: ${e.message}")
            }
        }
    }

    @ReactMethod
    fun stopSpeaking(promise: Promise) {
        mainHandler.post {
            try {
                playbackGeneration++
                stopCurrentPlayback()
                lastTtsEndTime = SystemClock.uptimeMillis()
                sendEvent("onTtsInterrupted", Arguments.createMap())
                promise.resolve(true)
            } catch (e: Exception) {
                promise.reject("STOP_ERROR", "Failed to stop TTS: ${e.message}")
            }
        }
    }

    @ReactMethod
    fun bargeIn(promise: Promise) {
        mainHandler.post {
            try {
                playbackGeneration++
                if (isSpeaking || mediaPlayer?.isPlaying == true || (tts != null && tts!!.isSpeaking)) {
                    stopCurrentPlayback()
                    lastTtsEndTime = SystemClock.uptimeMillis()
                    sendEvent("onInterrupted", Arguments.createMap().apply {
                        putString("reason", "user_barge_in")
                    })
                }
                // Automatically transition into listening
                startListening("en-US", promise)
            } catch (e: Exception) {
                promise.reject("BARGE_IN_ERROR", "Failed to execute barge-in: ${e.message}")
            }
        }
    }

    @ReactMethod
    fun launchApp(appNameOrPackage: String, promise: Promise) {
        try {
            val pm = reactContext.packageManager
            var targetPackage = appNameOrPackage.trim()
            val cleanLower = targetPackage.lowercase()

            // 1. Sub-feature URI Deep-Link Handling (e.g. Instagram Reels, YouTube Shorts, Stories)
            val deepLinkMap = mapOf(
                "reels" to Pair("https://www.instagram.com/reels/", "com.instagram.android"),
                "instagram reels" to Pair("https://www.instagram.com/reels/", "com.instagram.android"),
                "insta reels" to Pair("https://www.instagram.com/reels/", "com.instagram.android"),
                "stories" to Pair("https://www.instagram.com/stories/", "com.instagram.android"),
                "instagram stories" to Pair("https://www.instagram.com/stories/", "com.instagram.android"),
                "explore" to Pair("https://www.instagram.com/explore/", "com.instagram.android"),
                "instagram explore" to Pair("https://www.instagram.com/explore/", "com.instagram.android"),
                "direct" to Pair("https://www.instagram.com/direct/inbox/", "com.instagram.android"),
                "instagram direct" to Pair("https://www.instagram.com/direct/inbox/", "com.instagram.android"),
                "shorts" to Pair("https://www.youtube.com/shorts", "com.google.android.youtube"),
                "youtube shorts" to Pair("https://www.youtube.com/shorts", "com.google.android.youtube"),
                "trending" to Pair("https://www.youtube.com/feed/trending", "com.google.android.youtube"),
                "youtube trending" to Pair("https://www.youtube.com/feed/trending", "com.google.android.youtube"),
                "subscriptions" to Pair("https://www.youtube.com/feed/subscriptions", "com.google.android.youtube"),
                "youtube subscriptions" to Pair("https://www.youtube.com/feed/subscriptions", "com.google.android.youtube")
            )

            val deepLink = deepLinkMap[cleanLower]
            if (deepLink != null) {
                val (uriStr, pkg) = deepLink
                val deepIntent = Intent(Intent.ACTION_VIEW, Uri.parse(uriStr)).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    setPackage(pkg)
                }
                val launchCheck = pm.getLaunchIntentForPackage(pkg)
                if (launchCheck != null) {
                    reactContext.startActivity(deepIntent)
                    promise.resolve(pkg)
                    return
                }
            }

            // 2. Direct package check
            var intent = pm.getLaunchIntentForPackage(targetPackage)

            // 3. Comprehensive Canonical Alias & Multi-OEM Package Map
            if (intent == null) {
                val canonicalAliasMap = mapOf(
                    "calculator" to listOf("com.vivo.calculator", "com.google.android.calculator", "com.sec.android.app.popupcalculator", "com.miui.calculator", "com.coloros.calculator"),
                    "calc" to listOf("com.vivo.calculator", "com.google.android.calculator", "com.sec.android.app.popupcalculator", "com.miui.calculator", "com.coloros.calculator"),
                    "gallery" to listOf("com.vivo.gallery", "com.google.android.apps.photos", "com.sec.android.gallery3d", "com.miui.gallery", "com.coloros.gallery3d"),
                    "albums" to listOf("com.vivo.gallery", "com.google.android.apps.photos"),
                    "photos" to listOf("com.google.android.apps.photos", "com.vivo.gallery", "com.sec.android.gallery3d"),
                    "photo" to listOf("com.google.android.apps.photos", "com.vivo.gallery"),
                    "camera" to listOf("com.android.camera", "com.google.android.GoogleCamera", "com.sec.android.app.camera"),
                    "cam" to listOf("com.android.camera", "com.google.android.GoogleCamera"),
                    "clock" to listOf("com.android.deskclock", "com.google.android.deskclock", "com.sec.android.app.clockpackage"),
                    "alarm" to listOf("com.android.deskclock", "com.google.android.deskclock"),
                    "timer" to listOf("com.android.deskclock", "com.google.android.deskclock"),
                    "messages" to listOf("com.google.android.apps.messaging", "com.android.mms", "com.samsung.android.messaging"),
                    "message" to listOf("com.google.android.apps.messaging", "com.android.mms", "com.samsung.android.messaging"),
                    "sms" to listOf("com.google.android.apps.messaging", "com.android.mms"),
                    "notes" to listOf("com.vivo.notes", "com.google.android.keep", "com.samsung.android.app.notes", "com.miui.notes"),
                    "note" to listOf("com.vivo.notes", "com.google.android.keep"),
                    "memo" to listOf("com.vivo.notes", "com.google.android.keep"),
                    "keep" to listOf("com.google.android.keep", "com.vivo.notes"),
                    "weather" to listOf("com.vivo.weather", "com.google.android.apps.weather", "com.sec.android.daemonapp"),
                    "files" to listOf("com.android.filemanager", "com.google.android.apps.nbu.files", "com.sec.android.app.myfiles"),
                    "file manager" to listOf("com.android.filemanager", "com.google.android.apps.nbu.files"),
                    "contacts" to listOf("com.android.contacts", "com.google.android.contacts", "com.samsung.android.contacts"),
                    "phone" to listOf("com.android.contacts", "com.google.android.dialer", "com.samsung.android.dialer"),
                    "dialer" to listOf("com.android.contacts", "com.google.android.dialer"),
                    "settings" to listOf("com.android.settings"),
                    "play store" to listOf("com.android.vending", "com.vivo.appstore"),
                    "app store" to listOf("com.vivo.appstore", "com.android.vending"),
                    "youtube" to listOf("com.google.android.youtube"),
                    "whatsapp" to listOf("com.whatsapp"),
                    "instagram" to listOf("com.instagram.android"),
                    "spotify" to listOf("com.spotify.music"),
                    "music" to listOf("com.spotify.music", "com.android.bbkmusic"),
                    "gmail" to listOf("com.google.android.gm"),
                    "mail" to listOf("com.google.android.gm"),
                    "email" to listOf("com.google.android.gm"),
                    "maps" to listOf("com.google.android.apps.maps"),
                    "google maps" to listOf("com.google.android.apps.maps"),
                    "calendar" to listOf("com.google.android.calendar", "com.android.calendar"),
                    "browser" to listOf("com.vivo.browser", "com.android.chrome", "com.android.browser"),
                    "internet" to listOf("com.vivo.browser", "com.android.chrome", "com.android.browser"),
                    "chrome" to listOf("com.android.chrome"),
                    "google chrome" to listOf("com.android.chrome"),
                    "telegram" to listOf("org.telegram.messenger"),
                    "twitter" to listOf("com.twitter.android"),
                    "x" to listOf("com.twitter.android"),
                    "chatgpt" to listOf("com.openai.chatgpt"),
                    "recorder" to listOf("com.vivo.soundrecorder", "com.google.android.apps.recorder"),
                    "voice recorder" to listOf("com.vivo.soundrecorder", "com.google.android.apps.recorder"),
                    "sound recorder" to listOf("com.vivo.soundrecorder"),
                    "gpay" to listOf("com.google.android.apps.nbu.paisa.user"),
                    "google pay" to listOf("com.google.android.apps.nbu.paisa.user"),
                    "paytm" to listOf("net.one97.paytm"),
                    "amazon" to listOf("in.amazon.mShop.android.shopping"),
                    "flipkart" to listOf("com.flipkart.android"),
                    "myntra" to listOf("com.myntra.android"),
                    "snapchat" to listOf("com.snapchat.android"),
                    "termux" to listOf("com.termux")
                )

                val candidates = canonicalAliasMap[cleanLower]
                if (candidates != null) {
                    for (cand in candidates) {
                        val candIntent = pm.getLaunchIntentForPackage(cand)
                        if (candIntent != null) {
                            targetPackage = cand
                            intent = candIntent
                            break
                        }
                    }
                }
            }

            // 4. Fallback: Search launchable apps via queryIntentActivities
            if (intent == null) {
                val launcherIntent = Intent(Intent.ACTION_MAIN, null).apply {
                    addCategory(Intent.CATEGORY_LAUNCHER)
                }
                val resolveInfos = pm.queryIntentActivities(launcherIntent, 0)
                val cleanQuery = appNameOrPackage.trim().lowercase()
                val normQuery = cleanQuery.replace(Regex("[^a-z0-9]"), "")

                // Desktop-exclusive apps must never match Android packages:
                val isDesktopExclusive = cleanQuery in listOf("notepad", "vscode", "terminal", "powershell", "cmd", "ollama")
                if (!isDesktopExclusive && normQuery.isNotEmpty()) {
                    for (info in resolveInfos) {
                        val label = info.loadLabel(pm).toString().trim()
                        val pkg = info.activityInfo.packageName
                        val normLabel = label.lowercase().replace(Regex("[^a-z0-9]"), "")

                        // Never match Chrome unless explicitly requested as "chrome"
                        if (pkg == "com.android.chrome" && cleanQuery != "chrome" && cleanQuery != "google chrome") {
                            continue
                        }

                        // Strict matching: exact label, exact package, or label starts with query
                        val isMatch = normLabel == normQuery ||
                                      label.equals(appNameOrPackage, ignoreCase = true) ||
                                      pkg.equals(appNameOrPackage, ignoreCase = true) ||
                                      (normQuery.length >= 3 && normLabel.startsWith(normQuery)) ||
                                      label.lowercase().split(Regex("\\s+")).contains(cleanQuery)

                        if (isMatch) {
                            val candidate = pm.getLaunchIntentForPackage(pkg)
                            if (candidate != null) {
                                targetPackage = pkg
                                intent = candidate
                                break
                            }
                        }
                    }
                }
            }

            // 5. Fallback: Search installed applications (Strict matching only)
            if (intent == null) {
                val cleanQuery = appNameOrPackage.trim().lowercase()
                val normQuery = cleanQuery.replace(Regex("[^a-z0-9]"), "")
                val isDesktopExclusive = cleanQuery in listOf("notepad", "vscode", "terminal", "powershell", "cmd", "ollama")
                if (!isDesktopExclusive && normQuery.isNotEmpty()) {
                    val installed = pm.getInstalledApplications(PackageManager.GET_META_DATA)
                    for (info in installed) {
                        val label = pm.getApplicationLabel(info).toString().trim()
                        val pkg = info.packageName
                        val normLabel = label.lowercase().replace(Regex("[^a-z0-9]"), "")

                        if (pkg == "com.android.chrome" && cleanQuery != "chrome" && cleanQuery != "google chrome") {
                            continue
                        }

                        if (normLabel == normQuery || label.equals(appNameOrPackage, ignoreCase = true) || pkg.equals(appNameOrPackage, ignoreCase = true)) {
                            val candidate = pm.getLaunchIntentForPackage(pkg)
                            if (candidate != null) {
                                targetPackage = pkg
                                intent = candidate
                                break
                            }
                        }
                    }
                }
            }

            if (intent != null) {
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                reactContext.startActivity(intent)
                promise.resolve(targetPackage)
            } else {
                promise.reject("APP_NOT_FOUND", "Package or app '$appNameOrPackage' is not installed on this device.")
            }
        } catch (e: Exception) {
            promise.reject("LAUNCH_FAILED", e.message)
        }
    }

    @ReactMethod
    fun createNoteDirect(content: String, promise: Promise) {
        try {
            val pm = reactContext.packageManager
            var launched = false

            // 1. Attempt explicit Vivo Notes internal component
            try {
                val directIntent = Intent().apply {
                    component = ComponentName("com.vivo.notes", "com.vivo.notes.editor.EditorActivity")
                    action = Intent.ACTION_VIEW
                    putExtra("content", content)
                    putExtra("extra_text", content)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                }
                if (directIntent.resolveActivity(pm) != null) {
                    reactContext.startActivity(directIntent)
                    launched = true
                }
            } catch (_: Exception) {
                launched = false
            }

            if (!launched) {
                // 2. Dispatch ACTION_SEND targeting com.vivo.notes and trigger accessibility auto-click
                val sendIntent = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    setPackage("com.vivo.notes")
                    putExtra(Intent.EXTRA_TEXT, content)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                }
                if (sendIntent.resolveActivity(pm) != null) {
                    reactContext.startActivity(sendIntent)
                } else {
                    // 3. Fallback: launch Notes main activity
                    val launchIntent = pm.getLaunchIntentForPackage("com.vivo.notes")?.apply {
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                        putExtra(Intent.EXTRA_TEXT, content)
                    }
                    if (launchIntent != null) {
                        reactContext.startActivity(launchIntent)
                    }
                }
            }

            // Immediately trigger accessibility service to auto-click "Add to new note" if SelectorActivity displays
            AivaAccessibilityService.triggerVivoNotesAdd(250)
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("NOTE_FAILED", e.message)
        }
    }

    @ReactMethod
    fun createNoteWithText(noteText: String, targetPackage: String?, promise: Promise) {
        if (targetPackage == "com.vivo.notes" || targetPackage.isNullOrEmpty()) {
            createNoteDirect(noteText, promise)
            return
        }
        try {
            val sendIntent = Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_TEXT, noteText)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                if (!targetPackage.isNullOrEmpty()) {
                    setPackage(targetPackage)
                }
            }

            val pm = reactContext.packageManager
            if (sendIntent.resolveActivity(pm) != null) {
                reactContext.startActivity(sendIntent)
                promise.resolve(true)
            } else {
                val fallbackPkg = targetPackage ?: "com.vivo.notes"
                val launchIntent = pm.getLaunchIntentForPackage(fallbackPkg)?.apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                    putExtra(Intent.EXTRA_TEXT, noteText)
                }
                if (launchIntent != null) {
                    reactContext.startActivity(launchIntent)
                    promise.resolve(true)
                } else {
                    promise.reject("APP_NOT_FOUND", "Note package $fallbackPkg not found.")
                }
            }
        } catch (e: Exception) {
            promise.reject("CREATE_NOTE_FAILED", e.message)
        }
    }

    private fun resolveContactToPhoneNumber(query: String): String? {
        val cleanQuery = query.trim().replaceFirst(Regex("^(?:to|for)\\s+", RegexOption.IGNORE_CASE), "").trim()
        if (cleanQuery.isBlank()) return null

        // If it's already a raw number with digits, return sanitized digits
        val digitsOnly = cleanQuery.replace(Regex("[^0-9+]"), "")
        if (digitsOnly.length >= 7) {
            return digitsOnly
        }

        val hasContactsPermission = ContextCompat.checkSelfPermission(
            reactContext,
            android.Manifest.permission.READ_CONTACTS
        ) == PackageManager.PERMISSION_GRANTED

        if (!hasContactsPermission) {
            Log.w(TAG, "resolveContactToPhoneNumber: READ_CONTACTS permission not granted")
            return if (digitsOnly.isNotEmpty()) digitsOnly else null
        }

        try {
            val resolver = reactContext.contentResolver
            val uri = ContactsContract.CommonDataKinds.Phone.CONTENT_URI
            val projection = arrayOf(
                ContactsContract.CommonDataKinds.Phone.NUMBER,
                ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME
            )
            val selection = "${ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME} LIKE ?"
            val selectionArgs = arrayOf("%$cleanQuery%")

            resolver.query(uri, projection, selection, selectionArgs, null)?.use { cursor ->
                if (cursor.moveToFirst()) {
                    val numberIndex = cursor.getColumnIndex(ContactsContract.CommonDataKinds.Phone.NUMBER)
                    if (numberIndex >= 0) {
                        val num = cursor.getString(numberIndex)
                        val sanitized = num.replace(Regex("[^0-9+]"), "")
                        if (sanitized.isNotEmpty()) {
                            Log.i(TAG, "Resolved contact '$cleanQuery' to phone number: $sanitized")
                            return sanitized
                        }
                    }
                }
            }
        } catch (e: Exception) {
            Log.e(TAG, "Error resolving contact '$cleanQuery': ${e.message}")
        }
        return if (digitsOnly.isNotEmpty()) digitsOnly else null
    }

    @ReactMethod
    fun makePhoneCall(target: String, promise: Promise) {
        try {
            val phoneNumber = resolveContactToPhoneNumber(target)
            if (phoneNumber.isNullOrBlank()) {
                promise.reject("CONTACT_NOT_FOUND", "Could not find contact '$target' in phonebook.")
                return
            }

            val callUri = Uri.parse("tel:$phoneNumber")
            val hasCallPermission = ContextCompat.checkSelfPermission(
                reactContext,
                android.Manifest.permission.CALL_PHONE
            ) == PackageManager.PERMISSION_GRANTED

            val intent = if (hasCallPermission) {
                Intent(Intent.ACTION_CALL, callUri).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
            } else {
                Intent(Intent.ACTION_DIAL, callUri).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
            }

            val pm = reactContext.packageManager
            if (intent.resolveActivity(pm) != null) {
                reactContext.startActivity(intent)
                promise.resolve(phoneNumber)
            } else {
                val dialIntent = Intent(Intent.ACTION_DIAL, callUri).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                reactContext.startActivity(dialIntent)
                promise.resolve(phoneNumber)
            }
        } catch (e: Exception) {
            Log.e(TAG, "makePhoneCall error: ${e.message}")
            promise.reject("CALL_FAILED", e.message)
        }
    }

    @ReactMethod
    fun sendWhatsAppMessage(target: String, messageText: String, promise: Promise) {
        try {
            val phoneNumber = resolveContactToPhoneNumber(target)
            val cleanPhone = phoneNumber?.replace(Regex("[^0-9]"), "")?.trim() ?: ""
            val encodedMessage = URLEncoder.encode(messageText, "UTF-8")

            val url = if (cleanPhone.isNotBlank()) {
                "https://api.whatsapp.com/send?phone=$cleanPhone&text=$encodedMessage"
            } else {
                "https://api.whatsapp.com/send?text=$encodedMessage"
            }

            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                setPackage("com.whatsapp")
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
            }

            val pm = reactContext.packageManager
            if (intent.resolveActivity(pm) != null) {
                reactContext.startActivity(intent)
            } else {
                val sendIntent = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    putExtra(Intent.EXTRA_TEXT, messageText)
                    setPackage("com.whatsapp")
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP)
                }
                if (sendIntent.resolveActivity(pm) != null) {
                    reactContext.startActivity(sendIntent)
                } else {
                    val browserIntent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                        addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                    }
                    reactContext.startActivity(browserIntent)
                }
            }

            // Trigger accessibility auto-click for WhatsApp send button
            AivaAccessibilityService.triggerWhatsAppAutoSend(800)
            promise.resolve(true)
        } catch (e: Exception) {
            Log.e(TAG, "sendWhatsAppMessage error: ${e.message}")
            promise.reject("WHATSAPP_FAILED", e.message)
        }
    }

    @ReactMethod
    fun sendSms(phoneNumber: String, messageText: String, promise: Promise) {
        try {
            val cleanNumber = phoneNumber.trim().replace(" ", "").replace("-", "")
            val hasSmsPermission = ContextCompat.checkSelfPermission(
                reactContext,
                android.Manifest.permission.SEND_SMS
            ) == PackageManager.PERMISSION_GRANTED

            if (hasSmsPermission) {
                val smsManager = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                    reactContext.getSystemService(SmsManager::class.java)
                } else {
                    @Suppress("DEPRECATION")
                    SmsManager.getDefault()
                }
                smsManager.sendTextMessage(cleanNumber, null, messageText, null, null)
                promise.resolve(true)
            } else {
                val smsIntent = Intent(Intent.ACTION_SENDTO).apply {
                    data = Uri.parse("smsto:$cleanNumber")
                    putExtra("sms_body", messageText)
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                reactContext.startActivity(smsIntent)
                promise.resolve(true)
            }
        } catch (e: Exception) {
            Log.e(TAG, "sendSms error: ${e.message}")
            promise.reject("SMS_FAILED", e.message)
        }
    }

    @ReactMethod
    fun createCalendarEvent(title: String, description: String?, startTimeMillis: Double, endTimeMillis: Double, promise: Promise) {
        try {
            val start = if (startTimeMillis > 0) startTimeMillis.toLong() else System.currentTimeMillis()
            val end = if (endTimeMillis > 0) endTimeMillis.toLong() else (start + 60 * 60 * 1000L)

            val calIntent = Intent(Intent.ACTION_INSERT).apply {
                data = CalendarContract.Events.CONTENT_URI
                putExtra(CalendarContract.Events.TITLE, title)
                if (!description.isNullOrEmpty()) {
                    putExtra(CalendarContract.Events.DESCRIPTION, description)
                }
                putExtra(CalendarContract.EXTRA_EVENT_BEGIN_TIME, start)
                putExtra(CalendarContract.EXTRA_EVENT_END_TIME, end)
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            reactContext.startActivity(calIntent)
            promise.resolve(true)
        } catch (e: Exception) {
            Log.e(TAG, "createCalendarEvent error: ${e.message}")
            promise.reject("CALENDAR_FAILED", e.message)
        }
    }

    @ReactMethod
    fun getVoiceState(promise: Promise) {
        val map = Arguments.createMap().apply {
            putBoolean("isListening", isListening)
            putBoolean("isSpeaking", isSpeaking)
            putBoolean("isTtsReady", isTtsInitialized)
            putBoolean("isRecognitionAvailable", SpeechRecognizer.isRecognitionAvailable(reactContext))
        }
        promise.resolve(map)
    }

    // Auth tokens live ONLY in the AndroidKeyStore-backed AES-256-GCM vault
    // (AndroidKeyStoreManager). They are never written to plain SharedPreferences and never logged.
    private val tokenVault by lazy { com.aiva.personal.ai.node.AndroidKeyStoreManager(reactContext) }

    private fun purgeLegacyPlaintextTokens() {
        try {
            reactContext.getSharedPreferences("aiva_auth_prefs", Context.MODE_PRIVATE)
                .edit().remove("access_token").remove("refresh_token").apply()
        } catch (_: Exception) {
        }
    }

    @ReactMethod
    fun saveTokens(accessToken: String, refreshToken: String, promise: Promise) {
        try {
            tokenVault.storeSecret("auth_access_token", accessToken)
            tokenVault.storeSecret("auth_refresh_token", refreshToken)
            purgeLegacyPlaintextTokens()
            promise.resolve(true)
        } catch (e: Exception) {
            // Fail closed: never fall back to plaintext storage.
            promise.reject("STORAGE_ERROR", "Secure token storage unavailable")
        }
    }

    /** Build-time AIVA device key (BuildConfig.AIVA_DEVICE_KEY); empty string when the APK was built without one. */
    @ReactMethod
    fun getDeviceKey(promise: Promise) {
        promise.resolve(BuildConfig.AIVA_DEVICE_KEY)
    }

    @ReactMethod
    fun getStoredTokens(promise: Promise) {
        try {
            // Legacy plaintext tokens are discarded, not migrated: they may be exposed/revoked
            // and the user must authenticate again.
            purgeLegacyPlaintextTokens()
            val map = Arguments.createMap().apply {
                putString("accessToken", tokenVault.getSecret("auth_access_token"))
                putString("refreshToken", tokenVault.getSecret("auth_refresh_token"))
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("STORAGE_ERROR", "Secure token storage unavailable")
        }
    }

    @ReactMethod
    fun clearTokens(promise: Promise) {
        try {
            tokenVault.removeSecret("auth_access_token")
            tokenVault.removeSecret("auth_refresh_token")
            purgeLegacyPlaintextTokens()
            promise.resolve(true)
        } catch (e: Exception) {
            promise.reject("STORAGE_ERROR", "Secure token storage unavailable")
        }
    }

    private fun registerVoiceCommandReceiver() {
        voiceCommandReceiver = object : BroadcastReceiver() {
            override fun onReceive(context: Context?, intent: Intent?) {
                if (intent?.action == ACTION_VOICE_COMMAND) {
                    val cmd = intent.getStringExtra("command")
                        ?: intent.getStringExtra("text")
                        ?: intent.getStringExtra("query")
                        ?: intent.getStringExtra("voice_command")

                    if (!cmd.isNullOrBlank()) {
                        Log.i(TAG, "[AIVA Broadcast] Received background voice command: $cmd")
                        val cleanCmd = cmd.trim().lowercase()
                        if (cleanCmd == "aiva" || cleanCmd == "hey aiva" || cleanCmd == "wake") {
                            val wakeParams = Arguments.createMap().apply {
                                putString("keyword", "AIVA")
                                putDouble("confidence", 0.95)
                            }
                            sendEvent("onWakeWordDetected", wakeParams)
                            return
                        }
                        val resultsArrayPlural = Arguments.createArray().apply {
                            pushString(cmd)
                        }
                        val resultsMapPlural = Arguments.createMap().apply {
                            putArray("value", resultsArrayPlural)
                            putString("text", cmd)
                            putBoolean("isFinal", true)
                        }
                        val resultsMapSingular = Arguments.createMap().apply {
                            putString("text", cmd)
                            putBoolean("isFinal", true)
                        }
                        sendEvent("onSpeechResults", resultsMapPlural)
                        sendEvent("onSpeechResult", resultsMapSingular)
                    } else {
                        Log.w(TAG, "[AIVA Broadcast] Received VOICE_COMMAND broadcast with empty command")
                    }
                }
            }
        }

        try {
            val filter = IntentFilter(ACTION_VOICE_COMMAND)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                reactContext.registerReceiver(voiceCommandReceiver, filter, Context.RECEIVER_EXPORTED)
            } else {
                reactContext.registerReceiver(voiceCommandReceiver, filter)
            }
            Log.i(TAG, "Registered exported broadcast receiver for $ACTION_VOICE_COMMAND")
        } catch (e: Exception) {
            Log.e(TAG, "Failed to register broadcast receiver for $ACTION_VOICE_COMMAND: ${e.message}")
        }
    }

    @ReactMethod
    fun getUnreadNotifications(promise: Promise) {
        try {
            val (count, summary) = AivaAccessibilityService.getAndClearUnreadSummary()
            val map = Arguments.createMap().apply {
                putInt("count", count)
                putString("summary", summary)
            }
            promise.resolve(map)
        } catch (e: Exception) {
            val fallbackMap = Arguments.createMap().apply {
                putInt("count", 0)
                putString("summary", "no unread messages")
            }
            promise.resolve(fallbackMap)
        }
    }

    @ReactMethod
    fun abandonAudioFocus(promise: Promise? = null) {
        abandonAudioFocusInternal()
        promise?.resolve(true)
    }

    @ReactMethod
    fun setTtsLanguage(language: String, promise: Promise? = null) {
        mainHandler.post {
            try {
                val locale = Locale.forLanguageTag(language)
                tts?.setLanguage(locale)
                promise?.resolve(true)
            } catch (e: Exception) {
                promise?.reject("TTS_CONFIG_ERROR", e.message)
            }
        }
    }

    @ReactMethod
    fun setTtsPitch(pitch: Float, promise: Promise? = null) {
        mainHandler.post {
            try {
                tts?.setPitch(pitch)
                promise?.resolve(true)
            } catch (e: Exception) {
                promise?.reject("TTS_CONFIG_ERROR", e.message)
            }
        }
    }

    @ReactMethod
    fun setTtsRate(rate: Float, promise: Promise? = null) {
        mainHandler.post {
            try {
                tts?.setSpeechRate(rate)
                promise?.resolve(true)
            } catch (e: Exception) {
                promise?.reject("TTS_CONFIG_ERROR", e.message)
            }
        }
    }

    @ReactMethod
    fun addListener(eventName: String) {}

    @ReactMethod
    fun removeListeners(count: Int) {}

    private var activeBluetoothDevice: AudioDeviceInfo? = null

    private fun isBluetoothHeadset(device: AudioDeviceInfo): Boolean {
        return device.type == AudioDeviceInfo.TYPE_BLUETOOTH_A2DP ||
               device.type == AudioDeviceInfo.TYPE_BLUETOOTH_SCO ||
               (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && device.type == AudioDeviceInfo.TYPE_BLE_HEADSET)
    }

    private fun routeToBluetoothHeadset(am: AudioManager, btDevice: AudioDeviceInfo, enableMicSco: Boolean) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            am.setCommunicationDevice(btDevice)
        }
        if (enableMicSco) {
            am.isBluetoothScoOn = true
            am.startBluetoothSco()
        } else {
            releaseBluetoothMicSco(am)
        }
    }

    private fun releaseBluetoothMicSco(am: AudioManager) {
        if (am.isBluetoothScoOn) {
            am.stopBluetoothSco()
            am.isBluetoothScoOn = false
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S && activeBluetoothDevice == null) {
            am.clearCommunicationDevice()
        }
    }

    @ReactMethod
    fun configureAudioRouting(enableMicSco: Boolean, promise: Promise) {
        try {
            val am = audioManager ?: (reactContext.getSystemService(Context.AUDIO_SERVICE) as AudioManager)
            val ringerMode = am.ringerMode
            val isSilentOrVibrate = (ringerMode == AudioManager.RINGER_MODE_SILENT || ringerMode == AudioManager.RINGER_MODE_VIBRATE)
            val isInPhoneCall = (am.mode == AudioManager.MODE_IN_CALL || am.mode == AudioManager.MODE_IN_COMMUNICATION)

            val outputs = am.getDevices(AudioManager.GET_DEVICES_OUTPUTS)
            val btDevice = outputs.firstOrNull { isBluetoothHeadset(it) }
            activeBluetoothDevice = btDevice

            if (btDevice != null && !isInPhoneCall) {
                routeToBluetoothHeadset(am, btDevice, enableMicSco)
            } else {
                releaseBluetoothMicSco(am)
            }

            val map = com.facebook.react.bridge.Arguments.createMap().apply {
                putBoolean("isSilentMode", isSilentOrVibrate)
                putBoolean("isInPhoneCall", isInPhoneCall)
                putBoolean("hasBluetoothAudio", btDevice != null)
                putString("bluetoothDeviceName", btDevice?.productName?.toString() ?: "None")
            }
            promise.resolve(map)
        } catch (e: Exception) {
            promise.reject("AUDIO_ROUTING_ERR", e.message)
        }
    }

    @ReactMethod
    fun getCurrentLocation(promise: Promise) {
        try {
            val lm = reactContext.getSystemService(Context.LOCATION_SERVICE) as LocationManager
            val hasPerm = ContextCompat.checkSelfPermission(
                reactContext, android.Manifest.permission.ACCESS_FINE_LOCATION
            ) == PackageManager.PERMISSION_GRANTED

            var city = "Hosur"
            var state = "Tamil Nadu"
            var country = "India"

            if (hasPerm) {
                val loc = lm.getLastKnownLocation(LocationManager.GPS_PROVIDER)
                    ?: lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER)
                if (loc != null && Geocoder.isPresent()) {
                    val geocoder = Geocoder(reactContext, Locale.getDefault())
                    @Suppress("DEPRECATION")
                    val addresses = geocoder.getFromLocation(loc.latitude, loc.longitude, 1)
                    if (!addresses.isNullOrEmpty()) {
                        city = addresses[0].locality ?: city
                        state = addresses[0].adminArea ?: state
                        country = addresses[0].countryName ?: country
                    }
                }
            }

            val res = com.facebook.react.bridge.Arguments.createMap().apply {
                putString("city", city)
                putString("state", state)
                putString("country", country)
                putString("formatted", "$city, $state, $country")
            }
            promise.resolve(res)
        } catch (e: Exception) {
            promise.reject("GPS_ERR", e.message)
        }
    }

    override fun onCatalystInstanceDestroy() {
        super.onCatalystInstanceDestroy()
        try {
            voiceCommandReceiver?.let {
                reactContext.unregisterReceiver(it)
                voiceCommandReceiver = null
            }
        } catch (_: Exception) {}
        mainHandler.post {
            try {
                speechRecognizer?.destroy()
                speechRecognizer = null
                tts?.stop()
                tts?.shutdown()
                tts = null
            } catch (_: Exception) {}
        }
    }
}
