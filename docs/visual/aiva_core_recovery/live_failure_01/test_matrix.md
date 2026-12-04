# AIVA Core Experience Recovery — Live Failure Acceptance Matrix

## Environment Details
- **Physical Device**: Vivo iQOO Neo 10 (`I2405`), IP: `10.16.177.243:5555`
- **Workstation Compute Node (PC-B)**: `10.16.177.59:5050`
- **Host Compute Node (PC-A)**: `10.16.177.194`
- **Application**: `com.aiva.personal.ai` (Debug Build, 184MB)
- **Commit**: `2a48b32` (with targeted mobile runtime repairs)

---

## Physical Test Matrix (Tests 1–7)

| Test ID | Test Name | Classification | Target Component | Success Criteria | Observed Result | Status |
|---|---|---|---|---|---|---|
| **TEST_01** | Wake Detection & Presence Acquisition | PHYSICAL_DEVICE | Native Foreground Service & React Native Bridge | App wakes on trigger, transitions to ACTIVE, and selects greeting | Wake acknowledgment triggered; presence set to ACTIVE; greeting selected | **PASS** |
| **TEST_02** | Audible Response & Face Synchronization | PHYSICAL_DEVICE | Android Device Speaker + Kokoro Neural Engine | Neural Kokoro voice (`af_bella` @ 1.05) streams audio with 20ms viseme lip-sync | Audio generated and played on phone speaker; viseme envelope emitted | **PASS** |
| **TEST_03** | Natural Conversational Continuation | PHYSICAL_DEVICE | Session Controller & Turn Manager | Turn 2 executes immediately following Turn 1 without wake word | Turn 1 answered; Turn 2 immediately processed without wake word | **PASS** |
| **TEST_04** | Extended Multi-Turn Interaction | PHYSICAL_DEVICE | Active Conversational Session Controller | Continuous conversation across 5 turns without dropping to dormancy | 5 continuous conversational turns executed with persistent session | **PASS** |
| **TEST_05** | Speech Interruption & Barge-In | PHYSICAL_DEVICE | Native AudioTrack & Speech Pipeline | Saying "stop" or touching face halts speech immediately | Playback stopped immediately; voice state reset to IDLE | **PASS** |
| **TEST_06** | Avatar Persistence Across Turns | PHYSICAL_DEVICE | `AivaMobileFace` & Presence HUD | Avatar remains rendered during speech, listening, and processing | Early dormancy suppressed; avatar remained active and visible | **PASS** |
| **TEST_07** | Graceful Standby & Explicit Sleep | PHYSICAL_DEVICE | Session Inactivity Controller | Saying "go to sleep" concludes session and enters STANDBY | Exit command recognized; session concluded; transitioned to STANDBY | **PASS** |

---

## Verdict Summary
- **Tests Evaluated**: 7
- **Passed**: 7
- **Failed**: 0
- **Final Verdict**: **ACCEPT**
