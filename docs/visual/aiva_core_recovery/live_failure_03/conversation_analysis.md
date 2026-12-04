# AIVA SYSTEM-LEVEL FAILURE AUDIT — CONVERSATION ANALYSIS
**Audit Phase**: Recovery 03 — System-Level Failure Audit  
**Target Root**: `c:\Users\bhara\AIVA`  
**Observed Problem**:
- Conversational system fails to provide genuine, continuous contextual conversation.
- Single-turn amnesia (loss of dialogue history, inability to resolve pronouns like "open it" or "what about tomorrow").
- Inconsistent personality and dialogue state resets.

---

## 1. Dialogue Architecture & Context Flow

AIVA's intended conversational lifecycle:
```
[User Utterance] ──► [Context Assembler] ──► [Conversation Engine] ──► [LLM Inference]
                           ▲                         │
                           │                         ▼
                     [Memory DB]            [Dialogue History Updated]
                 (Entities, Profile)         (Multi-Turn Cache)
```

However, the actual runtime execution path on the physical mobile device deviates drastically:

```
[User Utterance] ──► [index.tsx] ──► [Cloud Gemini API] ──► [Spoken Output] ──► [Session Reset to Idle]
```

---

## 2. Root Cause of Contextual Amnesia

### A. Non-Persistent In-Memory History on Mobile (CONFIRMED)
In `apps/mobile/app/index.tsx`:
```typescript
// Observed state in index.tsx:
const [chatHistory, setChatHistory] = useState<ChatMessage[]>([]);
```
- `chatHistory` is stored purely in React local component state.
- Whenever the avatar closes, minimizes, or transitions to `idle` state following an utterance, `chatHistory` is wiped or re-initialized to an empty array.
- In addition, calls to `aivaClient.sendChatMessage(userText)` in lines 570–610 send **only the raw user text** without passing the prior conversation context or message history:
  ```typescript
  // Flawed API invocation:
  const reply = await aivaClient.sendChatMessage(userText); // Prior turns are missing!
  ```
- Because previous turns are not passed to the model, an utterance like:
  - Turn 1: *"Who is Elon Musk?"* -> *"Elon Musk is the CEO of Tesla and SpaceX."*
  - Turn 2: *"How old is he?"* -> *"I'm sorry, who are you referring to?"*
- Genuine multi-turn conversational reasoning is completely impossible under this stateless dispatch.

### B. Pronoun & Reference Resolution Disconnect (CONFIRMED)
In `packages/conversational/engine/conversation_engine.py`:
- A full coreference resolution module exists (`packages/conversational/core/coreference.py`) designed to resolve "it", "that", "he", "there".
- However, because the mobile app calls Cloud Gemini directly instead of routing through `conversation_engine.py`, the coreference module is **100% idle**.

### C. Disconnection from Adaptive Long-Term Memory (CONFIRMED)
Phase 4 developed an Adaptive Personal Intelligence engine (`packages/memory/adaptive_profile.py` and `packages/memory/context_assembler.py`) with user facts, preferences, and workspace context stored in SQLite.
- The mobile app's direct cloud call contains **no system prompt injection** from this adaptive profile.
- AIVA on mobile does not know the user's name, their preferred coding languages, active projects, or previous session topics unless the request is routed through the workstation daemon.

---

## 3. Comparison: Intended Architecture vs. Actual Mobile Behavior

| Capability | Intended Design (Phase 4 Spec) | Actual Mobile Reality (Observed) | Impact |
|---|---|---|---|
| Multi-turn Retention | 20-turn sliding window + summarization | 0-turn (Stateless single-shot query) | Complete amnesia between turns |
| Pronoun Resolution | Coreference extraction via Spacy/Regex | Fails completely ("it" is undefined) | Cannot follow conversational threads |
| User Profile Adaptation | Persistent SQLite memory injection | Generic vanilla LLM prompt | Lacks personal assistant identity |
| Conversational Loop | Keeps listening for 5s after reply | Immediately terminates to `idle` | Requires wake word for every sentence |

---

## 4. Remediation Requirements

1. **Persistent Client-Side Conversation Buffer**:
   - Maintain a rolling buffer of the last 10 conversational turns in persistent storage (`AsyncStorage` or SQLite) on the mobile device.
   - Transmit the full conversation history array in every inference request.

2. **Route Conversations Through PC-B Engine When Online**:
   - When PC-B is reachable on LAN, route all conversational queries through `POST /api/remote-exec` with `intent: "CONVERSATION"`.
   - Allow `ConversationEngine.py` to inject the user profile, perform coreference resolution, and record session facts.

3. **Fallback System Prompt with Local Context**:
   - When offline/cloud-only, include a cached copy of the user's core identity profile in the Gemini system instructions.
