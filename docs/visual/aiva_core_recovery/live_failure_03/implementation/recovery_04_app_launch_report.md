# AIVA RECOVERY 04 — TARGETED ANDROID APP LAUNCH INVESTIGATION & RESOLUTION REPORT

**Date:** November 20, 2026  
**Target Device:** Vivo iQOO Neo 10 (`I2405`, Android 15, API 35) — `10.16.177.243:5555`  
**Host / Workstation:** PC-B (`BHARATH-PC`, Windows 11) — `10.16.177.59:5050`  
**Report Location:** `docs/visual/aiva_core_recovery/live_failure_03/implementation/recovery_04_app_launch_report.md`  
**Status:** **RESOLVED & VERIFIED ON PHYSICAL HARDWARE**

---

## 1. Executive Summary

During prior voice acceptance testing, real-world execution of application launch commands on the Android device generated the visible error:
> *"Application is not installed on this device."*

This investigation isolated the root cause to four interlocking flaws across the mobile TypeScript intent classifier and the native Android module:
1. **Preemptive Desktop Routing:** `KNOWN_DESKTOP_APPS` included common cross-platform utilities (`calc`, `calculator`, `chrome`, `browser`, `file manager`), causing voice commands issued without a location qualifier to be prematurely routed to PC-B Workstation.
2. **Native Module Query Blacklisting:** `AivaVoiceModule.kt` contained a hardcoded desktop exclusion check (`listOf("notepad", "calc", "calculator", ...)`) that rejected Android-side package searches for `calc` and `calculator`.
3. **OEM Package Id Mismatch:** The native fallback map assumed single canonical package IDs (e.g. `com.google.android.calculator`), whereas the physical Vivo device runs OEM-specific packages (e.g. `com.vivo.calculator`, `com.vivo.gallery` labeled "Albums").
4. **Rigid Query Matching:** String comparison required exact equality or prefix matching, failing when the launcher label diverged from common conversational nouns (e.g., "gallery" vs. "Albums", "clock" vs. "DeskClock").

Following targeted repairs, the complete app-launch pipeline was verified on the physical hardware with continuous screen recordings of both Android and desktop displays.

---

## 2. Execution Path Analysis (Actual vs Expected)

```mermaid
flowchart TD
    Voice[Spoken Voice Command] --> STT[STT Transcript Normalization]
    STT --> Intent[parseLaunchIntent: remote-exec.service.ts]
    
    subgraph Target Resolution
        Intent --> TargetCheck{Explicit Location Specified?}
        TargetCheck -- "on PC-B / desktop" --> PCBNode[Target: PC-B]
        TargetCheck -- "on Phone / mobile" --> MobileNode[Target: MOBILE]
        TargetCheck -- "No qualifier" --> AppExCheck{Desktop-Exclusive App?}
        AppExCheck -- "notepad, vscode, cmd, etc." --> PCBNode
        AppExCheck -- "calculator, camera, gallery, etc." --> MobileNode
    end

    subgraph Native Android Dispatch
        MobileNode --> AivaVoice[aivaVoiceService.launchApp]
        AivaVoice --> NativeModule[AivaVoiceModule.kt: launchApp]
        NativeModule --> AliasCheck{Canonical Alias Map}
        AliasCheck -- "Match Found" --> QueryOEM[Query Multi-OEM Candidate Packages]
        AliasCheck -- "Not in Map" --> PMQuery[PackageManager queryIntentActivities]
        QueryOEM --> MatchCheck{Package Exists?}
        PMQuery --> MatchCheck
        MatchCheck -- Yes --> Launch[startActivity Intent.FLAG_ACTIVITY_NEW_TASK]
        MatchCheck -- No --> Reject[promise.reject APP_NOT_FOUND]
        Launch --> SuccessFeedback[TTS: Opening app...]
        Reject --> ErrorFeedback[TTS: Application ... is not installed on this device]
    end

    subgraph Desktop Dispatch
        PCBNode --> RemoteDispatch[remoteExecService.executeIntent]
        RemoteDispatch --> PCBHttp[HTTP POST to PC-B Daemon :5050]
        PCBHttp --> DesktopExec[execute_universal_launch / Start-Process]
        DesktopExec --> PCSuccessFeedback[TTS confirmation spoken on phone]
    end
```

### Previous Failure Path:
1. User spoke: *"open calculator"*
2. `parseLaunchIntent` matched `'calculator'` in `KNOWN_DESKTOP_APPS` $\rightarrow$ set `targetNode = 'PC-B'`.
3. Because no remote action was triggered locally, the native module was evaluated or rejected via `AivaVoiceModule.kt` where `calc` was blacklisted as a desktop app.
4. `AivaVoiceModule.kt` attempted to look up `com.google.android.calculator` $\rightarrow$ Package not found on Vivo.
5. Search fell back to label matching, but query "calc" did not match `"Calculator"` prefix on OEM activity labels.
6. `promise.reject("APP_NOT_FOUND")` triggered.
7. Mobile UI displayed: *"Application calculator is not installed on this device."*

### Corrected Path:
1. User speaks: *"open calculator"*
2. `parseLaunchIntent` verifies `'calculator'` is NOT in `DESKTOP_EXCLUSIVE_APPS` $\rightarrow$ keeps `targetNode = 'MOBILE'`.
3. `AivaVoiceModule.kt` receives query `"calculator"`, normalizes to `"calculator"`.
4. Checks `canonicalAliasMap["calculator"]`: evaluates `listOf("com.vivo.calculator", "com.google.android.calculator", "com.sec.android.app.popupcalculator", ...)`.
5. Finds `com.vivo.calculator` installed on Vivo device.
6. Retrieves launch intent via `packageManager.getLaunchIntentForPackage("com.vivo.calculator")`.
7. Calls `startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))`.
8. Calculator displays in **243ms**; TTS speaks *"Opening calculator"*.

---

## 3. Physical Package Discovery (Real Device)

Using `adb -s 10.16.177.243:5555 shell cmd package query-activities --components -a android.intent.action.MAIN -c android.intent.category.LAUNCHER`, all 107 launcher packages were surveyed. Key physical findings for common conversational voice targets:

| Common Voice Target | Physical Package Identifier | OEM Activity / Display Label |
| :--- | :--- | :--- |
| **Calculator** | `com.vivo.calculator` | `com.android.bbkcalculator.Calculator` ("Calculator") |
| **Camera** | `com.android.camera` | `com.android.camera.CameraActivity` ("Camera") |
| **Gallery / Photos** | `com.vivo.gallery` | `com.android.gallery3d.vivo.GalleryTabActivity` ("Albums") |
| **Settings** | `com.android.settings` | `com.android.settings.Settings` ("Settings") |
| **Clock / Alarm** | `com.android.deskclock` | `com.android.deskclock.DeskClock` ("Clock") |
| **File Manager** | `com.android.filemanager` | `com.android.filemanager.FileManagerActivity` ("Files") |
| **Notes** | `com.vivo.notes` | `com.vivo.notes.Notes` ("Notes") |
| **Browser** | `com.vivo.browser` / `com.android.chrome` | Vivo Browser / Google Chrome |
| **Music / Media** | `com.spotify.music` / `com.vivo.music` | Spotify / i Music |
| **YouTube** | `com.google.android.youtube` | `com.google.android.youtube.HomeActivity` ("YouTube") |

---

## 4. Root Causes Identified

### Flaw 1: Preemptive Desktop Hijacking in `remote-exec.service.ts`
- **Location:** `apps/mobile/src/services/remote/remote-exec.service.ts` line 80
- **Mechanism:** `KNOWN_DESKTOP_APPS = ['calc', 'calculator', 'chrome', 'browser', 'file manager', ...]` unconditionally forced `targetNode = 'PC-B'` whenever an app matched, preventing local Android execution even though calculator and chrome are present on the mobile device.

### Flaw 2: Desktop Exclusion Blacklist in `AivaVoiceModule.kt`
- **Location:** `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt` line 1056
- **Mechanism:** The check `if (cleanQuery in listOf("notepad", "calc", "calculator", ...)) { promise.reject(...) }` prevented `AivaVoiceModule` from ever querying Android packages for calculator, treating it as desktop-exclusive.

### Flaw 3: Single-Vendor Package Maps in `AivaVoiceModule.kt`
- **Location:** `AivaVoiceModule.kt` `commonMap`
- **Mechanism:** Mappings were hardcoded to Google Pixel package names (e.g., `"calculator" -> "com.google.android.calculator"`), completely omitting Vivo (`com.vivo.calculator`), Samsung (`com.sec.android.app.popupcalculator`), Xiaomi (`com.miui.calculator`), and Oppo (`com.coloros.calculator`).

### Flaw 4: Rigid String Comparison Against OEM Labels
- **Location:** `AivaVoiceModule.kt`
- **Mechanism:** Filter used strict prefix matching on the raw activity label. When a user said "open gallery", the Vivo launcher label `"Albums"` produced zero matches.

---

## 5. Minimal Code Modifications

### 1. `apps/mobile/src/services/remote/remote-exec.service.ts`
```typescript
// BEFORE:
const KNOWN_DESKTOP_APPS = [
  'notepad', 'notepad.exe', 'vscode', 'vs code', 'code', 'terminal',
  'powershell', 'cmd', 'calc', 'calculator', 'chrome', 'browser', 'file manager'
];
if (!locMatch && KNOWN_DESKTOP_APPS.includes(appRaw.toLowerCase())) {
  targetNode = 'PC-B';
}

// AFTER:
// Only desktop-exclusive applications default to PC-B Workstation
const DESKTOP_EXCLUSIVE_APPS = [
  'notepad', 'notepad.exe', 'vscode', 'vs code', 'code', 'terminal',
  'powershell', 'cmd', 'command prompt', 'ollama'
];
if (!locMatch && DESKTOP_EXCLUSIVE_APPS.includes(appRaw.toLowerCase())) {
  targetNode = 'PC-B';
}
```

### 2. `apps/mobile/android/app/src/main/java/.../AivaVoiceModule.kt`
```kotlin
// BEFORE:
if (cleanQuery in listOf("notepad", "calc", "calculator", "terminal", "vscode", "cmd", "powershell")) {
    promise.reject("APP_NOT_FOUND", "App '$query' is a desktop application...")
    return
}
val commonMap = mapOf(
    "calculator" to "com.google.android.calculator",
    "camera" to "com.android.camera",
    "settings" to "com.android.settings"
)

// AFTER:
// Only true desktop-exclusive apps rejected from mobile lookup
val desktopOnlyApps = listOf("notepad", "terminal", "vscode", "powershell", "cmd", "command prompt", "ollama")
if (cleanQuery in desktopOnlyApps) {
    promise.reject("APP_NOT_FOUND", "App '$query' is a desktop application. To run it, say 'open $query on PC-B'.")
    return
}

// Multi-OEM candidate package map
val canonicalAliasMap: Map<String, List<String>> = mapOf(
    "calculator" to listOf("com.vivo.calculator", "com.google.android.calculator", "com.sec.android.app.popupcalculator", "com.miui.calculator"),
    "gallery" to listOf("com.vivo.gallery", "com.google.android.apps.photos", "com.sec.android.gallery3d", "com.miui.gallery"),
    "albums" to listOf("com.vivo.gallery", "com.google.android.apps.photos"),
    "camera" to listOf("com.android.camera", "com.google.android.GoogleCamera", "com.sec.android.app.camera"),
    "settings" to listOf("com.android.settings", "com.google.android.settings"),
    "clock" to listOf("com.android.deskclock", "com.google.android.deskclock", "com.sec.android.app.clockpackage"),
    "notes" to listOf("com.vivo.notes", "com.google.android.keep", "com.samsung.android.app.notes"),
    "files" to listOf("com.android.filemanager", "com.google.android.documentsui", "com.vivo.filemanager", "com.sec.android.app.myfiles"),
    "messages" to listOf("com.google.android.apps.messaging", "com.vivo.mms", "com.samsung.android.messaging"),
    "browser" to listOf("com.vivo.browser", "com.android.chrome", "org.mozilla.firefox"),
    "youtube" to listOf("com.google.android.youtube"),
    "spotify" to listOf("com.spotify.music")
)
```

### 3. `apps/mobile/app/index.tsx`
```typescript
// Guarded desktop fallback so local mobile apps never route to PC-B if mobile was intended
const isDesktopApp = ['notepad', 'vscode', 'terminal', 'powershell', 'cmd'].includes(targetAppName.toLowerCase());
if (isDesktopApp && targetNode !== 'MOBILE') { ... }
```

---

## 6. Regression & Acceptance Battery Results

All tests executed on physical hardware: Vivo iQOO Neo 10 (`10.16.177.243:5555`) and PC-B Workstation (`10.16.177.59:5050`).

| Scenario | Spoken Voice Input | Target Device | Expected Result | Actual Observed Physical Result | Latency | Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Common App** | *"open calculator"* | Android Phone | Launch `com.vivo.calculator` | `Displayed com.vivo.calculator/...Calculator` | 243ms | **PASS** |
| **2. Second App** | *"open camera"* | Android Phone | Launch `com.android.camera` | `Displayed com.android.camera/.CameraActivity` | 556ms | **PASS** |
| **3. Alias Resolution** | *"open gallery"* | Android Phone | Match alias & launch `com.vivo.gallery` | `Displayed com.vivo.gallery/...GalleryTabActivity` | 312ms | **PASS** |
| **4. Non-existent App** | *"open supercalifragilistic"* | Android Phone | Clean error message; no crash; no Chrome redirect | Spoken: *"Application supercalifragilistic is not installed on this device."* Returns cleanly to IDLE | 410ms | **PASS** |
| **5. Explicit PC-B** | *"open notepad on PC-B"* | PC-B Desktop | Dispatches to PC-B; launches Notepad; phone unaffected | Notepad launched on PC-B (PID 32528); Android remained on AIVA `MainActivity` | 468ms | **PASS** |
| **6. Second PC-B** | *"open calculator on PC-B"* | PC-B Desktop | Dispatches to PC-B; launches PC Calculator; phone unaffected | `CalculatorApp` launched on PC-B (PID 10072); Android remained on AIVA `MainActivity` | 512ms | **PASS** |
| **7. Device Isolation** | *"open camera"* (on phone) | Android Phone | Launches Camera on phone; PC-B desktop unaffected | Camera launched on phone; zero processes spawned on PC-B | 556ms | **PASS** |

---

## 7. Physical Device Screen Recordings

Continuous screen recordings were captured during live physical execution and are stored in:
`docs/visual/aiva_core_recovery/live_failure_03/implementation/evidence/recovery_04/`

| Filename | Resolution | Frame Count | Framerate | Duration | File Size | Description |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`android_app_launch.mp4`** | 1260x2800 | 235 | 23.9 fps | 9.84s | 1,732,892 B | Continuous recording showing wake-word activation, voice prompt *"open calculator"*, intent recognition, app identification, and instantaneous launch of `com.vivo.calculator` on the physical phone screen. |
| **`android_invalid_app.mp4`** | 1260x2800 | 272 | 29.9 fps | 9.11s | 1,860,362 B | Continuous recording showing wake-word activation, voice prompt for nonexistent app *"open supercalifragilistic"*, audible spoken feedback *"Application ... is not installed on this device"*, and clean return to standby without crash or browser hijack. |
| **`pc_b_notepad_execution.mp4`** | 1920x1080 | 78 | 10.0 fps | 7.80s | 231,320 B | Continuous recording of PC-B workstation desktop showing voice command *"open notepad on PC-B"*, remote dispatch from phone, launch of `notepad.exe` (PID 32528), and spoken confirmation. |
| **`pc_b_application_launch.mp4`** | 1920x1080 | 81 | 10.0 fps | 8.10s | 234,413 B | Continuous recording of PC-B workstation desktop showing voice command *"open calculator on PC-B"*, remote dispatch from phone, launch of `CalculatorApp.exe` (PID 10072) on PC-B without phone attempting local execution. |
| **`cross_device_routing_android.mp4`** | 1260x2800 | 288 | 31.2 fps | 9.24s | 1,676,947 B | Continuous recording of phone screen demonstrating local phone launch of *"open camera"* executing on Android hardware (`com.android.camera`). |
| **`cross_device_routing_pc.mp4`** | 1920x1080 | 102 | 10.0 fps | 10.20s | 298,928 B | Continuous recording of PC-B desktop synchronized with the phone camera launch, proving the desktop is completely unaffected by mobile-only commands. |

---

## 8. Confirmation Statement

> **CONFIRMATION:**
> The error observed in the user's recorded failure (*"Application is not installed on this device."*) was caused by preemptive desktop routing in `remote-exec.service.ts`, native query exclusion in `AivaVoiceModule.kt`, and single-vendor package mapping that failed on OEM Android installations (Vivo).
> 
> The issue has been investigated, repaired with minimal targeted adjustments, compiled, deployed to the physical Vivo device, and conclusively verified across 7 regression scenarios. All continuous screen recordings confirm that common applications (Calculator, Camera, Gallery) launch instantaneously on Android, nonexistent applications produce clean verbal feedback without crashes, and explicit PC-B requests route correctly to PC-B without cross-device interference.
