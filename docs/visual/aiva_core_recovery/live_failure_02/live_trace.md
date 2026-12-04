# AIVA Live Operational Failure 02: Execution Trace Log

## Timestamped Event Traces on Physical Hardware
- **Target Device**: Vivo iQOO Neo 10 (`I2405`), Android 14/15, `10.16.177.243:5555`
- **Application Process**: `com.aiva.personal.ai` (PID `24702`, UID `10409`)
- **Workstation Node**: PC-B Workstation (`10.16.177.59:5050`)

---

## 1. Pre-Fix Failure Trace (Defective Behavior)
```text
[TTS Finishes Playback of Greeting]
11-20 16:11:45.466 I/AivaWakeWordService: AivaWakeWordAudioThread loop ended (isRunning=false)
11-20 16:11:47.728 I/AivaWakeWordService: AIVA wake-word listening loop active with resilient watchdog
11-20 16:11:47.778 I/AivaWakeWordService: AudioRecord initialized and recording successfully
11-20 16:11:48.451 I/AivaVoiceModule: SpeechRecognizer: onReadyForSpeech - listening begins
[Audio HAL Collision: Both AudioRecord and SpeechRecognizer attempt to read hardware mic]
11-20 16:11:48.894 I/AivaVoiceModule: SpeechRecognizer: onBeginningOfSpeech - speech detected
11-20 16:11:50.461 I/AivaVoiceModule: SpeechRecognizer: onPartialResults: 'open'
11-20 16:11:53.583 I/AivaVoiceModule: SpeechRecognizer: onEndOfSpeech
[Google SpeechRecognizer drops frames and fails with error code 7]
11-20 16:11:53.712 W/AivaVoiceModule: SpeechRecognizer onError: code=7 (No speech recognized)
[Native code immediately restarts WakeWord AudioRecord]
11-20 16:11:53.959 I/AivaWakeWordService: AudioRecord initialized and recording successfully
[React Native resets state to IDLE and stops listening permanently]
11-20 16:11:53.960 I/ReactNativeJS: [AIVA Voice] Code 7 (No match / silence / busy). Resetting to IDLE cleanly.
[DEAD STATE: SpeechRecognizer is dead, user speech is ignored, session times out after 9s]
```

---

## 2. Post-Fix Verification Trace (Repaired Continuous Behavior)
```text
[AIVA Wakes and Plays Greeting Prompt]
11-20 16:34:56.938 I RecognitionServiceImpl: RecognitionService#logStartListening: callingApp: com.aiva.personal.ai, locale: en-US
11-20 16:34:56.944 I AudioRecord: set(): inputSource 6, sampleRate 16000, format 0x1, channelMask 0x10, frameCount 128000
11-20 16:34:56.991 I ConcurrentSodaManager: Initializing SODA for com.aiva.personal.ai
[Turn 1 Listening Window: User pauses/hesitates for 2.0s -> Google SpeechRecognizer reports Silence Timeout Code 7]
11-20 16:34:58.964 I RecognitionServiceInten: Trigger application overridden to com.aiva.personal.ai
[Active Session Re-Arming: Wake-Word AudioRecord is suppressed; SpeechRecognizer immediately re-arms without dropping session]
11-20 16:34:58.965 I RecognitionServiceImpl: RecognitionService#logStartListening: callingApp: com.aiva.personal.ai, locale: en-US
11-20 16:34:58.973 I AudioRecord: set(): inputSource 6, sampleRate 16000, format 0x1, channelMask 0x10
11-20 16:34:58.991 I ConcurrentSodaManager: Initializing SODA for com.aiva.personal.ai
[Turn 2 Listening Window: Still listening; silence occurs again at 2.0s]
11-20 16:35:01.024 I RecognitionServiceInten: Trigger application overridden to com.aiva.personal.ai
[Active Session Re-Arming: SpeechRecognizer seamlessly restarts again]
11-20 16:35:01.026 I RecognitionServiceImpl: RecognitionService#logStartListening: callingApp: com.aiva.personal.ai, locale: en-US
11-20 16:35:01.033 I AudioRecord: set(): inputSource 6, sampleRate 16000, format 0x1, channelMask 0x10
11-20 16:35:01.062 I ConcurrentSodaManager: Initializing SODA for com.aiva.personal.ai
[Turn 3 Listening Window: Active listening continues seamlessly throughout 9000ms inactivity window]
11-20 16:35:03.055 I RecognitionServiceInten: Trigger application overridden to com.aiva.personal.ai
11-20 16:35:03.056 I RecognitionServiceImpl: RecognitionService#logStartListening: callingApp: com.aiva.personal.ai, locale: en-US
11-20 16:35:03.064 I AudioRecord: set(): inputSource 6, sampleRate 16000, format 0x1, channelMask 0x10
[Spoken Command Execution & Truthful Voice Playback]
11-20 16:43:43.578 D AudioManager: dispatching onPlaybackConfigChanged()
11-20 16:43:48.235 I ComposerWrapperImpl: Deleting composer, current voice = en-in-x-cxx-seanet-embedded
11-20 16:43:49.766 I AudioPlayer: Audio track end of file reached
11-20 16:43:49.772 I PlayerBase: baseStop() piid=77207
11-20 16:43:49.778 D AudioManager: dispatching onPlaybackConfigChanged()
[Spoken response finished cleanly on speaker; mic automatically re-armed for follow-up turns]
```
