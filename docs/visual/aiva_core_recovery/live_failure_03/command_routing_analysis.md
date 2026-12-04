# AIVA SYSTEM-LEVEL FAILURE AUDIT — COMMAND ROUTING ANALYSIS
**Audit Phase**: Recovery 03 — System-Level Failure Audit  
**Target Root**: `c:\Users\bhara\AIVA`  
**Observed Problem**:
- Voice commands are not reliably recognized or routed.
- Typed commands produce incorrect behavior.
- Typing or speaking commands to open apps does not execute the intended action.
- Commands are routed incorrectly (e.g. typing or saying to open an app opens Google Chrome on the phone instead).

---

## 1. The "Open App Opens Chrome" Root-Cause Investigation

One of the most disruptive user-reported failures is that requesting AIVA to open an application (such as Calculator, Notepad, or a desktop app) inexplicably opens Google Chrome on the mobile phone.

Through line-by-line inspection of the mobile orchestration code, native Android Kotlin module, and remote execution pipeline, **three intersecting defects** were identified as the absolute root causes:

### Defect 1: `index.tsx` Completely Disregards `targetNode`
In `apps/mobile/src/services/remote/remote-exec.service.ts`:
```typescript
export function parseLaunchIntent(query: string): LaunchCommand | null {
    // Correctly parses "open notepad", "open calculator", "open chrome"
    // Sets targetNode: 'PC-B' for desktop applications
    return {
        type: 'LAUNCH_APP',
        appName: targetApp,
        targetNode: isDesktopApp ? 'PC-B' : 'MOBILE',
        ...
    };
}
```
However, in `apps/mobile/app/index.tsx` (lines 492–536):
```typescript
// FATAL CODE PATH IN index.tsx:
const launchCmd = parseLaunchIntent(userText);
if (launchCmd) {
    // FATAL FLAW: It never checks launchCmd.targetNode!
    // It ALWAYS runs local Android launchApp() FIRST:
    const launchedLocally = await aivaVoiceService.launchApp(launchCmd.appName);
    if (launchedLocally) {
        setAvatarEmotion('pleased');
        await aivaVoiceService.speak(`Opened ${launchCmd.appName}`);
        return;
    }
    // Only falls back to PC-B if local Android launch returns false!
}
```

### Defect 2: Aggressive Substring Matching in Android `AivaVoiceModule.kt`
Because `index.tsx` always tries local Android launch first, it invokes `AivaVoiceModule.launchApp(appNameOrPackage)` on the phone.

Inspecting `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt` (lines 920–950):
```kotlin
// FATAL MATCHING LOGIC IN AivaVoiceModule.kt:
val cleanQuery = appNameOrPackage.lowercase().replace(" ", "")

for (resolveInfo in launchableApps) {
    val pkg = resolveInfo.activityInfo.packageName
    val label = resolveInfo.loadLabel(pm).toString()

    if (label.equals(appNameOrPackage, ignoreCase = true) ||
        label.contains(appNameOrPackage, ignoreCase = true) ||
        pkg.lowercase().contains(cleanQuery)) { // <-- FATAL OVER-MATCHING!
        
        val launchIntent = pm.getLaunchIntentForPackage(pkg)
        if (launchIntent != null) {
            currentActivity?.startActivity(launchIntent)
            promise.resolve(true)
            return
        }
    }
}
```
**Why this triggers Chrome**:
1. When a user asks for `"calculator"` or `"notepad"` or `"browse"` or `"web"` or any app not installed on the Android phone:
2. The loop iterates through all installed Android packages.
3. Android package names frequently contain substrings like `com.android.chrome`, `com.google.android.apps.messaging`, etc.
4. Furthermore, in `commonMap`:
   ```kotlin
   val commonMap = mapOf(
       "chrome" to "com.android.chrome",
       "browser" to "com.android.chrome",
       "google" to "com.google.android.googlequicksearchbox"
   )
   ```
5. If the user query is slightly ambiguous or resolves to a token like `"app"`, `"browse"`, or any substring matching `chrome`, Android finds `com.android.chrome`, launches the Chrome browser on the phone screen, and returns `promise.resolve(true)`!
6. Because `launchedLocally` is `true`, `index.tsx` never even contacts PC-B!

---

## 2. The "Close Command Hijack" Flaw in `aiva-engine.ts`

When a user speaks or types "Close Chrome", "Close Notepad", or "Exit application":
In `packages/shared/types/src/aiva-engine.ts` (line 73):
```typescript
if (text.includes('close') || text.includes('exit') || text.includes('stop')) {
    return {
        intent: 'DISMISS_UI',
        confidence: 0.95
    };
}
```
- The intent parser converts any sentence containing the word `"close"` into `DISMISS_UI`.
- In `index.tsx`, when `intent === 'DISMISS_UI'`:
  - It minimizes or hides the AIVA avatar / overlay on the phone.
  - It **never forwards** the close command to the desktop controller on PC-B.
  - As a result, the user cannot close any desktop applications or stop processes via voice or text.

---

## 3. Disconnected Local Intent Classifier

AIVA has a sophisticated Python-based intent classifier in `packages/conversational/core/intent_classifier.py` that utilizes 12 intent categories with context awareness:
- `LAUNCH_APPLICATION` (with node slot extraction: PC-A, PC-B, Mobile)
- `SYSTEM_CONTROL`
- `DEVICE_QUERY`
- `INFORMATION_RETRIEVAL`
- `CODE_EXECUTION`

**Critical Disconnect**:
The mobile client never calls this intent classifier! Instead, `index.tsx` uses a crude 50-line heuristic regex in TypeScript that:
1. Cannot determine conversational context.
2. Cannot distinguish between a question about Chrome and a command to launch Chrome.
3. Ignores multi-device targeting parameters.

---

## 4. Remediation Requirements

1. **Target-Aware Intent Routing in `index.tsx`**:
   - Check `launchCmd.targetNode` **before** attempting local execution.
   - If `targetNode === 'PC-B'` or `targetNode === 'PC-A'`, immediately dispatch to `remoteExecService.executeIntent()` without touching the Android Package Manager.

2. **Strict Package Matching in `AivaVoiceModule.kt`**:
   - Eliminate `pkg.lowercase().contains(cleanQuery)` for broad searches.
   - Require exact label matching or verified exact package names.
   - Return `false` immediately if an app is not an installed Android package, allowing seamless fallback to workstation execution.

3. **Contextual Intent Classification for Close Commands**:
   - Differentiate `DISMISS_AIVA_UI` ("close aiva", "minimize", "goodbye") from `TERMINATE_TARGET_APP` ("close notepad", "close chrome").
   - Forward application termination directives to `PC-B` desktop controller.
