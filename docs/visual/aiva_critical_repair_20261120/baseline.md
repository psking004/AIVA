# Baseline System State & Failure Reproduction

**Date:** 2026-11-20T13:55:00+05:30  
**Repository:** `C:\Users\bhara\AIVA`  
**Git Baseline Commit:** `2a48b32bc9e1ead86843eca56d621556e647f667` (branch `main`)  
**Mission:** Investigate, reproduce, diagnose, repair, and physically verify:
1. Android Wake-Only Failure (Repeated wake acknowledgments with zero action execution)
2. PC-A False Offline Detection (PC-A physically online and responsive, yet reported offline)

---

## 1. Environment & Node Topology Baseline

### PC-B (Primary Workstation Coordinator)
- **Hostname:** `Cosmic_004`
- **Operating System:** Windows 11 Build 26200
- **IPv4 Address:** `10.16.177.59` (Interface: `Wi-Fi`)
- **AIVA Services:** Kokoro TTS / Audio Daemon (PID `40868`, Port `5050`, Status `ONLINE`)
- **Audio Capture Hardware:** `Microphone Array (Intel® Smart Sound Technology for Digital Microphones)`

### PC-A (Remote Dedicated Compute Node)
- **Target IP:** `10.16.177.194`
- **MAC Address:** `58-02-05-A6-01-BC`
- **ICMP Ping:** Responsive (`14ms - 20ms`, TTL=`128`)
- **SMB Port 445:** `OPEN` (Accessible)
- **WS-Man / WinRM Port 5985:** `OPEN` (`Test-WSMan` returns ProductVersion `OS: 0.0.0 SP: 0.0 Stack: 3.0`)
- **Agent Port 5050:** `CLOSED`
- **Defect Discovered:** `DistributedNodeManager` baseline registered `node_pca` with `port=5050`. Because 5050 is closed, the node manager fails the primary agent socket probe and falls back to marking `node_pca` as `AWAKE_SERVICE_UNAVAILABLE` / `DEGRADED`, which previous acceptance scripts falsely treated as an offline node!

### Android Companion Node
- **Device Identity:** `iQOO Neo 10` (Product: `I2405i`, Model: `I2405`, Android 14)
- **ADB Endpoint:** `10.16.177.243:5555`
- **Installed Package:** `com.aiva.personal.ai` (Target SDK 34, Version 1.0.0)
- **Broadcast Receiver:** `com.aiva.action.VOICE_COMMAND` exported
- **Observed Behavior:** Phone speaks "Ready to roll! What's next?" (wake acknowledgment), but subsequent user speech is missed or dropped, leading to `NO_SPEECH_DETECTED` and premature dormancy.

---

## 2. Active Network Neighbors

```
Interface: 10.16.177.59
  Internet Address      Physical Address      Type
  10.16.177.21          34-1c-f0-a4-c0-71     dynamic
  10.16.177.92          34-1c-f0-83-98-01     dynamic
  10.16.177.194         58-02-05-a6-01-bc     dynamic (PC-A: WinRM 5985 / SMB 445)
  10.16.177.243         1a-50-63-d4-0c-93     dynamic (Android Phone)
```

---

## 3. Immediate Failure Hypotheses

1. **Failure A (Android Wake-Only):**
   - In `apps/mobile/app/index.tsx`, `wakeAivaPresence` plays a spoken greeting via `await speakResponse(wakeGreeting)`.
   - `speakResponse` takes 1.5 to 2.5 seconds to play.
   - Microphone recording via `aivaVoiceService.startListening()` is NOT called until AFTER `speakResponse` completes plus an acoustic settling delay (600ms).
   - If the user utters their command naturally with or immediately following the wake word ("AIVA, open Notepad"), the audio is captured while TTS is active (or discarded because microphone is not open yet).
   - By the time `startListening()` actually activates the Android `SpeechRecognizer`, the user has stopped speaking.
   - The native `SpeechRecognizer` detects silence and fires `onError: code=7 (No speech recognized)` / `code=6 (Speech timeout)`.
   - The app transitions back to `IDLE` / `DORMANT` with zero action executed.

2. **Failure B (PC-A False Offline Status):**
   - PC-A (`10.16.177.194`) is physically online and actively responding to ICMP ping, SMB port 445, and WinRM port 5985 (`Test-WSMan` verified).
   - `packages/swarm/nodes/node_manager.py` defines `node_pca` with `port=5050`. Port 5050 is not open on PC-A (port 5050 is the local PC-B Kokoro daemon).
   - `refresh_physical_states()` tests `node.port` (5050), which fails, and sets `power_state = NodePowerState.AWAKE_SERVICE_UNAVAILABLE`.
   - The previous acceptance scripts required `ONLINE` on port 5050, thus falsely claiming PC-A was offline/unreachable on the network.
