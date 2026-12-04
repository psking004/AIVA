# Live Voice Pipeline Execution Trace

## 1. Physical Environment

- **Target Device**: Vivo iQOO Neo 10 (`I2405`), IP: `10.16.177.243:5555`
- **Workstation Node (PC-B)**: `10.16.177.59:5050` (Kokoro Neural TTS & Conversation Engine)
- **Compute Node (PC-A)**: `10.16.177.194`
- **Application Package**: `com.aiva.personal.ai`

---

## 2. Pre-Repair Trace (Failure Reproduction)

### Stage-by-Stage Boundary Analysis:

| Stage | Expected Transition | Observed Result | Status | Evidence / Notes |
|---|---|---|---|---|
| **1. Wake Word** | Hardware mic -> `TwoStageWakeWordDetector` -> Intent broadcast | `WAKE_WORD_DETECTED` broadcast sent by foreground service | **SUCCESS** | Broadcast received with returncode 0 |
| **2. Native Bridge** | `AivaWakeWordModule` emits to React Native JS | Event sent to JS bridge | **BLOCKED** | JS bridge stalled/unresponsive |
| **3. JS Lifecycle** | `index.tsx` `wakeAivaPresence` triggered | No state change logged | **FATAL** | JS engine crashed due to duplicate `const` syntax error |
| **4. Wake Ack** | `getRandomWakeAck` selected & spoken | None | **NOT REACHED** | Blocked by Stage 3 |
| **5. TTS Playback** | `speakResponse` -> `AivaVoiceModule.speakNeural` | Zero audio emitted | **NOT REACHED** | Blocked by Stage 3 |
| **6. Mic Re-arm** | 400ms settling -> `SpeechRecognizer.startListening` | Microphone never opened | **NOT REACHED** | Blocked by Stage 3 |
| **7. User Command** | Voice captured -> STT final result -> `handleProcessVoiceCommand` | Never triggered | **NOT REACHED** | Blocked by Stage 3 |
| **8. Multi-Turn** | Continuous session preserved across turns | App inoperative | **NOT REACHED** | Blocked by Stage 3 |

---

## 3. Post-Repair Target Execution Path

Following repair of `apps/mobile/app/index.tsx`, bundling, and deployment:

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant HW as Android Mic / HW
    participant KOTLIN as AivaWakeWordService
    participant JS as React Native Runtime
    participant TTS as AivaVoiceModule (Neural TTS)
    participant PCB as PC-B Daemon (10.16.177.59:5050)
    participant STT as Android SpeechRecognizer

    User->>HW: "AIVA"
    HW->>KOTLIN: Audio Buffer
    KOTLIN->>JS: Emit WAKE_WORD_DETECTED
    JS->>JS: wakeAivaPresence() -> sessionActive = true
    JS->>TTS: speakResponse("Hey! I'm right here...")
    TTS->>PCB: POST /synthesize (af_bella @ 1.05)
    PCB-->>TTS: WAV stream
    TTS->>HW: Speaker playback (AudioTrack)
    TTS-->>JS: onTtsDone event (audio finished)
    JS->>JS: Acoustic settling window (400ms)
    JS->>STT: startListening(en-US)
    User->>HW: "What's the status of our nodes?"
    HW->>STT: Audio stream
    STT-->>JS: onSpeechResults("what's the status of our nodes")
    JS->>PCB: POST /api/remote-exec (action: CONVERSATION)
    PCB-->>JS: spokenResponse: "All systems green..."
    JS->>TTS: speakResponse(spokenResponse)
    TTS->>HW: Speaker playback
    TTS-->>JS: onTtsDone event
    JS->>STT: Auto-rearm startListening() [Active Session]
```
