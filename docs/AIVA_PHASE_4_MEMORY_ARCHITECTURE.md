# AIVA Phase 4 — Adaptive Personal Intelligence & Persistent Context Architecture

## 1. Executive Summary & Core Objective

AIVA Phase 4 elevates the AIVA sovereign distributed agent fabric from an execution engine into an **adaptive personal AI assistant**. 

The fundamental architectural principle of Phase 4 is:
> **Adaptation without Intrusion, Memory with Provenance, Context with Strict Boundaries.**

AIVA learns user preferences, maintains project continuity across restarts, adapts execution patterns, and retrieves relevant context without ever resorting to manipulative profiling, unbounded context pollution, or unauthorized cross-node data leakage.

---

## 2. Hierarchical Cognitive Memory Layers

The memory subsystem is structured into six tiered cognitive layers, augmented by Phase 4 Durable Context:

```mermaid
flowchart TD
    subgraph Cognitive Memory Hierarchy
        T1["Tier 1: Short-Term Conversation Memory\n(Rolling 30 turns, DialogueContextManager)"]
        T2["Tier 2: Working Memory Scratchpad\n(In-flight execution facts, subtask state)"]
        T3["Tier 3: Long-Term Preferences\n(Tone, language, conciseness, tools)"]
        T4["Tier 4: Project Memory & Continuity\n(Stack, architecture, repo paths, milestones)"]
        T5["Tier 5: Task Execution History\n(Task outcomes, verification receipts, lessons)"]
        T6["Tier 6: Adaptive Intelligence & Vision Lens\n(Habits, screen context, proactive clarify)"]
    end

    subgraph Phase 4 Durable Core
        DS["DurableMemoryStore\n(backend/data/memory/durable_memory.json)"]
        IE["MemoryIngestionEngine\n(Anti-Poisoning, Regex, Workflow Promo)"]
        IR["IntelligentMemoryRetriever\n(Multi-Criteria Ranking, Project Boundary)"]
        CA["ContextAssembler\n(Bounded Prompt Injection)"]
        CS["CrossNodeMemorySynchronizer\n(Deltas, Tombstones, LWW)"]
    end

    T1 --> IE
    T3 --> DS
    T4 --> DS
    T5 --> DS
    T6 --> DS

    IE --> DS
    DS --> IR
    IR --> CA
    CA --> Prompt["LLM Prompt Injection / Agent Planning"]
    DS <--> CS
    CS <--> Fabric["Tri-Node Fabric (PC-A / PC-B / Android)"]
```

---

## 3. Data Model Specifications (`MemoryRecord`)

Every persisted memory unit conforms to the canonical `MemoryRecord` data contract:

| Field | Type | Description |
| :--- | :--- | :--- |
| `memory_id` | `str` | Unique UUID identifier (e.g. `mem_a1b2c3d4e5f6`) |
| `category` | `MemoryCategory` | `EXPLICIT_PREFERENCE`, `PROJECT_CONTEXT`, `TASK_HISTORY`, `WORKFLOW_PATTERN`, `CONTEXTUAL_KNOWLEDGE` |
| `key` | `str` | Normalized lookup identifier (e.g. `response_format`, `prefer_pytest`) |
| `content` | `Any` | Scrubbed payload (string, dict, or list) |
| `source` | `str` | Provenance origin (`conversation`, `verifier`, `project_milestone`) |
| `source_type` | `MemorySourceType` | `USER_INSTRUCTION`, `TASK_RECEIPT`, `PROJECT_ARTIFACT`, `INFERRED_PATTERN`, `EXTERNAL_DOC` |
| `created_at` | `float` | Creation epoch timestamp |
| `updated_at` | `float` | Last modification epoch timestamp |
| `last_accessed` | `float` | Last retrieval epoch timestamp |
| `confidence` | `float` | Confidence level ($0.0$ to $1.0$) |
| `importance` | `float` | Inherent importance ($0.0$ to $1.0$) |
| `is_explicit` | `bool` | True if explicitly stated by the user |
| `project_id` | `Optional[str]` | Boundary tag for project-isolated memories |
| `scope` | `str` | Scope level: `global`, `project`, `device`, `session` |
| `expiry` | `Optional[float]` | Ephemeral expiration timestamp (if applicable) |
| `is_stale` | `bool` | True if superseded or expired |
| `correction_history` | `List[Dict]` | Complete audit trail of previous values and timestamps |
| `privacy_level` | `PrivacyLevel` | `PUBLIC`, `PROJECT`, `SENSITIVE`, `RESTRICTED` |
| `version` | `int` | Monotonically increasing record version |

---

## 4. Multi-Criteria Ranking & Retrieval

When an active user prompt or agent planning query requires context, `IntelligentMemoryRetriever` ranks candidate memories using the composite ranking formula:

$$\text{Composite Score} = (R \times 0.40) + (T \times 0.20) + (C \times 0.20) + (I \times 0.20)$$

Where:
- $R$ (**Relevance**): Word-level and semantic token overlap against the query.
- $T$ (**Recency**): Exponential decay over elapsed time:
  $$T = e^{-\frac{\Delta t}{30 \times 86400}}$$
- $C$ (**Confidence**): Direct record confidence ($1.0$ for user instructions).
- $I$ (**Importance**): Structural importance weight ($0.1$ to $1.0$).

### Explicit Instruction Multiplier
If `is_explicit == True`, the composite score is multiplied by **1.30x**:
$$\text{Score}_{\text{explicit}} = \text{Composite Score} \times 1.30$$

This guarantees that an explicit user instruction always outranks an inferred pattern.

### Generic Query Shielding
Conversational queries matching generic patterns (`"hi"`, `"hello there"`, `"what time is it"`, `"who are you"`) trigger the Generic Query Filter, preventing heavy context dumps into casual dialogue.

---

## 5. Cross-Node Synchronization & Tombstone Protocol

Memories are synchronized across PC-A, PC-B, and Android through `CrossNodeMemorySynchronizer`:

1. **Delta-Based Sync**: Outbound payloads only contain records updated since `last_sync_timestamp`.
2. **Privacy Boundary**: Records marked `PrivacyLevel.RESTRICTED` are strictly filtered out and never leave the originating device.
3. **Tombstone Protocol**: When a user commands "forget [memory]", a `MemoryTombstone` is recorded. When delta sync runs, the tombstone is transmitted, ensuring deleted memories are purged from all remote nodes and cannot be resurrected.
4. **Deterministic Conflict Resolution**:
   - Explicit user instructions override inferred patterns regardless of timestamp.
   - For same-type records, the record with the higher `version` wins.
   - For equal versions, Last-Write-Wins (LWW) based on `updated_at` resolves ties.
