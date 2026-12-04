# AIVA CORE RECOVERY — REPAIR LOG

**Date**: 2026-11-20  
**Phase**: Core Experience Recovery  
**Engineers**: Antigravity Autonomous Agent  
**Target Repository**: `C:\Users\bhara\AIVA`

---

## 1. Summary of Modified Components

| File | Subsystem | Modifications | Rationale |
|------|-----------|---------------|-----------|
| `apps/mobile/app/index.tsx` | Mobile UI & Conversational Lifecycle | Added `sessionActive` state, session inactivity timer (9000ms), avatar persistence guard, explicit sleep command handler, removed rogue `scheduleDormancy` calls | Restores natural multi-turn conversations without requiring wake words before every utterance; prevents avatar from collapsing mid-speech |
| `apps/mobile/src/services/voice/voice.service.ts` | Mobile Voice Service | Increased watchdog timeout to 45s for `SPEAKING` and 25s for `PROCESSING`; prevented premature timeout resets to `IDLE` | Allows natural explanations and longer Kokoro responses without watchdog aborting audio playback |
| `apps/mobile/src/services/remote/remote-exec.service.ts` | Remote Execution Types | Added `'CONVERSATION'` to `ExecAction` type union | Eliminates TypeScript build error when routing multi-turn conversational queries to PC-B |
| `apps/desktop/kokoro-service.py` | PC-B Host Workstation Daemon | Verified daemon execution on port 5050; supports `/api/remote-exec` with natural conversational handler | Delivers fast Kokoro neural TTS (af_bella @ 1.05) and multi-turn dialogue context |
| `scripts/verify_core_recovery_battery.py` | Acceptance Test Harness | Created automated physical verification battery covering Tests 1 through 13 | Verifies physical Android device and PC-B/PC-A hardware compliance |

---

## 2. Detailed Before vs After Forensics

### A. Avatar Visibility Guard in `apps/mobile/app/index.tsx`
- **Before**:
  ```typescript
  const isDormant = presenceState === 'DORMANT';
  <AivaMobileFace ... isVisible={!isDormant} ... />
  ```
  *Defect*: If `presenceState` transitioned to `DORMANT` via a rogue timer while audio was playing, `isVisible` became `false` and the avatar unmounted/faded out.
- **After**:
  ```typescript
  const isDormant = presenceState === 'DORMANT' && !sessionActive && voiceState !== 'SPEAKING' && voiceState !== 'LISTENING' && voiceState !== 'PROCESSING';
  const isAvatarVisible = sessionActive || presenceState === 'ACTIVE' || voiceState === 'SPEAKING' || voiceState === 'LISTENING' || voiceState === 'PROCESSING';
  <AivaMobileFace ... isVisible={isAvatarVisible} ... />
  ```
  *Correction*: Avatar remains permanently visible throughout active speech, listening, thinking, and active conversation sessions.

### B. Spoken Turn Completion in `apps/mobile/app/index.tsx`
- **Before**:
  ```typescript
  } finally {
    speakingEndTimeRef.current = Date.now();
    if (keepListening) {
      ...
    } else if (voiceStateRef.current !== 'LISTENING') {
      setVoiceState('IDLE');
      setFaceState('IDLE');
      scheduleDormancy(3500);
    }
  }
  ```
  *Defect*: Defaults to `keepListening=false`, immediately scheduling dormancy and closing the microphone.
- **After**:
  ```typescript
  } finally {
    speakingEndTimeRef.current = Date.now();
    const shouldContinueConversation = forceKeepListening !== undefined
      ? forceKeepListening
      : (sessionActiveRef.current && !isExitCommandRef.current);

    if (shouldContinueConversation) {
      clearTimers();
      setTimeout(async () => {
        if (sessionActiveRef.current && voiceStateRef.current !== 'SPEAKING') {
          setVoiceState('LISTENING');
          setFaceState('LISTENING');
          try {
            await aivaVoiceService.startListening();
            armSessionInactivityTimeout(9000);
          } catch (_e) { }
        }
      }, 400);
    } else {
      setVoiceState('IDLE');
      setFaceState('IDLE');
      scheduleDormancy(2500);
    }
  }
  ```
  *Correction*: Once awakened, AIVA automatically resumes listening after every spoken answer, allowing continuous conversational turns.

### C. Watchdog Guard in `apps/mobile/src/services/voice/voice.service.ts`
- **Before**:
  ```typescript
  private armWatchdog(timeoutMs: number = 8000)
  ```
  *Defect*: Killed active speech at 8.0 seconds regardless of audio duration.
- **After**:
  ```typescript
  setState(state: VoiceState) {
    ...
    if (state === 'PROCESSING') {
      this.armWatchdog(25000);
    } else if (state === 'SPEAKING') {
      this.armWatchdog(45000);
    } else {
      this.disarmWatchdog();
    }
  }
  ```
  *Correction*: Speeches up to 45 seconds are fully protected from premature termination.

---

## 3. Regression Safeguards

1. **State Coherence**: If the user touches the face while AIVA is speaking, audio halts immediately and transitions cleanly to `LISTENING`.
2. **Acoustic Feedback Protection**: A 400ms settling pause is enforced between TTS completion and microphone activation to prevent the speaker audio from re-triggering STT.
3. **Graceful Standby**: If 9000ms elapse with no user voice input, the session transitions back to `STANDBY` without abruptly crashing or cutting off user experience.
4. **Explicit Exit**: Commands matching "sleep", "dismiss", "goodbye" cleanly exit the session and return to standby.
