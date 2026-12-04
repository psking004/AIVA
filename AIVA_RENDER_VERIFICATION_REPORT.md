# AIVA Render Verification Report

**Observed:** 2026-12-01 (Render dashboard and public health endpoints)  
**Access:** Authenticated Render dashboard, read-only inspection.  
**Scope:** No settings or environment values were opened; no deployment, restart, suspension, deletion, database write, migration, credential rotation, or authenticated conversation was performed. Secret values and tokens are omitted.

## 1. Render services

The Production project lists two Node web services in Oregon, both on the Free plan.

| Service | Type / region | Current status | Current deployed source |
|---|---|---|---|
| `AIVA` (`srv-db550e3bc2fs73ebm0h0`) | Web Service / Node / Oregon / Free | A live deployment remains active. The latest two manual deployment attempts are **Canceled**. | Live commit `0464d08fd2642e24b377aa016184a5a218d67f14`, branch `main`. Last successfully deployed Nov 8, 2026. |
| `aiva-web` (`srv-db6duqjrjlhs7385ltpg`) | Web Service / Node / Oregon / Free | **Live**, first deployment remains live. | `baf9e5c3a7154010cda90aef318eef48614b0979`, branch `main`. Render shows it deployed about two months ago. |

Render project overview reported “All services are up and running.” That summary is consistent with the live service records, but does not imply the latest AIVA source was deployed.

## 2. Deployed revision and recent deployment status

The AIVA service is connected to `psking004/AIVA`, branch `main`. The latest successful live deployment uses commit **`0464d08fd2642e24b377aa016184a5a218d67f14`**.

Two newer manual attempts for commit `2a48b32bc9e1ead86843eca56d621556e647f667` were canceled on Nov 27, 2026. The newest attempt lasted about 5.2 seconds; its visible log shows cache download, repository clone, checkout of `2a48b32` on `main`, and then “Deploy canceled.” The second attempt was also canceled. Neither reached a build or startup stage. The current local HEAD is `2a48b32bc9e1ead86843eca56d621556e647f667`, so the deployed service is behind the checked-out repository.

The last successful deployment detail page reports “Deploy succeeded | Live” and duration 2m 17s. Its build log time range is outside Render’s retention period, so its detailed build/startup logs are unavailable. No startup error can be confirmed from that expired log window. The latest canceled deploy has no startup logs because it stopped after source checkout.

## 3. Health, readiness, database, and cache

From the live AIVA service URL, a read-only browser GET returned:

- `GET /health`: **healthy**
- PostgreSQL/database: **up**, reported latency **602 ms**
- Cache/Redis: **up**, reported latency **232 ms**
- `GET /health/ready`: **ready: true** (timestamp `2026-12-01T11:55:32.624Z`)

These are verified live responses from the service. They prove the deployed service’s database health check and readiness check passed at that observation time. The database health response does not identify the provider/project, and does not show migration history.

The live health response is stronger evidence than the intermittent unauthenticated shell GETs recorded earlier in this investigation, which returned both 403 and 200. The 403 response did not expose enough metadata to attribute its origin. No 403 appeared in the successful dashboard-browser health check; the exact cause of the earlier 403 remains undetermined.

## 4. Prisma migration status and Supabase

- **Live database connectivity:** Verified by `GET /health` reporting database up and `GET /health/ready` returning true.
- **Database provider/project identity:** Unverified. No Render environment values were opened, and the Render project does not expose a Supabase migration-history view.
- **Applied Prisma migrations:** Unverified from the current account evidence. No SQL or database-console query was run. The repository contains migrations `20261002000000_init` and `20261002000001_project_tracker`; their presence does not establish that the deployed database has applied them.
- **Supabase project status/schema drift:** Unavailable. This Render account does not provide the Supabase project dashboard or live `_prisma_migrations` contents. The user previously supplied evidence of two successful migrations, but this was not revalidated in this Render-only inspection.

No database contents were modified.

## 5. Redis and model provider status

The live health response reports:

| Dependency | Runtime status | Reported model / detail |
|---|---|---|
| Redis/cache | **Up** | Health latency 232 ms |
| Ollama | **Unavailable** | `qwen3:8b`; health reports fetch failure |
| OpenRouter | **Available** | `qwen/qwen-2.5-72b-instruct`; health latency 113 ms |
| Gemini | **Available** | `gemini-flash-lite-latest`; health latency 107 ms |

The router reports effective strategy **`local-first`**, preferred cloud provider **`openrouter`**. These are runtime health values, not secret values. The health endpoint’s successful OpenRouter and Gemini checks show both providers were configured sufficiently to pass those checks at that time; API-key values and environment settings were not viewed.

## 6. Latest application logs and observed errors

The AIVA application log view for the last hour contained repeated errors at ten-second intervals. The visible entries include:

```text
GET /ai/fabric/nodes - Status 401
UnauthorizedException: Missing or invalid Authorization header
DeviceAuthGuard.canActivate
```

This establishes that the currently live NestJS service is receiving unauthenticated node-list requests. It does not identify the caller by IP or user-agent in the visible entries. No secret-bearing headers or values were collected. No database/Prisma or Redis startup error appeared in the visible recent log excerpt.

The latest canceled deployment logs contain no application startup errors because the deployment stopped after checking out the source. The last successful deployment’s detailed build logs are no longer retained.

## 7. Authenticated conversation requests

The deployed source branch declares NestJS `POST /ai/chat` and `POST /ai/stream`, but this investigation did not send a conversation request. Such a request can persist messages, so it would violate the read-only/no-database-modification boundary without a designated disposable test account and explicit data plan.

No `/ai/chat` or `/ai/stream` request appeared in the service’s visible last-hour log window. Therefore whether an authenticated conversation currently succeeds is **not verified**. Healthy database/provider checks establish useful prerequisites, not successful authenticated chat behavior.

The repeated unauthenticated `/ai/fabric/nodes` errors do not prove chat authentication is broken; they show that those node-list requests are missing acceptable authorization. The AIVA service’s deployed source is older than the current worktree, so local source behavior must not be assumed to exactly match the deployed route implementation.

## 8. Evidence classification

### Verified from Render dashboard/runtime

- Two Node web services in Oregon: `AIVA` and `aiva-web`.
- AIVA live commit/branch and two newer canceled deploy attempts.
- `aiva-web` live deployment and commit.
- Current health and readiness responses.
- Current database/cache/provider health values and routing strategy.
- Recent repeating 401 errors for `GET /ai/fabric/nodes`.
- Last successful AIVA build logs are outside retention; the latest canceled deploy did not start.

### Unavailable or not tested

- Supabase project metadata and current `_prisma_migrations` table.
- Exact database endpoint/provider identity and live Prisma schema drift.
- A successful authenticated AIVA chat request.
- A successful chat request in recent logs.
- Detailed startup logs from the live deployment due to retention expiry.
- Caller IP/user-agent for the repeated 401 events.

### Assumptions not made

- No assumption that current repository HEAD is deployed.
- No assumption that healthy database status proves migrations are current.
- No assumption that available providers prove a conversation request succeeds.
- No assumption about the source of the earlier HTTP 403.

## 9. Next safe verification

To verify authenticated conversation without violating the no-write restriction, first agree on a disposable user/account and a message-persistence/deletion plan. Then authorize exactly one synthetic test conversation. To verify migrations or schema drift, use the Supabase dashboard’s read-only migration/status view or an approved read-only query path; do not run migrations or inspect user message contents.

## Credential handling note

No service environment values, provider keys, or authentication tokens are included in this report. During navigation, the existing Render account settings page presented a one-time API-key display dialog. Its value was not used or copied into this report, and no credential action was taken. The user prohibited credential changes; this report leaves any such review to the account owner.
