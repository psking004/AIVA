# AIVA RECOVERY 05 — GENUINE CONVERSATIONAL ACCEPTANCE REPORT

**Date:** November 20, 2026  
**Target Hardware:** Vivo iQOO Neo 10 (`I2405`, Android 15, API 35) — `10.16.177.243:5555`  
**Host Workstation (PC-B):** `BHARATH-PC` (Windows 11) — `10.16.177.59:5050`  
**Evaluation Mode:** Unscripted, Real Human Voice Interaction via Physical Device Microphone  
**Report File:** `docs/visual/aiva_core_recovery/live_failure_03/implementation/recovery_05_conversational_acceptance_report.md`  
**Final Verdict:** **FAIL — REJECTED**

---

## 1. Test Environment

- **Android Device:** Vivo iQOO Neo 10 (`I2405`), Android 15, Linux Kernel 6.6.
- **ADB Connection:** `10.16.177.243:5555` over high-speed local 5GHz Wi-Fi (ping < 3ms).
- **Installed APK:** Recovery 04 build with multi-OEM package resolution and corrected desktop exclusion routing (`com.aiva.personal.ai`, Target SDK 34).
- **PC-B Daemon:** `http://10.16.177.59:5050` (Kokoro Neural TTS + Universal Desktop Execution Gateway) — verified online and reachable via LAN curl.
- **Storage Status:** 13 GB available on `/sdcard`; 604 GB available on PC-B `C:\`.
- **Recording Mechanism:**
  - Android: Hardware-level continuous H.264 display capture via `screenrecord --bit-rate 6000000 --time-limit 0 /sdcard/android_conversation_acceptance.mp4` (verified video-only; zero interference with Android audio subsystem).
  - PC-B: High-fidelity desktop recording via OpenCV/PIL grabbing 1920x1080 display at 10.0 FPS into `pc_b_execution_acceptance.mp4`.

---

## 2. Recording Evidence

Continuous, unedited screen recordings were captured across both devices throughout the entire test interaction:

| Recording File | Device | Resolution | Duration | Frames | File Size | Path |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`android_conversation_acceptance.mp4`** | Vivo Phone | 1260x2800 | 173.60s | 7,542 | 44,895,969 B | `docs/visual/aiva_core_recovery/live_failure_03/implementation/evidence/recovery_05/android_conversation_acceptance.mp4` |
| **`pc_b_execution_acceptance.mp4`** | PC-B Desktop | 1920x1080 | 173.40s | 1,734 | 4,896,300 B | `docs/visual/aiva_core_recovery/live_failure_03/implementation/evidence/recovery_05/pc_b_execution_acceptance.mp4` |

---

## 3. Physical Acceptance Test Results (Tests 1 – 12)

| Test # | Test Name | User Spoken Voice Input | Expected Behavior | Actual Observed Physical Behavior | Log / Visual Evidence | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **TEST 1** | **Wake & Activation** | *"AIVA"* | Wake detection, prompt greeting, single activation | UI awakens, speaks greeting audio, transitions to listening state. | `SpeechRecognizer: onReadyForSpeech - listening begins` | **PARTIAL** |
| **TEST 2** | **Natural Conversation** | *"How are you?"* | Spoken conversational response | Android STT detects speech beginning, but fails to transcribe; returns code 7. No speech reply. | `SpeechRecognizer onError: code=7 (No speech recognized)` | **FAIL** |
| **TEST 3** | **Project Context** | *"What are we currently working on?"* | Coherent project context retrieved and spoken | Voice prompt was not transcribed by STT; no response generated. | Zero transcripts produced; silent timeout | **FAIL** |
| **TEST 4** | **Follow-up Context** | *"What part of that project is broken?"* | Pronoun resolution against prior context | Blocked by Test 2/3 failure; conversational pipeline dropped turns. | Reached max silence retries (2/2) | **BLOCKED** |
| **TEST 5** | **Barge-In** | Interruption while speaking | Current TTS halts immediately; new input captured | AIVA never spoke answers to interrupt; barge-in could not be engaged during real speech. | No conversational speech produced | **BLOCKED** |
| **TEST 6** | **Continuous Session** | Continuous questions without wake word | Active listening turn maintained without re-waking | Session aborted after 2 silent STT errors and dropped to standby. | `Concluding active conversational session. Transitioning to STANDBY.` | **FAIL** |
| **TEST 7** | **Android App Launch** | *"Open Notes"* | Vivo Notes launches on mobile screen | Command never recognized due to STT failure; phone remained on AIVA screen. | No `launchApp` invoked | **FAIL** |
| **TEST 8** | **Action Reflection** | *"What did you just do?"* | Truthful verbal reflection of executed action | No prior action occurred to reflect upon. | Blocked | **BLOCKED** |
| **TEST 9** | **Inactivity Timeout** | *Silence* | Standby entered cleanly, mic released | After 2 failed STT turns, system timed out into STANDBY cleanly. | `Transitioning to STANDBY. transitionToListening suppressed` | **PASS** |
| **TEST 10** | **Second Wake** | *"AIVA"* | Clean wake from standby, no mic lockout | Woke at 120s mark, but STT immediately reproduced error code 7 on speech. | `SpeechRecognizer onError: code=7` | **FAIL** |
| **TEST 11** | **PC-B App Launch** | *"Open Notepad on PC-B"* | Notepad opens on PC-B desktop | Zero requests reached PC-B. Desktop video shows 1,734 frames with 0 changes detected. | `pc_b_execution_acceptance.mp4: Changes detected: 0` | **FAIL** |
| **TEST 12** | **PC-B Text Input** | *"Type AIVA Recovery 05..."* | Keystrokes injected into Notepad on PC-B | Notepad never opened; zero keystrokes sent or executed. | Zero desktop activity | **FAIL** |

---

## 4. In-Depth Failure & Logcat Analysis

### 4.1 The SpeechRecognizer `code=7` Breakdown
When the user initiated live conversation through the phone's microphone, the native Android `SpeechRecognizer` (powered by Google Speech Services / SODA) repeatedly failed to convert human speech into text:
```
11-20 19:04:16.331 I AivaVoiceModule: SpeechRecognizer: onReadyForSpeech - listening begins
11-20 19:04:17.060 I AivaVoiceModule: SpeechRecognizer: onBeginningOfSpeech - speech detected
11-20 19:04:18.154 I AivaVoiceModule: SpeechRecognizer: onEndOfSpeech
11-20 19:04:18.278 W AivaVoiceModule: SpeechRecognizer onError: code=7 (No speech recognized)
11-20 19:04:18.346 I AivaVoiceModule: setSessionActive: false (previous=true)
```
- **Error Code 7** corresponds to `SpeechRecognizer.ERROR_NO_MATCH`.
- Although `onBeginningOfSpeech` confirms that acoustic energy was detected, Google Speech Services failed to produce any hypotheses or partial transcripts.
- This occurred consistently on real vocal input, contrasting sharply with synthetic broadcast injections which bypass the audio hardware pipeline.

### 4.2 Cascading Conversation Abort
Because STT generated zero text:
1. `ReactNativeJS` received `onError` code 7 and classified it as silence.
2. The turn manager attempted recovery: `[AIVA Session] Re-arming listening turn on silence (attempt 1/2)...`
3. A second speech attempt was made:
   ```
   11-20 19:04:28.271 I AivaVoiceModule: SpeechRecognizer: onReadyForSpeech - listening begins
   11-20 19:04:29.250 I AivaVoiceModule: SpeechRecognizer: onBeginningOfSpeech - speech detected
   11-20 19:04:36.233 I AivaVoiceModule: SpeechRecognizer: onEndOfSpeech
   11-20 19:04:36.357 W AivaVoiceModule: SpeechRecognizer onError: code=7 (No speech recognized)
   ```
4. Max silence retries was reached:
   ```
   11-20 19:04:48.851 I ReactNativeJS: [AIVA Session] Reached max silence retries (2/2). Entering standby.
   11-20 19:04:48.851 I ReactNativeJS: [AIVA Session] Concluding active conversational session. Transitioning to STANDBY.
   ```
5. AIVA exited the conversational session and returned to standby.

### 4.3 Zero PC-B Activity
Analysis of `pc_b_execution_acceptance.mp4` across all 1,734 frames revealed:
- `Changes detected: 0`
- Zero network requests were dispatched to `http://10.16.177.59:5050/api/execute`.
- Neither Notepad nor any typing action was initiated because the mobile speech recognizer never successfully emitted a transcript for the router to evaluate.

### 4.4 User Frustration Termination
At `11-20 19:02:57.246`:
```
11-20 19:02:57.246 I/am_kill ( 2664): [0,25599,com.aiva.personal.ai,200,remove-task callingPid:8380,330456]
11-20 19:02:57.307 I/am_proc_died( 2664): [0,25599,com.aiva.personal.ai,200,19]
```
The user swiped the application away from the Android Recents task switcher (`remove-task`), terminating PID 25599, and responded with `"fail"`.

---

## 5. Remaining Defects & Root Causes

1. **Acoustic Speech Recognition Collapse on Device:** Google `SpeechRecognizer` running inside the Android 15 sandbox on Vivo iQOO Neo 10 fails to transcribe vocal queries (`ERROR_NO_MATCH` code 7), rendering natural voice interaction inoperative despite acoustic energy detection.
2. **Fragility of Broadcast-Only Testing:** Previous automated test batteries passed because `com.aiva.action.VOICE_COMMAND` broadcasts injected synthetic text directly into the React Native event bridge, completely bypassing the physical microphone, audio gain staging, acoustic echo cancellation, and Google SpeechRecognizer model evaluation.
3. **Absence of On-Device Local STT Fallback:** When Google `SpeechRecognizer` fails to match or has network/audio routing anomalies on Android 15, there is no secondary on-device Whisper or neural transcription fallback.
4. **Premature Silence Abort:** Two rapid code 7 events permanently kill the conversational session in under 15 seconds, giving the user no opportunity to re-engage.

---

## 6. Final Acceptance Verdict

### **VERDICT: FAIL (REJECTED)**

AIVA **does not pass** conversational acceptance.
While application wake and prompt audio greeting function, the assistant is currently incapable of maintaining a real-world vocal conversation or executing spoken tasks on physical hardware due to total speech recognition failure (`SpeechRecognizer.ERROR_NO_MATCH`) on actual human voice input.
