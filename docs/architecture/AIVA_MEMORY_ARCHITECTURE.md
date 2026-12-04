# AIVA Unified Memory and Knowledge Architecture

**Status:** Proposed consolidation. Existing memory implementations remain untouched. This document complements `docs/AIVA_MEMORY_ARCHITECTURE.md` and `docs/AIVA_PHASE_4_MEMORY_ARCHITECTURE.md`; those describe prior designs, including Python JSON tiers, and are not silently replaced.

## Current components

| Layer | Existing source | Evidence / limit |
|---|---|---|
| Persistent conversation history | `backend/src/ai/memory/memory.service.ts`, Prisma | Database read/write methods exist; live DB and cross-device restoration are **unverified**. |
| Recent context | `short-term.memory.ts`, `memory-orchestrator.service.ts` | In-memory bounded message context; process restart loses this cache unless rebuilt from persistent turns. |
| Session/task memory | `session.memory.ts` | In-memory session/task context helpers exist. |
| Long-term personal memory | `long-term.memory.ts`, `embedding.service.ts` | Semantic embedding/query code exists; data stored to local disk means hosted persistence durability is **unverified**. |
| Document knowledge | `rag.service.ts`, `modules/files/files.service.ts`, `agents/research.agent.ts` | Text/JSON uploads are chunked and embedded; vectors are JSON-backed. Accepted PDF/image files are not shown to be text-extracted in the upload path. |
| Python adaptive memory | `packages/memory/{storage,retrieval,ingestion,adaptive_profile,sync}.py` | Separate JSON-backed store, heuristic extraction, project/profile concepts and delta sync; not proven to feed mobile Nest chat. |
| Task execution history | task/fabric records and Python reports | Multiple event/ledger stores exist; no one query surface is authoritative. |
| Historical chat references | Prisma search methods and current short-term context | Dedicated semantic retrieval over all prior conversation turns is not established. |

## Proposed authoritative data model

PostgreSQL/Prisma is the source of truth; Redis is cache/lease only. Store immutable source records with owner, origin, creation time, retention, visibility, and provenance.

1. **Conversation context:** current active turn state, tool calls, pending approvals, cancellation and reconnect cursor.
2. **Recent history:** ordered conversation turns in PostgreSQL; bounded prompt window assembled from persistent history and explicit summaries.
3. **Long-term personal memory:** explicit preferences/facts with confidence, source turn, confirmation state, expiry/review, and correction links.
4. **Project memory:** repository/project-scoped decisions, artifacts, branches/versions, and links to source commits/files/logs.
5. **Document knowledge:** file metadata/checksum, extracted text, chunk offsets, embedding model/version, ACL, and source citation.
6. **Tool execution history:** task/attempt/receipt/audit records, redacted result, node, and verification state.
7. **Decisions and preferences:** first-class entities with quoted or referenced evidence, timestamp, status (proposed/accepted/superseded), and affected project.

## Ingestion and retrieval flow

```mermaid
flowchart LR
  S[Conversation / upload / project artifact / task receipt] --> I[Typed ingestion + source provenance]
  I --> P[(PostgreSQL canonical records)]
  I --> X[Extraction and chunking]
  X --> E[Approved embedding provider]
  E --> V[(Durable vector index)]
  Q[User question] --> R[Intent + scope resolver]
  R --> H[Recent turns]
  R --> M[Memory/project/document/task retrieval]
  H --> A[Rank, dedupe, ACL, freshness]
  M --> A
  A --> C[Context budget + citations]
  C --> L[ModelRouterService]
```

Retrieval must apply ownership/ACL before ranking, exact project/conversation scope when named, semantic similarity plus lexical/entity/date filters, recency and source reliability, duplicate collapse, and a strict prompt budget. Return source IDs and spans to the answer renderer. A citation must resolve to the stored source; no source means label the answer as inference or say no evidence was found.

## Historical ChatGPT and external source boundary

Historical ChatGPT conversations are **not automatically accessible**. To answer “what did we decide last week?” from those conversations, the owner must export/import them or connect an explicitly authorized source. Likewise, build errors require build logs/artifacts to be ingested or an authorized tool to access the relevant workspace. Connectors must declare scopes, sync cursor, deletion propagation, and source provenance. No ambient account access is assumed.

## Example query behavior

- **“What did we decide last week?”** Resolve time range and project; search accepted decision records and conversation turns; cite date/source and distinguish decision from discussion.
- **“Continue my previous project.”** Resolve most recent active project from project memory and repository metadata; show matched project and state before resuming a consequential action.
- **“Find the document I uploaded.”** Search owner-scoped document metadata and indexed content; return title/date/source and relevant excerpt.
- **“Compare this code with the previous implementation.”** Require a current path/revision and prior baseline (git commit, snapshot, or uploaded artifact); cite both versions and diff evidence.
- **“What happened during the last failed build?”** Retrieve task/build ledger and logs; if logs were not retained, clearly report unavailable evidence.

## Migration, privacy, and reliability

- Inventory JSON files and schemas before importing. Assign stable IDs and deduplicate by provenance/checksum, not content alone.
- Backfill behind a read-only shadow comparison. Compare results and retrieval quality before cutover.
- Version embeddings; re-embed only through a planned job with progress and rollback. Preserve source text even if provider changes.
- Encrypt secrets and sensitive memory fields at rest, enforce owner/project ACL in every query, log access metadata, and support correction/deletion/tombstones across nodes.
- Redis loss cannot remove memory. Hosted ephemeral disk cannot be the only long-term copy.
- **Blocked by missing information:** retention duration, what facts may be inferred/stored, external connector scopes, approved embedding egress, and whether an existing Postgres vector extension is provisioned.
