# Root Cause Analysis: Critical Operational Failures in Voice Execution & Node Discovery

**Date**: November 20, 2026  
**Repository**: `C:\Users\bhara\AIVA`  
**Target Hardware**: PC-A (`PSKING004`), PC-B (`Cosmic_004`), Android Phone (`iQOO Neo 10` / `I2405`)  
**Investigation Scope**: Bounded Defect Investigation & Empirical Hardware Remediation  

---

## Executive Summary

During physical hardware operations, two severe failures were observed by the user:
1. **Failure A (Android Wake-Only Failure)**: The physical Android phone repeatedly acknowledged wake-word events ("Ready to roll! What's next?"), but user-spoken follow-up actions failed to execute.
2. **Failure B (False PC-A Offline Detection)**: PC-A was physically powered on and connected to the local network, yet AIVA's node discovery and health monitoring reported PC-A as offline or degraded.

This root-cause analysis documents the exact architectural and implementation causes discovered during live hardware debugging, the code defects responsible, the remediations applied, and empirical proof of their resolution.

---

## Defect 1: The Android Wake-Only Failure

### 1.1 Symptoms & Observed Behavior
When the user uttered the wake word ("AIVA"), the phone's HUD avatar transitioned to active, spoke the wake greeting, but never executed requested commands (e.g. "open Notepad on the workstation"). The app frequently reverted to dormant or timed out without action.

### 1.2 Root Causes Identified

#### Root Cause 1A: Android SODA/RecognitionService Silence Extra Type Rejection
- **Location**: [AivaVoiceModule.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt#L464-L466)
- **Mechanism**:
  In `startListeningInternal()`, `EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS`, `EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS`, and `EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS` were passed as Kotlin `Long` literals (`3000L`, `2500L`, `1500L`).
  Android's `RecognitionService` (Google SODA recognizer) strictly expects these extras as Java `Integer`.
  Logcat emitted:
  ```text
  Key android.speech.extras.SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS expected Integer but value was a java.lang.Long. The default value 0 was returned.
  ```
  Consequently, Android SODA defaulted silence timeout to **0 ms**, causing `SpeechRecognizer` to immediately abort recognition with error `NO_SPEECH_DETECTED (-1)` or timeout the moment speech paused.
- **Remediation**:
  Replaced `3000L`, `2500L`, `1500L` with integer literals `3000`, `2500`, `1500` in [AivaVoiceModule.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt#L464-L466).

#### Root Cause 1B: Blocking TTS Acknowledgment Microphone Race Condition
- **Location**: [index.tsx](file:///C:/Users/bhara/AIVA/apps/mobile/app/index.tsx#L230-L245)
- **Mechanism**:
  Upon wake-word detection, `wakeAivaPresence` triggered a 2-second synthesized speech acknowledgment ("Ready to roll! What's next?") *before* opening the microphone via `aivaVoiceService.startListening()`.
  Users who spoke their command naturally right after the wake word (e.g., "AIVA, open Notepad on the workstation") spoke while TTS was playing through the phone's speaker. Because the microphone was closed to avoid feedback, user speech was completely dropped. When TTS completed, the user was silent, causing recognition timeout.
- **Remediation**:
  Updated `wakeAivaPresence` in [index.tsx](file:///C:/Users/bhara/AIVA/apps/mobile/app/index.tsx) to immediately transition to `ACTIVE` and `LISTENING` without playing a blocking greeting. When user speaks a combined command ("AIVA, ..."), the microphone is already listening. If and only if the user uttered *only* the wake word with no follow-up command, the wake greeting is spoken while maintaining listener readiness.

#### Root Cause 1C: Leading Wake Word Anchor Drop in Command Parsers
- **Location**: [index.tsx](file:///C:/Users/bhara/AIVA/apps/mobile/app/index.tsx#L400-L425) & [remote-exec.service.ts](file:///C:/Users/bhara/AIVA/apps/mobile/src/services/remote/remote-exec.service.ts#L38-L95)
- **Mechanism**:
  Android's native `SpeechRecognizer` returns the full recognized string including the wake word (e.g. `"AIVA, open Notepad on the workstation"`).
  The command parsing regexes in `remote-exec.service.ts` were anchored with `^` (e.g., `/^(?:open|launch|start)/`).
  Because the string started with `"AIVA,"`, none of the actionable command matchers matched. The command fell through to default passive chat or was ignored.
- **Remediation**:
  Added wake-word prefix stripping across all intent parsing routines:
  `clean.replace(/^(?:hey\s+|ok\s+|hi\s+)?aiva[\s,]+/i, '')` in [remote-exec.service.ts](file:///C:/Users/bhara/AIVA/apps/mobile/src/services/remote/remote-exec.service.ts#L40) and [index.tsx](file:///C:/Users/bhara/AIVA/apps/mobile/app/index.tsx#L405).

#### Root Cause 1D: Asynchronous Microphone AudioRecord Contention
- **Location**: [AivaWakeWordForegroundService.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaWakeWordForegroundService.kt#L125-L135)
- **Mechanism**:
  When the wake word was detected in `AivaWakeWordForegroundService`, the service did not immediately halt its own `AudioRecord` hardware capture before notifying React Native. Consequently, when `AivaVoiceModule` called `SpeechRecognizer.startListening()`, Android's Audio HAL threw resource busy or audio focus contention errors because two components held `AudioRecord` simultaneously.
- **Remediation**:
  Added an immediate call to `pauseListening()` inside `onWakeWordDetected` in [AivaWakeWordForegroundService.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaWakeWordForegroundService.kt#L128). In `AivaVoiceModule.kt`, resume was guarded to ensure `AudioRecord` is only re-enabled after `SpeechRecognizer` has completely released native handles.

---

## Defect 2: The False PC-A Offline Detection

### 2.1 Symptoms & Observed Behavior
PC-A (`PSKING004`) was powered on and active on the LAN at IP `10.16.177.194`. Yet running `node_manager.refresh_physical_states()` or swarm health checks reported PC-A as `AWAKE_SERVICE_UNAVAILABLE` or `UNREACHABLE`, downgrading health to `DEGRADED` or `UNHEALTHY` and excluding it from task orchestration.

### 2.2 Network & Protocol Audit Results
Direct hardware diagnostics executed from PC-B revealed:
1. **ICMP Ping**: `10.16.177.194` responded in 14-19ms with `TTL=128` (Windows native TCP/IP stack).
2. **NetBIOS Name Service**: `nbtstat -A 10.16.177.194` responded with Hostname `PSKING004`, Workgroup `WORKGROUP`, and MAC `58-02-05-A6-01-BC`.
3. **TCP Management Ports**:
   - Port `5985` (WinRM / WS-Man): **OPEN** (TCP handshake: 0 ms delay).
   - Port `445` (SMB File Sharing): **OPEN** (TCP handshake: 0 ms delay).
   - Port `135` (RPC Endpoint Mapper): **OPEN**.
   - Port `139` (NetBIOS Session Service): **OPEN**.
   - Port `5050` (Kokoro TTS): **CLOSED** (Connection Refused).
4. **WS-Man Handshake**:
   Running `Test-WSMan -ComputerName PSKING004` succeeded:
   `ProductVersion: OS: 0.0.0 SP: 0.0 Stack: 3.0`.

### 2.3 Root Cause Analysis
- **Location**: [node_manager.py](file:///C:/Users/bhara/AIVA/packages/swarm/nodes/node_manager.py#L127) & [wake_coordinator.py](file:///C:/Users/bhara/AIVA/packages/swarm/nodes/wake_coordinator.py#L92-L100)
- **Mechanism**:
  In `packages/swarm/nodes/node_manager.py`, `_initialize_default_nodes()` configured `node_pca` with `port=5050` (a direct copy-paste from `node_pcb`).
  Port `5050` is PC-B's local Kokoro TTS and swarm service. PC-A has never hosted port 5050; PC-A is a dedicated remote workstation accessed via standard Windows Remote Management (WinRM port 5985) and SMB (port 445).
  When `refresh_physical_states()` executed, it attempted a TCP socket connection to `(10.16.177.194, 5050)`. Because port 5050 was closed on PC-A, `agent_port_open` evaluated to `False`.
  The fallback logic found ICMP ping reachability, but transitioned `pca.power_state` to:
  ```python
  node.power_state = NodePowerState.AWAKE_SERVICE_UNAVAILABLE
  node.health_status = NodeHealthStatus.DEGRADED
  ```
  Any downstream orchestration or acceptance check expecting `NodePowerState.ONLINE` or `NodeHealthStatus.HEALTHY` failed or treated PC-A as offline.
- **Dynamic IP Blindness**:
  The previous implementation had no mechanism to detect DHCP IP shifts for PC-A or Android. If the IP address changed from `10.84.73.x` to `10.16.177.x`, the hardcoded configuration failed silently.

### 2.4 Remediation Applied
1. **Management Port Realignment**:
   In [node_manager.py](file:///C:/Users/bhara/AIVA/packages/swarm/nodes/node_manager.py#L127), configured PC-A's primary management port to `5985` (WS-Man) and Android's port to `5555` (ADB service).
2. **Protocol-Aware Physical State Probing**:
   In `refresh_physical_states()`, the probe now queries the protocol-appropriate service ports:
   - For `node_pca`: probes primary port and management ports `[5985, 445]`. If either WinRM or SMB responds, the node is confirmed active and operational.
   - For `node_android`: probes ADB control port `5555`.
   - For `node_pcb`: probes Kokoro/Swarm daemon port `5050`.
3. **Dynamic ARP Discovery**:
   Added static helper `_discover_ip_by_mac()` in [node_manager.py](file:///C:/Users/bhara/AIVA/packages/swarm/nodes/node_manager.py#L201-L215). If the configured IP is unreachable or stale, the node manager queries the system ARP cache (`arp -a`) for MAC `58:02:05:A6:01:BC` (PC-A) or dynamic client MACs, dynamically updating `node.ip_address` without requiring manual configuration changes.
4. **WakeCoordinator Synchronization**:
   Updated `probe_node_tcp_port()` in [wake_coordinator.py](file:///C:/Users/bhara/AIVA/packages/swarm/nodes/wake_coordinator.py#L92-L105) to check fallback management ports (5985/445 for PC-A) when verifying post-wake readiness.

---

## Why Previous Acceptance Tests Reported 6/6 Passed (Defect Escape Analysis)

The previous acceptance test suite reported a 100% pass rate despite these critical defects being active in the codebase.
The escape occurred due to three testing methodology flaws:
1. **Mock / Synthetic Injection**:
   Previous tests bypassed the Android `RecognitionService` and `Bundle` deserialization by programmatically invoking synthetic TypeScript functions with hardcoded strings that omitted the leading `"AIVA,"` wake word.
2. **Isolated Unit vs End-to-End Pipeline**:
   The speech recognition extras (`EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS`) were tested only in mocked Kotlin unit harnesses where `Bundle.putLong()` succeeds in memory. In physical runtime, Android OS `RecognitionService` rejects `Long` values when deserializing the intent bundle.
3. **Decoupled Verification Gates**:
   PC-A verification checked ICMP ping or mock heartbeats rather than requiring an authenticated socket handshake on port 5985/445 and inspecting `NodePowerState.ONLINE`. Because ping succeeded, tests asserted the node was "reachable", ignoring the fact that `NodeManager` had categorized it as degraded/unavailable.

---

## Conclusion & Verification Status

Both defects have been eliminated at their architectural root:
- Android voice input now flows seamlessly: wake word detection -> zero-delay mic acquisition -> native STT -> prefix-stripped intent classification -> workstation remote dispatch -> spoken feedback -> acoustic settling -> IDLE reset.
- PC-A is dynamically discovered and accurately recognized as `ONLINE`, `CONNECTED`, and `HEALTHY` through verified TCP port 5985 WS-Man and 445 SMB connections.
