# AIVA Voice Architecture

**Decision labels:** existing source and proposed behavior are separated. This design preserves native Android and desktop speech engines while consolidating session semantics.

## Current implementation assessment

| Stage | Repository evidence | Classification |
|---|---|---|
| Microphone | Android Kotlin `AudioRecord`/`SpeechRecognizer`; desktop speech listener and Python Whisper service. | **Existing and verified** in source; runtime/device behavior **unverified**. |
| VAD / endpointing | Android two-stage wake detector includes energy gating; recognition callbacks and watchdogs exist. | **Partially implemented**; robust streaming endpoint detection and per-language calibration are not demonstrated. |
| Wake word | Native Android wake-word service/detector and desktop wake gate exist. | **Existing but unverified**; non-Android TypeScript path logs simulated operation. |
| Streaming STT | Android has partial-result events, PC-B hybrid Whisper path and native recognizer fallback. | **Partially implemented**; end-to-end incremental transcript delivery and cloud/offline guarantees are not proven. |
| Conversation | Android sends completed transcript to `/ai/chat`; Nest `VoicePipelineService` accepts completed transcript and calls `AIVAService.chat`. | **Existing but unverified** as a single integrated session. |
| Streaming model text | Nest router and `/ai/stream` support token callbacks. | **Partially implemented**: endpoint does not use normal memory/context assembly and mobile client uses `/ai/chat`. |
| Incremental TTS | Android requests neural audio from PC-B then reads complete bytes and plays via `MediaPlayer`; local TTS fallback exists. | **Not streaming**; audio is buffered before playback. |
| Barge-in/cancel | Android has stop and barge-in native methods. | **Existing and verified** in source; cancellation is not yet propagated through the full backend/provider/tool chain. |

Relevant files: `apps/mobile/src/services/voice/voice.service.ts`, `apps/mobile/android/app/src/main/java/com/aiva/personal/ai/wakeword/AivaVoiceModule.kt`, `apps/mobile/src/services/wakeword/wake-word.service.ts`, `backend/src/ai/voice/voice-pipeline.service.ts`, `backend/src/ai/voice/voice-config.ts`, `apps/desktop/{whisper-service.py,kokoro-service.py,wake-gate.js,latency-tracker.js}`.

## First-class product scope and desktop device management

**Proposed product requirement:** PC-A, PC-B, and Android are conversational endpoints. PC-A and PC-B each provide the complete desktop chat surface, streaming text, voice input/output, wake word where supported, continuous follow-up, interruption/stop/cancel, shared history/memory, tools, model/provider selection, and local/cloud inference. PC-A's GPU and PC-B's CPU are scheduling resources, not product-role restrictions. Electron and desktop speech-service code exist, but two independent Windows installations and their complete voice parity are **Existing but unverified**.

**Proposed Audio Device Manager:** a platform adapter used by every endpoint with a device-neutral API and OS-native implementations. It must:

- Enumerate available capture/render endpoints and expose stable OS device IDs, names, default/selected state, connection state, and supported formats.
- Support all compatible OS-exposed built-in, wired, Bluetooth, and other wireless audio endpoints; AIVA does not assume every endpoint offers both a microphone and speaker.
- Select input microphone and output speaker independently; persist endpoint preference per Windows PC or Android device.
- Subscribe to OS route/device changes, including Bluetooth connect/disconnect and default-device changes during an active turn.
- Detect stream errors, close stale streams, select a configured fallback (such as built-in mic/speaker), and continue the same `conversationId`/`turnId` where possible.
- Respect OS pairing, audio routing, permission, mute, focus, and privacy controls. Do not implement pairing or bypass device security.
- Surface microphone permission/mute, actual selected devices, stream state, and recovery events in AIVA audio settings.
- Forward headset media/mute controls only where the operating system exposes them; do not assume identical controls across AirPods, Windows adapters, or Android versions.
- Use system audio processing where available (AEC, noise suppression, AGC); avoid applying duplicate echo cancellation.

For Windows, use an OS-supported Core Audio/WASAPI-backed implementation. For Android, use Android audio device callbacks and native capture/playback/recognition APIs. Keep Bluetooth pairing and device trust entirely with the OS. AirPods codec negotiation, microphone fidelity, button exposure, and route changes are platform-dependent and require physical validation on each host.

## Audio session contract

The normative IDs, required fields, lifecycle, creation response, synchronization rules, and event framing are defined once in [API Contracts: Audio device/session endpoints](AIVA_API_CONTRACTS.md#audio-devicesession-endpoints), [Streaming STT and transcript submission](AIVA_API_CONTRACTS.md#streaming-stt-and-transcript-submission), and [Offline conversation persistence and synchronization](AIVA_API_CONTRACTS.md#offline-conversation-persistence-and-synchronization). Voice clients must use those contracts rather than create platform-specific session semantics.

## Proposed full-duplex pipeline

```mermaid
sequenceDiagram
  participant Mic as Device microphone
  participant V as VAD / endpoint detector
  participant W as Local wake-word engine
  participant STT as Streaming STT adapter
  participant C as Conversation API
  participant CM as Context and Memory
  participant L as Model router
  participant TTS as Incremental TTS adapter
  participant Sp as Device speaker
  Mic->>V: PCM frames
  V->>W: Speech candidate while dormant
  W->>STT: Wake accepted; begin utterance
  STT->>C: partial/final transcript events
  C->>CM: load history, references and memory
  CM-->>C: authorized context + source metadata
  C->>L: context-aware turn + cancellation token
  L-->>C: response deltas
  C-->>TTS: sentence/phrase chunks
  TTS-->>Sp: ordered audio frames
  Mic->>V: user interruption
  V->>C: barge-in / cancel turn
  C->>L: abort generation and tools
  C->>TTS: stop current utterance
```

The same pipeline applies on PC-A, PC-B, and Android. Audio capture and playback are device-local; the shared Conversation API, context/memory, and model router are device-neutral. PC-A GPU acceleration is optional for supported workloads with capacity; PC-B speech processing is optional; Android may use native recognition and local TTS. Gemini/OpenRouter remain approved cloud routes. Never force voice processing through PC-B.

For half-duplex devices, pause capture during playback but reopen a low-cost VAD path after acoustic echo suppression. For full duplex, maintain continuous capture only when OS, device, and permission policy permit; use echo cancellation and a VAD threshold validated against the device speaker.

## Session and event behavior

- Wake state: `DORMANT → WAKE_CANDIDATE → LISTENING → PROCESSING → SPEAKING → FOLLOW_UP → DORMANT`.
- Session identifiers, audio fields/states, transcript frame validation, route-change events, reconnect behavior, and event sequencing follow the authoritative API Contracts sections linked above.
- Input/output selection is independent. On device loss, the endpoint follows the API session lifecycle and local OS route recovery; it preserves conversation context and does not replay a tool call.
- STT emits partial text for UI only; tools are not authorized from partial hypotheses. Final transcript is immutable for the accepted turn.
- VAD emits speech start, last voiced frame, endpoint, confidence, and reason. Silence timeout is configurable per platform/language.
- Barge-in immediately stops audio locally, sends cancellation to conversation API, cancels model generation and not-yet-started tool calls, and marks any already-committed side effect accurately.
- Stop-speaking is not equivalent to cancel-task; expose distinct controls.
- A follow-up window retains the conversation and wakes listening without repeating the wake phrase; expiry returns to dormant.

## Speech provider fallback

1. **STT:** device/offline recognizer if available → configured PC-A/PC-B Whisper through authenticated outbound channel → approved cloud STT only with explicit data policy. Native `SpeechRecognizer` may use network; do not label it offline without device-specific verification.
2. **LLM:** local Ollama on available node when policy/latency selects it → Gemini/OpenRouter according to provider policy. Report actual provider and fallback.
3. **TTS:** local device TTS as always-available fallback → PC node Kokoro stream → cloud TTS only if approved. Current Kotlin `MediaPlayer` byte-buffer flow is full-file playback, not chunk streaming.

## Audio protocol proposal

Use negotiated codec/sample rate/channels; sequence-numbered bounded audio frames with timestamps. Separate control and media streams. Backpressure drops obsolete partial hypotheses, not final transcript or accepted tool events. Resume across reconnects at the turn/event layer, not by replaying microphone audio. Encrypt transport and avoid storing raw audio by default; retention requires explicit opt-in.

## Latency and quality telemetry

Measure separately: wake detection, speech-start-to-first-partial, endpoint-to-final, API admission, first model token, first TTS audio, playback start, full response, and interruption stop. Include node/provider/language/device and network class, but no raw transcript/audio in metrics by default. Set target budgets only after physical baselines on iQOO and desktop; **Blocked by missing information:** desired latency targets and accepted battery/thermal budget.

## Physical acceptance criteria

- Test supported languages in quiet/noisy environments and with screen locked.
- Verify wake false-positive/false-negative rate and microphone permission lifecycle.
- Confirm first audible output precedes full response completion for streaming mode.
- Interrupt during first, middle, and final speech chunks; verify speaker stops promptly and server generation cancels.
- Disconnect/reconnect during STT, generation, and TTS; ensure one persisted assistant turn and no duplicate tool side effects.
- Compare offline fallback behavior separately from connected cloud behavior.
- **Cross-device physical acceptance (not established by source inspection):** normal conversation on PC-A, PC-B, Android; Bluetooth headset on each; AirPods on PC-A, PC-B, and Android; microphone switching mid-conversation; headset disconnect during playback; reconnection without context loss; interrupt during speech; continue the same conversation on another device; PC-B offline while PC-A continues; PC-A offline while PC-B continues.
- Record OS/device IDs, negotiated input/output formats, selected microphone/speaker, permission/mute state, recovery latency, and exposed button controls. Do not infer AirPods behavior from a different headset or OS.
- Product acceptance requires natural input/output, follow-ups, interruption, headset support, cross-device context continuation, and no duplicate conversation/turn/tool execution.
