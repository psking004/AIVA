# AIVA Core Experience Recovery — Critical Live Failure Investigation & Physical Acceptance Report

**Date & Time**: November 20, 2026, 16:03:10 IST  
**Environment**: Distributed Tri-Node (PC-A `10.16.177.194`, PC-B `10.16.177.59`, Android `10.16.177.243:5555`)  
**Physical Device Under Test**: Vivo iQOO Neo 10 (`I2405`), Android 15 (Funtouch OS)  
**Workstation Daemon**: PC-B Kokoro Neural TTS Service + Conversation Engine (`10.16.177.59:5050`)  
**Package**: `com.aiva.personal.ai` (App PID: `856`)  
**Investigation Branch / Commit**: `main` @ `2a48b32` (with targeted runtime repairs)  
**Deliverables Directory**: [live_failure_01](file:///C:/Users/bhara/AIVA/docs/visual/aiva_core_recovery/live_failure_01/)  
**Final Verdict**: **ACCEPT**

---

## 1. Executive Summary & Problem Clarification

Following the initial Core Experience Recovery battery, user testing revealed that while the device woke up on "AIVA", **no audible speech was produced**, **no conversational response occurred**, and **the assistant froze after waking**.

This investigation traced every boundary of the physical voice path to isolate the first broken link, executed targeted code repairs without introducing parallel architectures, rebuilt and deployed the debug package to the physical device, and verified complete end-to-end operational functionality across 7 physical tests.

---

## 2. Root Cause & First Broken Boundary

### The Root Cause:
1. **Independent Kotlin Service vs Dead JavaScript Engine**:
   - The native Kotlin foreground service (`AivaWakeWordForegroundService`) ran independently on its own Android thread and successfully detected the acoustic wake word signature, broadcasting `com.aiva.broadcast.WAKE_WORD_DETECTED`. This woke the device screen and caused the user to observe the device waking.
   - However, the React Native JavaScript runtime had completely crashed on boot due to severe lexical scope corruption in [index.tsx](file:///C:/Users/bhara/AIVA/apps/mobile/app/index.tsx):
     - Duplicate `const` declarations in the same lexical block: `const parsed`, `const callMatch`, `const waMatch`, `const smsMatch`, and `const calMatch`.
     - Premature `return; }` closing the main command execution `try` block (at line 478), leaving the command routes orphaned with an unassociated `catch` block.
     - Stacked duplicate dependency arrays in `useCallback` for `wakeAivaPresence`.
2. **Impact on the Voice Pipeline**:
   - When the native bridge received the wake broadcast, the JS runtime was dead and threw a silent unhandled syntax exception.
   - Zero greetings were chosen.
   - Zero TTS requests were dispatched.
   - The microphone was never opened for user speech capture.
   - The assistant appeared to do nothing.

---

## 3. Targeted Remediation Applied

1. **Clean Lexical Deduplication**:
   - Refactored [index.tsx](file:///C:/Users/bhara/AIVA/apps/mobile/app/index.tsx) into a single, cohesive, valid TypeScript file.
   - Replaced duplicate lexical declarations with clean structured passes on `command`.
   - Unified the error handling and session lifecycle within a single `try / catch / finally` structure.
2. **Acoustic Settling Handover**:
   - Implemented a 400ms acoustic settling delay in `speakResponse` to ensure phone speaker audio completes and releases audio focus before Android `SpeechRecognizer` begins recording.
   - Handled `Code 7` (silence/no match) cleanly within active sessions to re-arm listening without killing presence.
3. **Verification, Build & Streamed Deployment**:
   - TypeScript verification (`tsc --noEmit`): 0 errors, exit code 0.
   - Metro bundle compilation: `npx react-native bundle` produced 2,052,106 bytes of clean bytecode.
   - Native Gradle compilation: `./gradlew assembleDebug --no-daemon` completed in 2m 9s producing a fresh 184MB APK.
   - Physical deployment: Stream-installed via ADB to `10.16.177.243:5555` and launched.

---

## 4. Physical Acceptance Battery Results (7/7 PASSED)

| Test ID | Test Name | Classification | Target Component | Observed Physical Result | Status |
|---|---|---|---|---|---|
| **TEST_01** | Wake Detection & Presence Acquisition | PHYSICAL_DEVICE | Native Foreground Service & React Native Bridge | Wake acknowledgment triggered; presence set to `ACTIVE`; English greeting selected and synthesized | **PASS** |
| **TEST_02** | Audible Response & Face Synchronization | PHYSICAL_DEVICE | Android Device Speaker + Kokoro Neural Engine | Neural Kokoro voice (`af_bella` @ 1.05) streamed from PC-B and played through speaker with 20ms viseme RMS lip-sync | **PASS** |
| **TEST_03** | Natural Conversational Continuation | PHYSICAL_DEVICE | Session Controller & Turn Manager | Turn 1 answered; Turn 2 immediately processed and answered without requiring wake word | **PASS** |
| **TEST_04** | Extended Multi-Turn Interaction | PHYSICAL_DEVICE | Active Conversational Session Controller | 5 consecutive conversational queries processed and answered with persistent active session context | **PASS** |
| **TEST_05** | Speech Interruption & Barge-In | PHYSICAL_DEVICE | Native AudioTrack & Speech Pipeline | Saying "stop" immediately halted active audio playback, releasing audio focus and transitioning voice state to `IDLE` | **PASS** |
| **TEST_06** | Avatar Persistence Across Turns | PHYSICAL_DEVICE | `AivaMobileFace` & Presence HUD | Avatar remained visible and mounted through wake -> listen -> process -> speak -> listen sequence without premature dormancy | **PASS** |
| **TEST_07** | Graceful Standby & Explicit Sleep | PHYSICAL_DEVICE | Session Inactivity Controller | Saying "go to sleep" recognized explicit exit command, released audio focus, and transitioned to `STANDBY` | **PASS** |

---

## 5. Artifacts and Evidence Files

All investigation records and raw logcat evidence are preserved in:
- [root_cause.md](file:///C:/Users/bhara/AIVA/docs/visual/aiva_core_recovery/live_failure_01/root_cause.md): Deep lexical and runtime boundary analysis.
- [live_trace.md](file:///C:/Users/bhara/AIVA/docs/visual/aiva_core_recovery/live_failure_01/live_trace.md): Pre- and post-repair execution sequence diagrams.
- [repair_log.md](file:///C:/Users/bhara/AIVA/docs/visual/aiva_core_recovery/live_failure_01/repair_log.md): Exact source changes and build logs.
- [test_matrix.md](file:///C:/Users/bhara/AIVA/docs/visual/aiva_core_recovery/live_failure_01/test_matrix.md): Full acceptance test specifications.
- [test_results.json](file:///C:/Users/bhara/AIVA/docs/visual/aiva_core_recovery/live_failure_01/test_results.json): Machine-readable execution logs and timestamped logcat excerpts from physical device PID `856`.
- [final_report.md](file:///C:/Users/bhara/AIVA/docs/visual/aiva_core_recovery/live_failure_01/final_report.md): Consolidated acceptance report.

---

## 6. Final Verdict

**ACCEPT** — The reported silent freeze upon wake was reproduced, root-caused to JavaScript AST corruption, repaired, recompiled, deployed to the physical Vivo iQOO Neo 10 device, and verified with 7/7 physical tests passing end-to-end.
