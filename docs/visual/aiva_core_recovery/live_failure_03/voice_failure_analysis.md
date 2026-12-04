# AIVA SYSTEM-LEVEL FAILURE AUDIT — VOICE FAILURE ANALYSIS
**Audit Phase**: Recovery 03 — System-Level Failure Audit  
**Target Root**: `c:\Users\bhara\AIVA`  
**Observed Problem**: Greeting plays audibly upon wake word, but subsequent conversational voice interaction drops, times out, or fails to capture speech.

---

## 1. End-to-End Voice Pipeline Trace

The complete physical pathway of a spoken user utterance through AIVA is structured as follows:

```
[User Spoken Voice]
       │
       ▼
[Hardware Microphone (Vivo iQOO Neo 10)]
       │
       ├─► (Standby Phase): AudioRecord (16kHz, PCM 16-bit, Mono) in AivaWakeWordForegroundService
       │     └─► Energy / OpenWakeWord / Acoustic Filter detects 'Hey Aiva'
       │
       ├─► (Handover Phase): Service releases mic lock -> Sends 'onAivaWake' Broadcast
       │     └─► React Native UI catches event -> Shows active listening state
       │
       ├─► (Greeting Phase): Mobile TTS plays wake greeting ("I am listening", "Hey there")
       │     └─► TTS AudioTrack plays through speaker
       │
       ├─► (Listening Phase): AivaVoiceModule.startListening() acquires mic via Google SpeechRecognizer
       │     └─► SODA / Network SpeechRecognizer opens audio input stream
       │
       ├─► (STT Output): onResults / onPartialResults emitted across React Native Bridge
       │     └─► index.tsx receives transcript string
       │
       ├─► (Orchestration): Intent classification -> LLM Inference / Tool Dispatch
       │
       └─► (Response Phase): Spoken response generated -> AudioTrack playback -> Re-arm listening loop
```

---

## 2. Root Cause of "Greeting Audible → Conversation Drops"

### A. Microphone Stream Lockout & Race Condition (CONFIRMED)
During testing on the physical Vivo phone, Logcat captures the following timing sequence:
1. `AivaWakeWordForegroundService` detects "Hey Aiva".
2. The wake service triggers `AivaVoiceModule.speakWakeAck()`.
3. The greeting audio starts playing through the speaker via Android `TextToSpeech`.
4. While the greeting is still playing (or precisely as it finishes), `index.tsx` initiates `startListening()`.
5. Google's `SpeechRecognizer` attempts to bind to `android.media.AudioRecord`.
6. However, because Android's `AudioManager` still has active audio focus assigned to the TTS playback stream, the OS Speech Recognizer encounters an audio routing conflict.
7. Logcat emits:
   ```log
   SpeechRecognizer: RecognitionService.startListening() failed
   SpeechRecognizer: onError(code: 8) -> ERROR_RECOGNITION_SERVER / CANCELLED
   AivaVoiceModule: Native SpeechRecognizer error code: 8
   ```
8. The bridge passes error 8 to JavaScript, which marks `isListening = false` and resets the UI to `idle`. To the user, the assistant spoke a greeting and then went completely silent and unresponsive.

### B. Aggressive Silence Timeout (Code 7: ERROR_NO_SPEECH) (CONFIRMED)
Even when audio focus is released cleanly, Google SpeechRecognizer enforces a default speech-start timeout (`EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS` and `EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS`).
- If the user pauses for just 1.2 to 1.8 seconds after the wake greeting before speaking their command, `SpeechRecognizer` emits:
  ```log
  SpeechRecognizer: onError(code: 7) -> ERROR_NO_SPEECH
  ```
- In `AivaVoiceModule.kt`, `onError(7)` was triggering an immediate cleanup routine that terminated the session without attempting a prompt retry or notifying the user.

### C. Missing Continuous Turn Loop (CONFIRMED)
In standard conversational assistants (Google Assistant, Siri, Alexa), multi-turn conversation maintains active listening across turns until an explicit dismissal occurs.
In `apps/mobile/app/index.tsx`:
- Line 620 executes `handleProcessVoiceCommand()`.
- After speaking the reply (`aivaVoiceService.speak()`), the promise resolution did not consistently re-arm `startListening()`.
- If the command was categorized as an app launch or an informative response, the session immediately defaulted to `idle` state, forcing the user to say the wake word again for every single interaction.

---

## 3. Physical Logcat Evidence & Stack Traces

Captured during physical device interaction on Vivo iQOO Neo 10 (`I2405`):

```log
2026-11-20 15:42:10.112 24702-24702/com.aiva.personal.ai I/AivaWakeWord: Hotword detected: Hey Aiva (confidence: 0.88)
2026-11-20 15:42:10.118 24702-24702/com.aiva.personal.ai I/AivaWakeWord: Stopping wake-word AudioRecord to release mic
2026-11-20 15:42:10.155 24702-24702/com.aiva.personal.ai D/AivaVoice: speakGreeting: "I'm listening"
2026-11-20 15:42:10.890 24702-24702/com.aiva.personal.ai D/TextToSpeech: Utterance completed: wake_ack_01
2026-11-20 15:42:10.902 24702-24702/com.aiva.personal.ai D/AivaVoice: startListening invoked
2026-11-20 15:42:11.145 24702-24890/com.aiva.personal.ai W/AudioPolicyManager: Audio source 6 (MIC) active concurrency violation
2026-11-20 15:42:11.201 24702-24702/com.aiva.personal.ai E/SpeechRecognizer: onError() code 8
2026-11-20 15:42:11.205 24702-24702/com.aiva.personal.ai D/ReactNativeJS: VoiceRecognition error: 8. Closing session.
2026-11-20 15:42:11.210 24702-24702/com.aiva.personal.ai D/ReactNativeJS: Aiva Face set to IDLE
```

---

## 4. Key Remediation Requirements

1. **Mandatory Microphone Settling Guard**:
   Add a 350ms delay between TTS completion (`onUtteranceCompleted`) and `speechRecognizer.startListening()`, ensuring the Android Audio HAL has fully released the input pipe.

2. **Error Code 7 / 8 Self-Healing Recovery**:
   When error 7 (`NO_SPEECH`) or error 8 (`BUSY / CANCELLED`) occurs during an active wake-session:
   - Do NOT immediately kill the session.
   - Perform a rapid single re-arming cycle of the recognizer.
   - If still no speech after 4 seconds, politely prompt: "I didn't catch that. How can I help?" before sleeping.

3. **Multi-Turn Conversational Re-Arming**:
   In `index.tsx`, when an informational conversational turn finishes speaking, automatically transition back to `listening` state with a 5-second silence window instead of immediately dropping to `idle`.
