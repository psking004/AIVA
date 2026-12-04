# AIVA SYSTEM-LEVEL FAILURE AUDIT — REPAIR PLAN
**Audit Phase**: Recovery 03 — System-Level Failure Audit  
**Target Root**: `c:\Users\bhara\AIVA`  
**Strategy**: Strict dependency-ordered 5-pillar engineering repair.

---

## 1. Architectural Repair Hierarchy

To avoid repeating previous mistakes of isolated "whack-a-mole" bug patching, the remediation is structured in 5 sequential tiers where each tier depends strictly upon the stability of the preceding layer:

```
┌────────────────────────────────────────────────────────┐
│  Tier 5: PC-B Workstation & Multi-Node Execution Link │  (Execution)
├────────────────────────────────────────────────────────┤
│  Tier 4: Intent Classification & Command Router        │  (Decision)
├────────────────────────────────────────────────────────┤
│  Tier 3: Wake-Word Detection & Debounce Engine         │  (Activation)
├────────────────────────────────────────────────────────┤
│  Tier 2: Speech Recognition & Continuous Turn Manager  │  (Input)
├────────────────────────────────────────────────────────┤
│  Tier 1: Audio HAL & Microphone Concurrency Lockout    │  (Hardware Foundation)
└────────────────────────────────────────────────────────┘
```

---

## 2. Pillar 1: Microphone & Audio Session Lifecycle (Hardware Foundation)

### Affected Files:
- `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt`
- `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaWakeWordForegroundService.kt`

### Prescribed Actions:
1. **Synchronous AudioFocus Protocol**:
   - In `AivaVoiceModule.kt`, add an explicit `abandonAudioFocusRequest()` before calling `SpeechRecognizer.startListening()`.
   - Implement a mandatory **350ms settling guard delay** between TTS audio playback termination (`onUtteranceCompleted`) and recognition invocation to guarantee that Android's Audio HAL has completely freed the input hardware pipeline.
2. **Persistent AudioRecord WakeLock**:
   - In `AivaWakeWordForegroundService.kt`, acquire `PowerManager.PARTIAL_WAKE_LOCK` with `setReferenceCounted(false)` so that background acoustic monitoring never suffers buffer starvation during screen-off or deep sleep.

---

## 3. Pillar 2: Speech Recognition & Continuous Turn Manager (Input)

### Affected Files:
- `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt`
- `apps/mobile/app/index.tsx`

### Prescribed Actions:
1. **Self-Healing Error Recovery (Codes 7 & 8)**:
   - In `AivaVoiceModule.kt`, when `onError(7)` (`NO_SPEECH`) or `onError(8)` (`CANCELLED / BUSY`) is received during an active conversational session:
     - Do not immediately tear down the session.
     - Automatically re-arm the recognizer once after a 250ms pause.
     - If speech is still not detected, trigger a friendly spoken prompt: *"I'm here whenever you're ready"* before entering standby.
2. **Continuous Multi-Turn Conversational Re-Arming**:
   - In `index.tsx`, when `handleProcessVoiceCommand()` completes and finishes speaking a response, automatically transition back to `listening` state with a 5-second silence window instead of dropping straight to `idle`.

---

## 4. Pillar 3: Wake-Word & Debounce Mechanics (Activation)

### Affected Files:
- `apps/mobile/app/index.tsx`
- `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt`

### Prescribed Actions:
1. **Eliminate Cold-Start Briefing Delay**:
   - Remove the blocking `await generateFabricBriefing()` from the wake-word event listener in `index.tsx`.
   - Play an instant local audio chime (< 50ms) or local greeting immediately upon receiving `onAivaWake`.
   - Execute node briefings asynchronously in the background.
2. **Atomic 2500ms Wake Debounce**:
   - Wrap the `onAivaWake` event listener in an atomic timestamp guard:
     ```typescript
     if (Date.now() - lastWakeTimestampRef.current < 2500) {
         console.log("Ignored duplicate wake event within debounce window");
         return;
     }
     lastWakeTimestampRef.current = Date.now();
     ```
   - Prevents duplicate stacked greetings and competing audio sessions.

---

## 5. Pillar 4: Intent Classification & Command Routing (Decision)

### Affected Files:
- `apps/mobile/app/index.tsx`
- `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt`
- `packages/shared/types/src/aiva-engine.ts`

### Prescribed Actions:
1. **Respect `targetNode` in `index.tsx` (Fix Chrome Hijack)**:
   - In `index.tsx` lines 490–536, inspect `launchCmd.targetNode`:
     ```typescript
     if (launchCmd.targetNode === 'PC-B' || launchCmd.targetNode === 'PC-A') {
         // Direct immediately to remote execution on PC
         const remoteRes = await remoteExecService.executeIntent(launchCmd);
         await aivaVoiceService.speak(remoteRes.message);
         return;
     }
     ```
   - Only execute `aivaVoiceService.launchApp()` locally if `targetNode === 'MOBILE'` or unspecified.
2. **Strict Package Matching in Kotlin**:
   - In `AivaVoiceModule.kt`, remove the dangerous `pkg.lowercase().contains(cleanQuery)` fallback.
   - Match apps by exact label or verified package name only. If not found, return `false` cleanly so remote execution can take over.
3. **Decouple "Close" Commands from UI Dismissal**:
   - In `packages/shared/types/src/aiva-engine.ts`, do not classify "close [app]" as `DISMISS_UI`.
   - Route "close [app]" to `TERMINATE_APP` targeting the appropriate node (PC-B or Mobile).

---

## 6. Pillar 5: PC-B Workstation & Multi-Node Execution Link (Execution)

### Affected Files:
- `apps/desktop/kokoro-service.py`
- `apps/mobile/src/services/remote/fabric-discovery.ts`
- `packages/swarm/nodes/winrm_client.py`

### Prescribed Actions:
1. **Calibrate Security Gateway in `kokoro-service.py`**:
   - Permit authorized LAN subnet clients (`10.16.177.0/24`) to execute whitelisted desktop commands (Notepad, Calculator, Chrome, VS Code, PowerShell status queries) without triggering 403 Forbidden.
2. **Correct PC-A Node Health Probing**:
   - Update node health monitor to probe WinRM port 5985 for PC-A rather than expecting the Kokoro HTTP daemon on port 5050.
3. **Parallelized Node Discovery**:
   - In `fabric-discovery.ts`, probe candidate IPs concurrently using `Promise.any()` with a 1,000ms timeout instead of sequential 2,500ms timeouts, cutting discovery latency by 75%.
