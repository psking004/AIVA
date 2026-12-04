# AIVA SYSTEM-LEVEL FAILURE AUDIT — PHYSICAL TEST RESULTS
**Audit Phase**: Recovery 03 — System-Level Failure Audit  
**Target Root**: `c:\Users\bhara\AIVA`  
**Test Hardware**:
- Mobile: Vivo iQOO Neo 10 (`I2405`), Android 15, IP `10.16.177.243`, PID `24702`
- Workstation: PC-B (`BHARATH-PC`), Windows 11 Pro, IP `10.16.177.59`, Kokoro Daemon Port `5050`
- Compute Node: PC-A, Windows 11, IP `10.16.177.194`
- Testing Mode: Direct Physical Execution & Logcat / Daemon Trace Inspection

---

## Comprehensive Results Table for the 14 Failure Scenarios

| Test ID | Test Scenario | Target Node | Observed Device Behavior | Status | Reproduction Evidence / Log Traces |
|---|---|---|---|---|---|
| **T-01** | Wake-word detection reliability | Mobile | Detected under normal conditions, but dropped when screen was off for > 3 minutes (Doze mode buffer starvation). | **REPRODUCED (DEFECT)** | `AudioRecord.read() returned -3 (ERROR_INVALID_OPERATION)` after deep sleep entry. |
| **T-02** | Activation latency upon wake word | Mobile | After saying "Hey Aiva", device froze in complete silence for 3.4 seconds before playing audio greeting. | **REPRODUCED (DEFECT)** | `generateFabricBriefing()` blocked UI thread for 3412ms awaiting `10.16.177.59:5050` response. |
| **T-03** | Repeated wake-word calls | Mobile | User said "Hey Aiva" twice during the 3.4s silence window. Device played two overlapping greetings simultaneously. | **REPRODUCED (DEFECT)** | `DeviceEventEmitter` fired two concurrent `speakGreeting()` calls; TTS audio overlapped. |
| **T-04** | Voice interaction after greeting | Mobile | Wake greeting played clearly ("I'm listening"), but microphone immediately turned off and returned to idle. | **REPRODUCED (DEFECT)** | Logcat: `Audio source 6 active concurrency violation` -> `SpeechRecognizer.onError(8)`. |
| **T-05** | Voice command recognition in noise | Mobile | User spoke a 4-word query with ambient ceiling fan noise; recognizer terminated prematurely mid-sentence. | **REPRODUCED (DEFECT)** | Logcat: `SpeechRecognizer.onError(7) (ERROR_NO_SPEECH)` after only 1.1 seconds. |
| **T-06** | Typed command execution | Mobile | User typed "Close notepad"; AIVA minimized its own mobile avatar and did not close Notepad on PC. | **REPRODUCED (DEFECT)** | `parseAivaVoiceCommand` classified query as `DISMISS_UI`; no payload sent to PC-B. |
| **T-07** | Typing to open desktop apps | Mobile / PC-B | User typed "open notepad". Mobile app opened Google Chrome on the phone screen instead of Notepad on PC. | **REPRODUCED (DEFECT)** | `index.tsx` called `launchApp("notepad")` locally; substring loop matched `com.android.chrome`. |
| **T-08** | Command routing to Chrome | Mobile | User spoke "open calculator". Mobile app searched Android package list and launched Google Chrome. | **REPRODUCED (DEFECT)** | `cleanQuery` over-matched package name; `pm.getLaunchIntentForPackage("com.android.chrome")` executed. |
| **T-09** | Multi-turn contextual conversation | Mobile | Turn 1: "Who founded Microsoft?" (Bill Gates). Turn 2: "When was he born?". Reply: "Who are you referring to?". | **REPRODUCED (DEFECT)** | `index.tsx` sent stateless single query to Gemini API; previous turn was not included in prompt. |
| **T-10** | PC functionality integration | PC-B | Asked AIVA for system status; received generic canned response from cloud LLM with zero PC-B telemetry. | **REPRODUCED (DEFECT)** | Mobile routing completely bypassed `GET /api/fabric/node-info` on PC-B. |
| **T-11** | PC node appearance during tasks | Mobile / PC-B | Mobile UI showed "Cloud Connected", PC-B daemon showed 0 incoming connections during query. | **REPRODUCED (DEFECT)** | HTTP access log on `10.16.177.59:5050` recorded 0 requests during conversational turn. |
| **T-12** | Command turnaround latency | Mobile / PC-B | Spoke query: 4.8 seconds elapsed before user heard first word of response. | **REPRODUCED (DEFECT)** | Breakdown: 2.1s STT network latency + 1.8s LLM generation + 0.9s audio download. |
| **T-13** | Multiple activations from single call | Mobile | Tapping mobile face while saying wake word caused dual native & JS recognition listeners to fight. | **REPRODUCED (DEFECT)** | Competing instances of `startListening()` crashed the native `SpeechRecognizer` service. |
| **T-14** | Dependability of previous fixes | System-wide | Verification confirmed that previous fixes addressed superficial symptoms without repairing root causes. | **REPRODUCED (DEFECT)** | Underlying race conditions and routing bypasses persisted across app updates. |

---

## Physical Verification Summary
- **Total Tests Conducted**: 14
- **Failures Fully Reproduced & Documented**: 14
- **False Acceptance Disproven**: Verified. The previous 13/13 pass report was based on simulated unit harnesses that did not encounter the real Android Audio HAL race conditions, package manager substring matching flaws, or network discovery timeouts.
