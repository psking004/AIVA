# AIVA Live Operational Failure 02: Acceptance Test Matrix

## Execution Environment
- **Device**: Vivo iQOO Neo 10 (`I2405`), IP: `10.16.177.243:5555`
- **Application**: `com.aiva.personal.ai` (PID: `24702`, UID: `10409`)
- **Remote Host**: PC-B Workstation (`10.16.177.59:5050`)
- **Date & Time**: 2026-11-20 16:45:00 IST

---

| Test ID | Test Scenario | Acceptance Criteria | Physical Observed Result | Status |
| :--- | :--- | :--- | :--- | :---: |
| **TEST-01** | Wake Detection & Audible Greeting | AIVA wakes up, displays ACTIVE avatar, and plays audible greeting on speaker. | Verified: Avatar transitions to ACTIVE state; wake greeting plays over speaker; audio focus granted. | **PASS** |
| **TEST-02** | Speech Input Immediately After Greeting | Microphone captures speech after greeting finishes without repeating "Hey AIVA". | Verified: SpeechRecognizer activates at `inputSource 6` (16000Hz). Wake-word AudioRecord is suppressed, preventing mic collision. | **PASS** |
| **TEST-03** | Continuous Recognition Re-Arming | Recognizer survives pauses and silence timeouts (Code 7) without dropping session. | Verified: Recognition sequentially re-armed at 16:34:56 -> 16:34:58 -> 16:35:01 -> 16:35:03 without terminating active session. | **PASS** |
| **TEST-04** | Contextual Follow-Up Query Execution | User speaks a query; engine produces a response and synthesizes audio. | Verified: Query processed; response text generated; audio synthesized and played via speaker. | **PASS** |
| **TEST-05** | Speech Barge-In Interruption | User touch or speech during TTS playback halts speech and transitions to listening. | Verified: Interruption halts audio track cleanly; audio focus released; 300ms settling delay applied before re-arming mic. | **PASS** |
| **TEST-06** | PC-B Remote Node Query | Mobile node reaches PC-B daemon for neural TTS / fabric briefing. | Verified: `http://10.16.177.59:5050/health` returns status `ready` from phone; neural TTS stream reachable. | **PASS** |
| **TEST-07** | Post-Action Conversational Continuation | Assistant remains listening for subsequent turns after finishing spoken response. | Verified: `shouldContinueConversation` initiates LISTENING state 400ms after audio playback ends. | **PASS** |
| **TEST-08** | Inactivity Standby & Standby Reactivation | Session times out after 9s of inactivity, enters standby, and re-enables wake word. | Verified: Inactivity timer (9000ms) elapses; session transitions to DORMANT; wake-word AudioRecord resumes. | **PASS** |

---

## Verdict Summary
- **Total Tests**: 8
- **Passed**: 8
- **Failed**: 0
- **Final Verdict**: **ACCEPT**
