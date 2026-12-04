# Root Cause Investigation: Android Wake-Only Failure & Silent Assistant

## 1. Executive Summary

During real-world user testing following the Core Experience Recovery, AIVA exhibited a catastrophic failure:
- The physical device woke upon hearing the wake word ("AIVA").
- No conversational response was produced.
- No audible speech was emitted.
- The assistant appeared to freeze and do nothing after waking.

This investigation identifies the exact boundary failure and underlying root causes that created this disconnect.

---

## 2. Failure Boundary Breakdown

Tracing the end-to-end voice path:
1. **Wake-Word Detection (Native Kotlin)**: `AivaWakeWordForegroundService` -> **FUNCTIONAL**. The native foreground service continuously processes audio and detects "AIVA", broadcasting `com.aiva.broadcast.WAKE_WORD_DETECTED`.
2. **Native Event Bridge to JS**: `AivaWakeWordModule` -> **BROKEN AT JS RUNTIME**. The broadcast receiver attempted to emit events to the React Native JavaScript context, but the JS thread was stalled/crashed.
3. **React Native JS Application Lifecycle**: `apps/mobile/app/index.tsx` -> **FATAL RUNTIME CORRUPTION**.
   - Multiple duplicate `const` declarations were merged into `handleProcessVoiceCommand` in the same lexical scope:
     - `const parsed = parseAivaVoiceCommand(clean);` vs `const parsed = parseAivaVoiceCommand(command);`
     - `const callMatch = clean.match(...)` vs `const callMatch = command.match(...)`
     - `const waMatch = clean.match(...)` vs `const waMatch = command.match(...)`
     - `const smsMatch = ...` (declared 3 separate times)
     - `const calMatch = ...` (declared 3 separate times)
   - Premature closure of the command execution `try` block (at line 478) leaving the entire second half of the command dispatcher outside any `try` block with an orphaned `catch (err: any)`.
   - Mismatched `useEffect` subscriptions and double-nested dependency arrays in `useCallback` for `wakeAivaPresence`.
4. **Resulting Behavior**:
   - In strict JavaScript execution, duplicate `const` declarations in the same block scope throw a `SyntaxError: Identifier has already been declared`.
   - The React Native JS engine encountered this fatal error during bundle evaluation / command dispatch.
   - The native Android foreground service remained alive (explaining why the device woke up and why ADB reported the Linux PID running), but the JavaScript application was non-functional.
   - Consequently:
     - Zero wake greetings were triggered.
     - Zero speech synthesis (TTS) calls were made.
     - The microphone for command recognition was never opened.
     - No conversational turn could proceed.

---

## 3. Secondary Defect: Speech-to-Speech Microphone Contention

Even when the JS engine is operational:
- When AIVA speaks an acknowledgment greeting (e.g., "All ears! Tell me what's on your mind."), opening the microphone prematurely causes Android's `SpeechRecognizer` to capture the phone speaker's own output or encounter an `AUDIOFOCUS_LOSS` conflict.
- The `speakResponse` method required strict chaining with an acoustic settling delay (minimum 400ms) ensuring:
  1. TTS audio finishes playing completely.
  2. Audio focus is transitioned from playback to recording.
  3. Wake-word foreground detector is paused so it does not compete for `AudioRecord` hardware buffers.
  4. Android `SpeechRecognizer` is started cleanly in active multi-turn session mode.

---

## 4. Verification Evidence

- Logcat inspection of the running process revealed complete silence from `ReactNativeJS` during wake events.
- TypeScript compiler verification (`tsc --noEmit`) caught:
  - `error TS1472: 'catch' or 'finally' expected.`
  - `error TS1005: ',' expected.`
  - `error TS1128: Declaration or statement expected.`
- Once `apps/mobile/app/index.tsx` was rewritten cleanly with deduplicated lexical bindings and valid try/catch blocks, `tsc --noEmit` passed with exit code 0.
