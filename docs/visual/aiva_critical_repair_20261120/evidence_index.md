# Evidence Index: Critical Operational Failure Investigation

**Generated**: November 20, 2026  
**Artifact Directory**: `docs/visual/aiva_critical_repair_20261120/`  
**Git Baseline Commit**: `2a48b32bc9e1ead86843eca56d621556e647f667`  

---

## 1. Network & Device Hardware Topology

| Node | Hostname / Model | IP Address | MAC Address | Management Port | Verified State |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **PC-B** | `Cosmic_004` (Windows 11) | `10.16.177.59` | `EC:4C:8C:E0:8B:0C` | `5050` (Kokoro / Swarm) | **ONLINE / HEALTHY** |
| **PC-A** | `PSKING004` (Windows 11) | `10.16.177.194` | `58:02:05:A6:01:BC` | `5985` (WS-Man), `445` (SMB) | **ONLINE / HEALTHY** |
| **Android** | `iQOO Neo 10` (`I2405`) | `10.16.177.243` | `1A:50:63:D4:0C:93` | `5555` (ADB Service) | **ONLINE / HEALTHY** |

---

## 2. Source Code Changes & Diff Locations

| File | Component | Lines Modified | Description |
| :--- | :--- | :--- | :--- |
| [AivaVoiceModule.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt#L464-L466) | Android Voice Native Module | L464-L466 | Changed silence timeout extras from `Long` (`3000L`) to `Int` (`3000`) to prevent Android SODA `NO_SPEECH_DETECTED` crashes. |
| [AivaWakeWordForegroundService.kt](file:///C:/Users/bhara/AIVA/apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaWakeWordForegroundService.kt#L125-L132) | Wake Word AudioRecord Service | L128 | Added immediate `pauseListening()` on detection to avoid mic resource contention. |
| [index.tsx](file:///C:/Users/bhara/AIVA/apps/mobile/app/index.tsx#L230-L245) | Mobile App Root Controller | L230-L245, L405 | Eliminated blocking TTS greeting on wake; immediate microphone open; stripped leading `"AIVA,"` in command handler. |
| [remote-exec.service.ts](file:///C:/Users/bhara/AIVA/apps/mobile/src/services/remote/remote-exec.service.ts#L40-L165) | Mobile Remote Execution Service | L40, L165 | Stripped leading wake words; added optional `"the"` in `locationRegex` (`on the workstation`). |
| [node_manager.py](file:///C:/Users/bhara/AIVA/packages/swarm/nodes/node_manager.py#L127-L230) | Swarm Node Manager | L127, L181, L201-L260 | Set PC-A port to 5985; Android port to 5555; added dynamic ARP discovery `_discover_ip_by_mac()`; added multi-port protocol health probing. |
| [wake_coordinator.py](file:///C:/Users/bhara/AIVA/packages/swarm/nodes/wake_coordinator.py#L92-L115) | WoL Wake Coordinator | L92-L105 | Added fallback probe on management ports (5985/445) for Windows workstation wake verification. |
| [kokoro-service.py](file:///C:/Users/bhara/AIVA/apps/desktop/kokoro-service.py#L2285-L2290) | Workstation Desktop Automation Daemon | L2285-L2290 | Cleaned `app_target` to strip leading launch verbs (`open`, `start`) and trailing location qualifiers (`on the workstation`). |

---

## 3. Physical Test Execution Evidence Log

Results captured from live verification battery: [results.json](file:///C:/Users/bhara/AIVA/docs/visual/aiva_critical_repair_20261120/results.json)

### PC-A Physical Discovery & Health
- **ICMP Ping**: `14-19ms`, `TTL=128`
- **WS-Man TCP Port 5985**: **CONNECTED** (code 0)
- **SMB TCP Port 445**: **CONNECTED** (code 0)
- **NodeManager Power State**: `NodePowerState.ONLINE`
- **NodeManager Health Status**: `NodeHealthStatus.HEALTHY`
- **WakeCoordinator Probe**: `True`
- **Classification**: `VERIFIED PHYSICAL`

### Test A1: Conversational Input
- **Spoken Utterance**: `"AIVA, how are you?"`
- **Execution Path**: Android Broadcast -> PC-B Kokoro Daemon `/api/remote-exec` -> Conversational Engine -> Kokoro Neural TTS -> Android Speaker
- **Spoken Response**: *"PC-B host workstation is online and fully operational. Kokoro TTS, Whisper STT, and desktop daemons are healthy."*
- **Side Effect Check**: 0 desktop processes spawned.
- **Classification**: `VERIFIED PHYSICAL`

### Test A2: Information Retrieval
- **Spoken Utterance**: `"AIVA, can you check system information on the workstation?"`
- **Execution Path**: Android Broadcast -> PC-B Daemon `/api/remote-exec` -> System Info Collector -> Kokoro Neural TTS -> Android Speaker
- **Spoken Response**: *"PC-B Cosmic_004 is running Windows-11-10.0.26200-SP0 with 15.7 GB RAM (3.3 GB available) and CPU load at 39.4 percent."*
- **Hardware Telemetry Verified**:
  - Hostname: `Cosmic_004`
  - OS: `Windows-11-10.0.26200-SP0`
  - RAM Total: `15.7 GB`
  - RAM Available: `3.3 GB`
  - CPU Utilization: `39.4%`
- **Classification**: `VERIFIED PHYSICAL`

### Test A3: Actionable Desktop Command
- **Spoken Utterance**: `"AIVA, open Notepad on the workstation"`
- **Pre-Condition**: Notepad confirmed closed (`Get-Process notepad` returned 0 instances).
- **Execution Path**: Android Broadcast -> Phone Intent Matcher -> PC-B Daemon `/api/remote-exec` -> `DesktopComputerController` -> `Start-Process notepad.exe` -> Kokoro Neural TTS -> Android Speaker
- **Physical Spawned Process ID**: **`9608`** (verified active in Windows process table)
- **Spoken Response**: *"Opened Notepad on PC-B (PID: 9608)."*
- **Classification**: `VERIFIED PHYSICAL`

### Test A4: Follow-up Continuity
- **Spoken Utterance**: `"AIVA, what is your current status?"`
- **Execution Path**: Android Broadcast -> Phone Intent Matcher -> PC-B Daemon `/api/remote-exec` -> Status Query -> Spoken Response
- **Spoken Response**: *"PC-B host workstation is online and fully operational. Kokoro TTS, Whisper STT, and desktop daemons are healthy."*
- **Service Continuity**: Executed immediately after Test A3 without requiring service restart or getting trapped in wake-word loops.
- **Classification**: `VERIFIED PHYSICAL`

### Test A5: Failure Mode Response
- **Spoken Utterance**: `"AIVA, open NonExistentApp_XYZ987 on the workstation"`
- **Execution Path**: Android Broadcast -> Phone Intent Matcher -> PC-B Daemon `/api/remote-exec` -> App Lookup -> Truthful Failure Handling
- **PID Returned**: `null`
- **Spoken Response**: *"Could not find local application NonExistentApp_XYZ987. Searching online."*
- **Truthful Failure Explanation**: Confirmed. Did not report false success or hang.
- **Classification**: `VERIFIED PHYSICAL`

---

## 4. Deliverables Index

- [baseline.json](file:///C:/Users/bhara/AIVA/docs/visual/aiva_critical_repair_20261120/baseline.json): Initial git commit, daemon state, and network baseline.
- [baseline.md](file:///C:/Users/bhara/AIVA/docs/visual/aiva_critical_repair_20261120/baseline.md): Markdown audit of the initial environment.
- [root_cause_analysis.md](file:///C:/Users/bhara/AIVA/docs/visual/aiva_critical_repair_20261120/root_cause_analysis.md): Deep architectural analysis of both defects.
- [results.json](file:///C:/Users/bhara/AIVA/docs/visual/aiva_critical_repair_20261120/results.json): Structured machine-readable test execution data.
- [evidence_index.md](file:///C:/Users/bhara/AIVA/docs/visual/aiva_critical_repair_20261120/evidence_index.md): This comprehensive index of physical evidence.
- [final_report.md](file:///C:/Users/bhara/AIVA/docs/visual/aiva_critical_repair_20261120/final_report.md): Formal executive report answering all investigation questions.
