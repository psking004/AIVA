# AIVA Live Operational Failure 02: Root Cause Analysis

## Investigation Objective
Investigate and resolve the critical user-observed failure:
**WAKE WORD → GREETING AUDIBLE → CONVERSATION STOPS WORKING**

---

## Executive Summary
Prior to this remediation, AIVA was capable of detecting the wake word and playing an audible greeting chime or voice prompt. However, immediately after the greeting concluded, the assistant ceased responding to further spoken commands. If the user spoke, no speech was captured, no action was executed, and the conversational session silently died.

Real-device logcat analysis on the physical hardware (Vivo iQOO Neo 10, IP `10.16.177.243:5555`) revealed three interrelated root causes in the native Android audio lifecycle and React Native session state machine.

---

## Detailed Root Causes

### 1. Hardware Microphone Resource Contention (AudioRecord vs SpeechRecognizer)
In Android's AudioFlinger HAL, two separate components were attempting to capture audio simultaneously from the hardware microphone:
1. `AivaWakeWordForegroundService`: Runs an ongoing `AudioRecord` thread sampling at 16,000 Hz for Porcupine/TwoStage wake-word detection.
2. `AivaVoiceModule` / `SpeechRecognizer`: Uses Android's Google SpeechRecognizer service (`com.google.android.tts.service.GoogleTTSRecognitionService` / `SodaSpeechRecognizer`), which binds to audio source `VOICE_RECOGNITION` (`inputSource 6`).

**The Race Condition:**
In `AivaVoiceModule.kt`, both `playAudioFileInternal` (line 591) and `releaseSpeechRecognizer` (line 283) had post-delayed callbacks automatically invoking `resumeWakeWordService()` upon completion of any playback or recognition cycle. 

When the wake greeting finished playing, native Kotlin called `resumeWakeWordService()`, which instructed `AivaWakeWordForegroundService` to immediately instantiate `AudioRecord` and start recording. Concurrently, React Native received `onTtsDone` and invoked `startListening()`. 

Because `AudioRecord` had already bound to the physical microphone, `SpeechRecognizer` suffered an audio focus and buffer starvation collision. As recorded in logcat:
```text
11-20 16:11:48.451 I/AivaVoiceModule: SpeechRecognizer: onReadyForSpeech - listening begins
11-20 16:11:48.894 I/AivaVoiceModule: SpeechRecognizer: onBeginningOfSpeech - speech detected
11-20 16:11:50.461 I/AivaVoiceModule: SpeechRecognizer: onPartialResults: 'open'
11-20 16:11:53.583 I/AivaVoiceModule: SpeechRecognizer: onEndOfSpeech
11-20 16:11:53.712 W/AivaVoiceModule: SpeechRecognizer onError: code=7 (No speech recognized)
11-20 16:11:53.959 I/AivaWakeWordService: AudioRecord initialized and recording successfully
```
`AudioRecord` stole microphone priority, causing Google SpeechRecognizer to abort with `onError: code=7`.

---

### 2. Broken Session Re-Arming on Silence Timeout (Code 7)
Android `SpeechRecognizer` is by design a single-shot recognizer. When a listening window experiences silence or hesitating user speech, it naturally terminates with `onError: code=7 (ERROR_NO_MATCH)`.

In `apps/mobile/src/services/voice/voice.service.ts`:
```typescript
if (code === 7 || code === 8) {
  console.log(`[AIVA Voice] Code ${code} (No match / silence / busy). Resetting to IDLE cleanly.`);
  this.setState('IDLE');
  return;
}
```
`voice.service.ts` mapped code 7 to state `'IDLE'`.

In `apps/mobile/app/index.tsx`, the logic intended to keep listening during active sessions was placed inside `else if (state === 'ERROR')`. Because code 7 was reported as `'IDLE'` rather than `'ERROR'`, the re-arming block was bypassed entirely. In `else if (state === 'IDLE')`, the session manager took no action when `sessionActiveRef.current === true`. As a result, the microphone remained permanently closed, SpeechRecognizer was destroyed, and AIVA sat completely deaf while the 9-second session inactivity timer elapsed.

---

### 3. Discarded Partial Speech Transcripts on Recognition Timeout
When a user spoke a command (such as *"open notes"*), `SpeechRecognizer` emitted partial transcripts (`onPartialResults: 'open'`). If the user paused briefly before finishing the sentence, Google SpeechRecognizer timed out and triggered `onError: code=7`.

`voice.service.ts` previously wiped the state and dropped the accumulated partial text. The user's spoken intent was discarded, and no command was ever dispatched to `handleProcessVoiceCommand`.

---

## Technical Remediation Architecture

### Fix 1: Session-Locked Wake-Word Suppression in Native Kotlin
Added `@Volatile private var isSessionActive = false` and exposed `@ReactMethod fun setSessionActive(active: Boolean)` in `AivaVoiceModule.kt`.

In `resumeWakeWordService()`:
```kotlin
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
```
Throughout the entire multi-turn conversational session (`isSessionActive == true`), `AivaWakeWordForegroundService` is strictly prevented from starting `AudioRecord`. The microphone is completely reserved for `SpeechRecognizer`. Wake-word listening only resumes when the conversation explicitly ends via inactivity timeout (9s) or user exit directive.

---

### Fix 2: Continuous Active-Session Re-Arming in React Native
In `apps/mobile/app/index.tsx`, updated the `aivaVoiceService.subscribe` handler:
```typescript
} else if (state === 'IDLE') {
  speakingEndTimeRef.current = Date.now();
  if (!sessionActiveRef.current) {
    isProcessingRef.current = false;
    setFaceState('IDLE');
    scheduleDormancy(2000);
  } else if (!isProcessingRef.current) {
    console.log('[AIVA Session] Voice state became IDLE during active session. Re-arming SpeechRecognizer...');
    setTimeout(async () => {
      if (sessionActiveRef.current && voiceStateRef.current === 'IDLE' && !isProcessingRef.current) {
        setVoiceState('LISTENING');
        setFaceState('LISTENING');
        try {
          await aivaVoiceService.startListening();
        } catch (e: any) {
          console.warn('[AIVA Session] Re-arm startListening error:', e?.message || e);
        }
      }
    }, 250);
  }
}
```
Whenever `SpeechRecognizer` finishes a single-shot turn or times out on silence, the system settles for 250ms and immediately re-arms `startListening()`. The user can speak at any time during the 9-second window without needing to repeat the wake word.

---

### Fix 3: Partial Transcript Salvage on Code 7
In `apps/mobile/src/services/voice/voice.service.ts`:
```typescript
if ((code === 7 || code === 8) && this.lastPartialTranscript.trim().length > 0) {
  const salvaged = this.lastPartialTranscript.trim();
  console.log('[AIVA Voice] Salvaged partial transcript on code', code, ':', salvaged);
  this.lastPartialTranscript = '';
  handleFinal({ text: salvaged, isFinal: true });
  return;
}
```
If recognition times out after capturing partial speech, the recognized text is salvaged and committed as a final transcript rather than discarded.
