# AIVA Core Experience Recovery: Baseline Architecture & Failure Inventory

**Date**: November 20, 2026  
**Repository**: `C:\Users\bhara\AIVA`  
**Git Baseline Commit**: `2a48b32bc9e1ead86843eca56d621556e647f667`  
**Target Hardware**:
- Android Phone: `iQOO Neo 10` (`I2405`), Android 16, IP `10.16.177.243:5555`, PID `16084`
- Workstation PC-B: `Cosmic_004`, Windows 11, IP `10.16.177.59:5050`
- Controller PC-A: `PSKING004`, Windows 11, IP `10.16.177.194:5985`

---

## 1. Subsystem Architecture Map

```mermaid
flowchart TD
    subgraph Standby
        WW["WakeWord Service (AivaWakeWordForegroundService.kt)"]
        AR["AudioRecord (16kHz PCM, InputSource 6)"]
        WW -->|Captures Frames| AR
    end

    subgraph Wake & Session Activation
        WWD["Wake Word Detected ('AIVA')"]
        WW -->|Broadcast/Event| WWD
        WWD -->|pauseListening| AR
        WWD -->|emit onWakeWord| RN["React Native App Controller (app/index.tsx)"]
    end

    subgraph Microphone Acquisition & STT
        RN -->|aivaVoiceService.startListening| VM["Native Voice Module (AivaVoiceModule.kt)"]
        VM -->|SpeechRecognizer.startListening| SODA["Android RecognitionService (Google SODA)"]
        SODA -->|onBeginningOfSpeech| SBEG["LISTENING State"]
        SODA -->|onEndOfSpeech / onResults| SRES["PROCESSING State (Transcript)"]
    end

    subgraph Conversation & Execution
        SRES -->|Intent Classification| REC["RemoteExecService / Backend Engine"]
        REC -->|POST /api/remote-exec| PCB["PC-B Workstation Daemon (:5050)"]
        PCB -->|Action / Conversational Spoken Response| TTSGEN["Kokoro Neural TTS / Synthesizer"]
    end

    subgraph Playback & Avatar Synchronization
        TTSGEN -->|Stream WAV / Envelope| RN
        RN -->|SPEAKING State| FACE["Avatar UI (aiva-mobile-face.tsx)"]
        RN -->|playAudioFile / MediaPlayer| MP["Android MediaPlayerNative"]
        MP -->|onDone Callback| ACOUSTIC["Acoustic Settling Window (400ms)"]
        ACOUSTIC -->|Next Turn vs Standby| RN
    end
```

---

## 2. Core Reported UX Failures & Problem Statements

### Failure 1: AIVA sometimes wakes but does not respond
- **Symptom**: Wake-word triggers, avatar lights up, but user speech is never transcribed or answered.
- **Potential Roots**: AudioRecord resource lock between wake-word thread and SpeechRecognizer; recognition service silence timeout misconfiguration; audio focus dropping.

### Failure 2: Conversation does not feel natural / continuous (Single-command trap)
- **Symptom**: User must say "AIVA" before every follow-up question ("What's the weather?" -> "AIVA, what about tomorrow?").
- **Potential Roots**: App immediately transitions to `IDLE` / `DORMANT` as soon as TTS completes or recognizer emits `onEndOfSpeech`. No active conversational session state is maintained across turns.

### Failure 3: Avatar closes/disappears before spoken output finishes
- **Symptom**: The avatar HUD unmounts or shrinks to dormant while audio is still audibly playing through the phone speaker.
- **Potential Roots**: Hardcoded timeout timers in React Native UI (e.g. `setTimeout` to return to `DORMANT`), premature `onSpeechEnd` / `onTtsDone` events emitted before native MediaPlayer finishes, or audio duration calculation mismatch.

### Failure 4: Interruption (Barge-in) failure
- **Symptom**: Speaking while AIVA is talking either fails to interrupt, gets ignored, or crashes the recognition session.
- **Potential Roots**: Microphone muted or audio focus held exclusively during TTS playback; SpeechRecognizer not running during TTS; barge-in signal does not abort native MediaPlayer.

---

## 3. Subsystem Inventory & File References

| Subsystem | Primary Implementation Files | Key Classes / Functions |
| :--- | :--- | :--- |
| **Wake Word** | [AivaWakeWordForegroundService.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaWakeWordForegroundService.kt)<br>[AivaWakeWordModule.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaWakeWordModule.kt) | `AivaWakeWordAudioThread`, `pauseListening()`, `resumeListening()`, `onWakeWordDetected()` |
| **Speech Recognition** | [AivaVoiceModule.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt)<br>[voice.service.ts](file:///C:/Users/bhara/AIVA/apps/mobile/src/services/voice/voice.service.ts) | `startListeningInternal()`, `onResults()`, `onError()`, `releaseSpeechRecognizer()` |
| **Session Controller** | [apps/mobile/app/index.tsx](file:///C:/Users/bhara/AIVA/apps/mobile/app/index.tsx)<br>[remote-exec.service.ts](file:///C:/Users/bhara/AIVA/apps/mobile/src/services/remote/remote-exec.service.ts) | `wakeAivaPresence()`, `handleProcessVoiceCommand()`, `hudMode`, `voiceState` |
| **TTS & Playback** | [kokoro-service.py](file:///C:/Users/bhara/AIVA/apps/desktop/kokoro-service.py)<br>[AivaVoiceModule.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt) | `playAudioFileInternal()`, `MediaPlayerNative`, `extractWavEnvelope()`, `onTtsDone` |
| **Avatar UI** | [aiva-mobile-face.tsx](file:///C:/Users/bhara/AIVA/apps/mobile/src/components/aiva-mobile-face.tsx) | `AivaMobileFace`, `VoiceState` animations, `audioLevel` lip sync |
