# AIVA RECOVERY 08.3 — ANDROID ARCHITECTURE AUDIT & INTEGRATION SPECIFICATION

**Date**: 2026-11-27  
**Milestone**: AIVA Recovery 08.3 (Android Distributed Node Integration)  
**Target Hardware**: 
- **PC-B**: `Cosmic_004`, Windows 11, Intel Core i5-1335U, Intel Iris Xe, IP: `10.168.140.59` (Central Gateway :5051)
- **PC-A**: `psking004`, Windows 11, Intel Core i5 13th Gen, NVIDIA RTX 3050 (Compute Node :5052)
- **Android**: Vivo iQOO Neo 10 (`I2405`), Snapdragon 8 Gen 3 ("sun"), Android 16/15 Preview, IP: `10.168.140.61`, Serial: `10BF6B1T1C001BS`

---

## 1. Android Architecture Map

### 1.1 Application Framework & Runtime
- **Framework**: React Native `0.73.6` within Expo SDK `~50.0.0` (Bare workflow).
- **Navigation**: Expo Router `~3.4.0` (`apps/mobile/app/`).
- **Core Screen**: `apps/mobile/app/index.tsx` (Obsidian-styled holographic AI face with voice-first UI, Barge-in, presence states: `DORMANT`, `IDLE`, `LISTENING`, `PROCESSING`, `SPEAKING`).

### 1.2 Native Android Modules (`apps/mobile/android/app/src/main/java/com/aiva/personal/ai/`)
1. **`AivaVoiceModule.kt`**:
   - Exposes `@ReactMethod` functions to JavaScript via React Native bridge (`AivaVoiceModule`).
   - Native SpeechRecognizer with AudioRecord hybrid fallback.
   - Android TextToSpeech engine with pitch/rate/language tuning (`en-IN`).
   - App launching: `launchApp(appNameOrPackage)` queries `PackageManager` for exact matches, canonical aliases, and launchable activities.
   - Note creation: `createNoteDirect(content)` and `createNoteWithText(content, targetPackage)`.
   - Native interactions: `makePhoneCall`, `sendWhatsAppMessage`, `sendSms`, `createCalendarEvent`, `getUnreadNotifications`.
   - Credential storage: `saveTokens(accessToken, refreshToken)` and `getStoredTokens()` using Android `SharedPreferences` (`aiva_auth_prefs`).
   - Broadcast receiver: `ACTION_VOICE_COMMAND` (`com.aiva.action.VOICE_COMMAND`) for headless triggers.
2. **`AivaWakeWordForegroundService.kt`**:
   - Native Foreground Service (`foregroundServiceType="microphone"`) displaying a persistent system notification (`CHANNEL_ID = "aiva_wakeword_channel"`, ID `4201`).
   - Holds `PowerManager.PARTIAL_WAKE_LOCK` for continuous audio capture.
   - Delegates audio frames to `TwoStageWakeWordDetector`.
3. **`AivaAccessibilityService.kt`**:
   - Accessibility service for UI automation (e.g. auto-clicking "Add to new note" in Vivo Notes, scraping notification text).
4. **`BatteryOptimizationManager.kt`**:
   - Broadcast receiver listening for `Intent.ACTION_BATTERY_CHANGED`.
   - Implements battery policies:
     - Charging -> `PERFORMANCE`
     - Battery `<= 15%` -> `ULTRA_LOW_POWER` (mutes background listeners)
     - Battery `<= 30%` -> `BATTERY_SAVER`
     - Default -> `BALANCED`

### 1.3 Communication & Storage
- **Cloud Backend**: `https://aiva-yitg.onrender.com` accessed via `aiva-client.ts` (`/ai/chat`, `/auth/login`, `/auth/refresh`, `/auth/devices/register`, `/notes`).
- **Local Storage**: `SharedPreferences` (`aiva_auth_prefs`) accessed via native bridge methods.
- **LAN Remote Exec**: `apps/mobile/src/services/remote/remote-exec.service.ts` and `fabric-discovery.ts`. Currently probes port `:5050` across candidate IPs (`10.16.177.x`, `10.84.73.x`, etc.) rather than the active Recovery 07/08 Gateway on port `:5051`.

---

## 2. Existing Distributed Protocol Map

The distributed cluster (`packages/swarm/nodes/`) is governed by:

### 2.1 Protocol Models (`protocol.py`)
- **`NodeIdentity`**:
  ```python
  node_id: str          # e.g. "aiva-node-pc-a", "aiva-node-pc-b", "aiva-node-android"
  name: str             # Display name
  hostname: str         # Device hostname/model
  platform: str         # "windows", "linux", "android"
  capabilities: List[str] # Registered capabilities
  runtime_version: str
  status: str           # "online", "offline"
  transport_url: Optional[str] # HTTP endpoint or polling queue
  last_heartbeat: float
  current_workload: int
  ```
- **`TaskRequest`**:
  `task_id`, `request_id`, `issued_by`, `target_node`, `capability`, `action`, `parameters`, `timeout_seconds`, `issued_at`.
- **`ExecutionReceipt`**:
  `task_id`, `request_id`, `node_id`, `action`, `status`, `started_at`, `completed_at`, `result`, `evidence`, `error`.

### 2.2 Central Gateway (`gateway.py`)
- Port: `5051` (HTTP REST + SSE).
- `POST /nodes/register`: Registers a node and returns confirmation with `cluster_token`.
- `POST /tasks/dispatch`: Dispatches tasks to specific or auto-routed nodes.
- `GET /nodes`: Returns all registered cluster nodes and statuses.
- `GET /events`: SSE stream emitting monotonic lifecycle events.

### 2.3 Compute Router (`compute/node_router.py`)
- `DistributedComputeRouter`: Enforces strict zero-fallback routing (`EXPLICIT_ROUTING_FAILED` if an explicitly requested node is offline; never silently falls back).
- Checks `CLUSTER_HARDWARE_SPECS` for CPU, GPU, RAM, and capability matching.

---

## 3. Capability Gap Analysis

| Feature | Desktop Nodes (PC-A, PC-B) | Android Device (iQOO Neo 10) | Gap / Resolution |
|---|---|---|---|
| **OS / Environment** | Windows 11 Desktop | Android 16/15 (Snapdragon 8 Gen 3) | Mobile lifecycle, battery throttling, sandboxing. |
| **Inbound Transport** | Persistent HTTP Server on fixed port (5052) | Behind Wi-Fi NAT / Cellular CGNAT | Android can run a local HTTP server when on same Wi-Fi/LAN, but MUST support outbound Gateway registration and polling for full mobility. |
| **Application Launching** | Desktop executables (`notepad.exe`, `calc.exe`) | Android Packages via Android Intents (`com.vivo.notes`, etc.) | Adapter must invoke `AivaVoiceModule.launchApp` or package manager intents. |
| **System Telemetry** | Python `platform`, `psutil`, `tasklist` | Android `BatteryManager`, `Build`, `StatFs`, `ActivityManager` | Android adapter must report real battery level, charging state, and Android OS version. |
| **Notifications** | Windows notifications / console logging | Android Notification Manager (`POST_NOTIFICATIONS`) | Android adapter can display high-priority local notifications. |
| **File Sandbox** | `C:\AIVA_Workspace` | Android private app sandbox (`reactContext.filesDir`) | Arbitrary filesystem access must be strictly forbidden; only app sandbox allowed. |
| **Shell Access** | Subprocess shell execution permitted | **STRICTLY PROHIBITED** | Android node must **never** expose arbitrary shell execution. |

---

## 4. Security Gap Analysis

1. **Authentication Secrets**:
   - Currently, `aiva-client.ts` uses static tokens and `DEFAULT_DEVICE_ID = 'device_android_iqoo_neo_10'`. A device identifier must never serve as an authentication secret.
   - *Resolution*: Android node identity must authenticate using HMAC-SHA256 cluster tokens, validated against `NodeSecurityManager` with timestamp skew validation (`<= 60s`).
2. **Access Control & Permissions**:
   - Remote swarm agents must be restricted to safe, task-scoped Android capabilities:
     - `android_app_launch` (whitelisted packages only).
     - `android_system_info` (read-only telemetry).
     - `android_notification` (user notification delivery).
     - `android_note_action` (note creation).
     - `android_voice_interaction` (TTS announcement).
   - Any sensitive actions (e.g. phone calls, SMS) must be blocked from remote execution without explicit local user confirmation.
3. **Replay & Idempotency**:
   - Android node agent must maintain an in-memory idempotency cache of `request_id`s to reject replayed or duplicate task dispatches.

---

## 5. Proposed Integration Design

```mermaid
flowchart TD
    subgraph Gateway["Central Gateway (PC-B :5051)"]
        Router["DistributedComputeRouter"]
        Registry["NodeRegistry"]
        TaskQueue["TaskOrchestrator"]
    end

    subgraph Android["Android Node (iQOO Neo 10 :10.168.140.61)"]
        Agent["AndroidNodeAgent (Service / Native Bridge)"]
        Adapter["AndroidTaskAdapter"]
        Battery["BatteryOptimizationManager"]
        Storage["Private Secure SharedPreferences"]
    end

    Agent -- "1. Register & Heartbeat (POST /nodes/register)" --> Registry
    Agent -- "Telemetry: Battery %, Charging, CPU, RAM" --> Registry
    TaskQueue -- "2. Dispatch Task (HTTP / Polling)" --> Agent
    Agent --> Adapter
    Adapter --> Native["AivaVoiceModule & Android System APIs"]
    Adapter -- "3. Return ExecutionReceipt & Evidence" --> TaskQueue
```

### 5.1 Node Identity Specification
- `node_id`: `aiva-node-android`
- `name`: `iQOO-Neo-10`
- `hostname`: `I2405`
- `platform`: `android`
- `capabilities`:
  - `android_system_info`
  - `android_app_launch`
  - `android_notification`
  - `android_note_action`
  - `android_voice_interaction`

### 5.2 Battery-Aware Scheduling Rules
- **`PERFORMANCE` / Charging**: Node accepts all permitted tasks.
- **`BALANCED` (>30% battery)**: Node accepts standard tasks.
- **`BATTERY_SAVER` (15% - 30%)**: Node accepts high-priority tasks only; rejects background batch work.
- **`ULTRA_LOW_POWER` (<15%)**: Node reports status `degraded`/`busy`; rejects all remote task dispatches to preserve device life.

---

## 6. Implementation Plan

- **Phase 2: Android Node Identity & Secure Credentials**
  - Implement secure node credential generation and storage in Android private storage.
  - Establish stable `NodeIdentity` contract for Android.
- **Phase 3: Android Node Agent & Heartbeat Service**
  - Implement periodic heartbeat reporting actual battery %, charging state, and connectivity to PC-B Gateway (`:5051`).
- **Phase 4: Android Controlled Task Adapter**
  - Implement handlers for `android_system_info`, `android_app_launch`, `android_notification`, `android_note_action`.
  - Produce typed `ExecutionReceipt` with physical evidence (package launch status, battery state, timestamps).
- **Phase 5: DistributedComputeRouter Integration**
  - Add Android hardware profile to `CLUSTER_HARDWARE_SPECS`.
  - Add battery-aware and strict explicit-target routing with zero silent fallback.
- **Phase 6: Offline Independence Architecture**
  - Verify that mobile voice and cloud AI function independently when PC-A and PC-B are offline.
  - Implement graceful reconnection when PC-B Gateway reappears.
- **Phase 7: Security Hardening & Replay Defense**
  - Enforce HMAC-SHA256 token validation, timestamp checks, and task-scoped permissions.
- **Phase 8: Physical Validation on Physical iQOO Neo 10**
  - Execute end-to-end physical tests over ADB / Wi-Fi (`10.168.140.61`).
