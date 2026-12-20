# ResearchLens migration status — 2026-11-10

> Historical document — preserved as a development record. Its implementation and deployment status reflect the date it was written and must not be treated as the current system specification.

Phase 2 repository hardening was added on 2026-11-12; see [PHASE2_REPORT.md](../phase-reports/PHASE2_REPORT.md). Its migration is prepared only. Disposable local PostgreSQL lifecycle/RLS tests and Windows resource tests do not establish hosted Supabase, delivered OAuth/email or Linux production acceptance. Earlier live results below are historical evidence and were not repeated by this task.

The major Supabase application components are implemented. The migration is **not yet accepted end to end or ready for deployment**. Most remaining work is live acceptance and operational hardening, with fixes limited to failures those checks demonstrate. No architectural restart, migration replay, legacy import, new authentication system or replacement of Jina/Groq is needed.

The corrected API password now works. Both restricted runtime logins connect. The API's full TLS verification uses the public Supabase CA shipped with the application when no operator CA is supplied. The current API URL and other real environment values were preserved.

The subsequent chunk-position ingestion defect is now **fixed and live verified**. The latest uploaded paper completed its first controlled retry: **184 elements, 67 ordered chunks and 67 real Jina vectors**, followed by READY publication and validated cloud-index reload. One updated worker is running; local API readiness and frontend HTTP checks return **200**. This milestone does not establish the remaining browser Auth, real query/Groq, multi-user recovery or deployment acceptance.

## Evidence and classification

- **COMPLETE** — the specifically named functionality was implemented/configured and verified. The evidence column identifies live checks, local deterministic checks or operator-confirmed dashboard configuration.
- **IMPLEMENTED, UNVERIFIED** — code exists, but its required live acceptance has not passed or has not been run.
- **INCOMPLETE** — a required implementation/configuration is missing or a demonstrated defect remains.
- **BLOCKED** — the next action requires operator access, a user interaction or an unavailable runtime/service.

Mocked Auth, database, Storage, Jina and Groq responses are **not live integration evidence**. Browser Auth tests exercise the installed Supabase SDK with mocked HTTP. A real local Docling conversion is also distinct from a successful cloud ingestion job.

Current evidence:

- `python -B -m src.cloud.check --live`: all checks passed after the private API password correction. Both logins pass runtime non-owner/non-privileged checks; Auth email/Google are enabled; email confirmation is required; all three private bucket limits match.
- Read-only remote catalogs: seven RLS application tables, **71 validated constraints**, **30 valid/ready indexes**, nine foreign-key relationships, pgvector **0.8.2** and `vector(1024)`. Seven application SELECT policies and the authenticated Storage download policy exist.
- One confirmed Google Auth account exists and has an active application profile with role USER. Profile lookup used the live restricted API connection with that account's transaction-local identity; this was **not** an authenticated browser `/api/me` acceptance test.
- The application mounted in a local HTTP test harness with its **real database**, without dependency overrides: health **200**, readiness **200**, unauthenticated `/api/me` **401**, invalid Supabase-token `/api/me` **401**. After the ingestion fix, the running local API readiness endpoint and frontend both returned **200**; one updated persistent worker is running.
- Latest backend verification: **269 tests passed**, exit code 0; **22 focused ingestion/persistence/PDF tests passed**. The full run used cached models with Hugging Face/Transformers offline mode. A sandbox attempt failed on Windows temporary-directory permissions; the authorized rerun outside the sandbox passed. No failing application tests were skipped. The unchanged frontend's prior verification remains **20 tests passed** and a passing TypeScript/Vite production build with a nonblocking large-bundle warning; it was not rerun for this backend-only fix.
- Live controlled retry used actual Storage, restricted PostgreSQL RPCs, isolated Docling and Jina. The hosted `job_parse` position contract and NOT NULL constraint were inspected, without editing SQL. All three failed uploads retained one source object and zero extracted asset objects before retry. Under a valid processing lease, the latest failed document had no building revision. Its retry committed **184 elements / 67 chunks**, positions **0–66**, real **1024-dimensional** embeddings in **50/17** batches, successful READY publication, cleared lease and validated API-role index reload. No provider/database responses were mocked in this run.
- Six local migration versions/names were verified against hosted migration history on **2026-11-09**. Current restricted roles intentionally cannot read that operator history, and no Supabase management connector is currently available. Today's catalog review confirms the schema configuration; the migration-history match is prior live evidence, not a newly fetched history.
- Domain, Resend verification, SMTP integration, sender and Google Cloud/redirect configuration are **operator-reported dashboard verification**. Hosted templates, SMTP delivery and browser outcomes have not been independently verified here.

## 1. Supabase PostgreSQL

Overall: **IMPLEMENTED, UNVERIFIED** — foundation checks pass; live multi-user authorization and data lifecycle acceptance remain.

| Functionality | Status | Evidence / exact remaining work |
|---|---|---|
| Restricted API connectivity | COMPLETE | Current corrected `.env` connects as `researchlens_api`; runtime rejects owner/privileged logins. Full TLS verification remains enabled. |
| Restricted worker connectivity | COMPLETE | Connects as `researchlens_worker`; runtime privilege checks pass. Its current URL uses `sslmode=require`; use verified hostname/CA configuration for deployment. |
| Six migrations applied | COMPLETE | Hosted version/name match verified 2026-11-09; none replayed or recreated. Operator history is not accessible to runtime roles. |
| Tables, relationships, constraints and indexes | COMPLETE | Seven tables, nine foreign keys, 71 validated constraints and 30 valid/ready indexes inspected remotely today. This establishes schema health, not every write-path invariant. |
| pgvector schema | COMPLETE | Extension 0.8.2 and 1024-dimensional embedding column verified remotely. No ANN index is required by the approved exact-ranking design. |
| RLS/policy installation and role boundary | COMPLETE | All seven tables have RLS; owner/profile/ADMIN SELECT policies and restricted logins are present. Runtime transaction identity and privilege-denial checks have local regression coverage and prior live denial-audit evidence. |
| Effective owner isolation across real users | IMPLEMENTED, UNVERIFIED | Use A/B authenticated sessions and an ADMIN; test positive owned reads/writes, foreign IDs, direct SQL/Storage denial and all private APIs. ADMIN must retain no cross-user paper access. |

## 2. Supabase Auth

Overall: **IMPLEMENTED, UNVERIFIED** — provider configuration and an existing Google profile are verified; complete browser flows remain.

| Functionality | Status | Evidence / exact remaining work |
|---|---|---|
| Native provider configuration | COMPLETE | Live Auth settings confirm email, Google and required email confirmation. Operator confirmed Google client and local callback/reset allowlists. |
| Email/password signup and login | IMPLEMENTED, UNVERIFIED | Native SDK code exists. Register, receive confirmation, sign in, call authenticated `/api/me`, enter the workspace and sign out with a real email account. |
| Google account/profile creation observed | COMPLETE | One confirmed Google account has one active USER profile; native Auth insert trigger is enabled and its actual result was read remotely. |
| Google OAuth through protected workspace | IMPLEMENTED, UNVERIFIED | Retry first/returning browser sign-in after starting the current API. Verify Supabase PKCE exchange, `/auth/callback`, authenticated `/api/me` and navigation. Same verified email linking and cancellation remain to test. |
| Session persistence and token refresh | IMPLEMENTED, UNVERIFIED | Installed-SDK mocked HTTP tests cover persistence, refresh and sign-out. Still test browser reload/reopen, expired access-token refresh and logout with live sessions. |
| New email-user profile creation | IMPLEMENTED, UNVERIFIED | Shared trigger exists; create an email signup and verify exactly one USER profile. Client metadata must not grant ADMIN. |
| Email verification, password recovery and secure email change | IMPLEMENTED, UNVERIFIED | Native flows and callback/reset guards exist. Test delivered single-use/expired links, password update, both secure email-change confirmations and unchanged Auth UUID/ownership. Recheck the secure-email-change toggle in the dashboard. |
| USER/ADMIN enforcement | IMPLEMENTED, UNVERIFIED | Existing Google profile is USER; local authorization tests pass. Operator must provision one intended ADMIN, then test every analytics endpoint, next-request demotion and continued paper isolation. |

## 3. Email integration

Overall: **BLOCKED** for hosted template completion/delivery evidence, rather than missing email implementation.

| Functionality | Status | Evidence / exact remaining work |
|---|---|---|
| Sending domain and sender identity | COMPLETE | Operator verified `auth.researchlens.mukundstack.me` in Resend; sender is ResearchLens `<no-reply@auth.researchlens.mukundstack.me>`. Sending enabled in Tokyo; receiving disabled is compatible with the no-reply sender. |
| Resend → Supabase SMTP configuration | COMPLETE | Operator confirmed successful integration in both dashboards. Configuration completion does not prove a delivered message. |
| Actual SMTP send/delivery | IMPLEMENTED, UNVERIFIED | Exercise native Supabase signup/recovery/email-change sends to controlled inboxes; inspect sender, receipt, delivery errors and link outcomes. No separate Resend API is needed. |
| Local branded templates and variables | COMPLETE | Confirmation, recovery and email-change HTML/subjects are prepared; native `ConfirmationURL`/other variable scope tests pass. Four existing security notifications have conditional replacements. |
| Hosted template inspection and save | BLOCKED | Dashboard/management access is needed to compare current slots, save the three active bodies/subjects and reopen them. Follow `supabase/email-templates/README.md`; retain notification toggles. |
| Delivered rendering and notification acceptance | BLOCKED | Requires saved hosted templates and operator inspection of received messages. Verify mobile/desktop button and fallback link behavior; test security notifications only if already enabled. |
| Magic links / unrelated Auth templates | COMPLETE | Scope decision: no passwordless UI is used. Leave magic-link, invitation, reauthentication, phone and MFA slots/behavior unchanged. |

## 4. Supabase Storage

Overall: **IMPLEMENTED, UNVERIFIED** — bucket configuration is verified; object lifecycle and real-token policies remain.

| Functionality | Status | Evidence / exact remaining work |
|---|---|---|
| Three private buckets | COMPLETE | Live metadata checks pass: `research-pdfs` 50,000,000 bytes; `research-assets` 10,000,000; `profile-avatars` 2,000,000. |
| Policy/adapter implementation | COMPLETE | Installed authenticated SELECT policy and exact-reference owner helper inspected; server adapters and Blob/download transport exist. This is configuration/source verification. |
| Source/asset/avatar uploads and downloads | IMPLEMENTED, UNVERIFIED | Perform real API uploads and authenticated reads; verify bytes/checksums, avatar replace/remove, rejected MIME/size inputs and private caching behavior. |
| Ownership and direct-client permissions | IMPLEMENTED, UNVERIFIED | Test A's downloads and B/ADMIN/guest denial using real tokens. Direct user upload/delete attempts must fail; privileged operations must require scoped ownership/lease locks. |
| Document/asset/avatar cleanup | IMPLEMENTED, UNVERIFIED | Exercise supported deletion and orphan cleanup on controlled fixtures. Confirm object bytes/prefixes and relational references are removed; external failures must remain retryable. |

## 5. Document ingestion

Overall: **IMPLEMENTED, UNVERIFIED** — one actual cloud ingestion through READY and validated index reload has passed; broader failure/recovery and boundary acceptance remains.

| Functionality | Status | Evidence / exact remaining work |
|---|---|---|
| Worker environment and database prerequisites | COMPLETE | Root `.env` loading and required restricted connection pass. Updated persistent worker starts successfully; a real controlled ingestion completed. Long-duration supervision/crash behavior remains pending. |
| API → durable PostgreSQL upload jobs | IMPLEMENTED, UNVERIFIED | Existing real uploads have durable owner-scoped jobs and retained source objects. A controlled retry used the existing scoped queue function successfully. Complete independent authenticated browser/API upload and user-visible progress acceptance remains. |
| Worker claim, lease and heartbeat | COMPLETE | Latest document claimed as attempt 1; lease-protected parse/progress/vector/publish calls and timed heartbeat renewals succeeded. Publication cleared the lease. Crash/expiry/race cases are separate pending checks. |
| Chunk payload and persistence order | COMPLETE | Root cause was the omitted cloud `position` field, not the chunker or SQL. Production serializer now assigns canonical zero-based ordinals; strict worker/decoder validation rejects invalid mappings. Hosted insertion committed 67 chunks at positions 0–66; domain hashes and embedding inputs remain unchanged. No migration/constraint/ranking change. |
| Existing Docling parser | COMPLETE | Actual local synthetic-PDF conversion passed with cached models; crop coordinate/pixel and resource-cleanup regressions pass. This does not verify the cloud worker subprocess pipeline. |
| Isolated worker parsing and parse checkpoint | COMPLETE | Real retained PDF downloaded/checksummed; isolated Docling committed 184 elements and 67 chunks through hosted `job_parse`. Resource-boundary failure tests and Linux enforcement remain pending under recovery/resource acceptance. |
| Real Jina passage embeddings | COMPLETE | 67 real vectors persisted in 50/17 batches using the unchanged model, 1024 dimensions and existing validation/quota split. Real query embeddings are still pending under retrieval acceptance. |
| Elements/chunks/vectors READY publication and reload | COMPLETE | Real revision published READY. API-role reload validated content/provenance hash, manifest, vector checksum, input hashes, canonical positions and re-chunk parity. Rich table/figure/asset/browser lifecycle checks remain in the workflow/Storage gates. |
| Failed parse rollback and controlled retry | COMPLETE | Three failures had retained source PDFs, no asset objects and cleared leases. Valid-lease snapshot confirmed no building checkpoint for the latest failure; existing owner-scoped retry completed on attempt 1 without rebuilding migrations or deleting records. The two earlier uploads remain retryable. |
| Crash, provider failure and recovery matrix | IMPLEMENTED, UNVERIFIED | Crash/restart after source, parse, asset and vector checkpoints. Verify bounded attempts, lease fencing, valid-vector reuse, no duplicate rows and no ready publication after deletion/cancellation. Test corrupt PDFs, unavailable providers and missing models. |

## 6. Retrieval and generation

Overall: **IMPLEMENTED, UNVERIFIED** — real cloud index reload/parity passed; real query retrieval and grounded generation remain pending.

| Functionality | Status | Evidence / exact remaining work |
|---|---|---|
| Existing ranking and deterministic citation checks | COMPLETE | Local retrieval/citation regressions and float32 serialization fixtures pass. Exact NumPy cosine/section scoring, Jina model and generation acceptance rules were retained. |
| Retrieval from real Supabase revisions | IMPLEMENTED, UNVERIFIED | Ready cloud index reload and canonical chunk/hash/vector parity now pass for the accepted paper. Retrieve with a real Jina query and compare ordered passages/scores/provenance with the unchanged exact pipeline. Reuse this revision; no re-embedding is needed. |
| Grounded Groq generation | IMPLEMENTED, UNVERIFIED | Ask answerable/unanswerable questions over live retrieved evidence; verify existing success/refusal and provider-error behavior. No live Groq answer was verified in this session. |
| Citation resolution in migrated workspace | IMPLEMENTED, UNVERIFIED | Check returned references against actual owned chunks/pages/elements, evidence display and reader navigation. Syntax/provenance validation is not proof of semantic support. |
| Usage persistence and ADMIN dashboard | IMPLEMENTED, UNVERIFIED | Verify real success/failure usage rows, totals/cache/cost estimates, dashboard APIs and USER rejection/demotion with live roles. Existing dashboard behavior remains. |
| Evaluation/CSV lifecycle | IMPLEMENTED, UNVERIFIED | Create a live owned evaluation, update labels, compare metrics and export/import labels. Foreign/unknown record IDs must be rejected atomically. No legacy evaluation data is imported. |

## 7. Frontend/backend integration

Overall: **IMPLEMENTED, UNVERIFIED** — current build/tests pass; valid-session workspace acceptance remains.

| Functionality | Status | Evidence / exact remaining work |
|---|---|---|
| Environment names and public-config agreement | COMPLETE | Backend uses root `.env`/process settings; frontend `.env` is supported by Vite and matches backend public URL/key. `.env.local` is optional. No real values were overwritten. |
| Liveness/readiness and invalid-token denial | COMPLETE | Real-database HTTP checks returned 200/200/401/401. Readiness is separate from liveness. |
| Protected React routes and Auth state | IMPLEMENTED, UNVERIFIED | Local route/state/SDK tests pass; exercise real landing/login/library/profile/workspace/ADMIN routing, refresh, logout and returning sessions. |
| Valid-token API authorization | IMPLEMENTED, UNVERIFIED | Native verifier and fresh-profile lookup exist; test actual valid email/Google access tokens across all protected endpoints, inactive profiles and role changes. No frontend-selected owner grants access. |
| Document lifecycle and private progress/assets | IMPLEMENTED, UNVERIFIED | Verify upload → progress → ready → reader/search/evaluation → retry/delete from the running browser/API/worker. Test authenticated SSE and polling fallback. |
| Error handling in complete flows | IMPLEMENTED, UNVERIFIED | Local config/database/Auth/PKCE errors have clear messages and tests; exercise expired links, provider outages, stale sessions, failed jobs and cleanup failures with live dependencies. |
| Local running processes | COMPLETE | Updated persistent worker is running; API `/api/ready` and frontend HTTP return 200. Ignored `.cache/local-services.json` records current process identities. Browser Auth/workspace acceptance remains separate. |

## 8. Security and deployment readiness

Overall: **INCOMPLETE** — application boundaries exist; hosted operational controls and release acceptance remain.

| Functionality | Status | Evidence / exact remaining work |
|---|---|---|
| Local secret configuration/diagnostics boundary | COMPLETE | Secret fields are excluded from repr; example placeholders restored; secret-filtered parser environment and sanitized API/pool errors tested. Root/ frontend environment values are kept private. |
| Earlier exposure remediation confirmation | BLOCKED | A populated example file was exposed earlier in this session and sanitized. The API password was subsequently replaced. Privately confirm remediation of the previously affected worker password/server key; no unrelated credential rotation or secret values are requested here. |
| Full production log/secret-injection review | INCOMPLETE | Finish reviewing worker/provider traceback paths and deployment logs. Configure least-privilege API/worker environment injection; preliminary Compose currently supplies the same `.env` to both services. |
| Effective RLS/API/Storage security acceptance | IMPLEMENTED, UNVERIFIED | Complete the real A/B/ADMIN negative matrix, inactive-account checks, demotion and deletion races. Catalogs and mocks are insufficient proof. |
| Application resource controls | IMPLEMENTED, UNVERIFIED | Upload/body/concurrency/admission/parser/Jina budgets exist. Exercise actual boundary requests and measure representative worker RAM/CPU/runtime, including Linux/container enforcement. |
| Docker/Compose artifacts | IMPLEMENTED, UNVERIFIED | Non-root runtime, read-only containers, resource limits and restart policy are prepared. Images have not been built/run; model-cache volume is not provisioned by the template. |
| Linux/Docker verification environment | BLOCKED | No usable Docker/Linux execution environment was established in this session. An operator-provided environment is needed for image build, cache provisioning and hosted limits testing. No purchase/upgrade is required by the code migration itself. |
| Production proxy/TLS/abuse controls and runbook | INCOMPLETE | Configure HTTPS, exact CORS, proxy body/time/rate limits, process supervision, monitoring and temp/orphan cleanup; document outage/recovery procedures and measured capacity. |
| Production Auth URLs and hosting selection | BLOCKED | Final frontend/API hosts are undecided. Operator must add exact production Supabase redirects/Site URL and Google origin/consent configuration once selected. The sending subdomain is not an application host. |
| Deployment/publishing | BLOCKED | Requires explicit user approval after acceptance and concrete deployment configuration are ready. No commit, push, deployment, paid service or plan upgrade occurred. |

## Current-session completion

1. Inspected and preserved the existing migration checkpoint and uncommitted source. Traced the application 503 to `GET /api/me` and its backend configuration/database dependency, rather than assuming a missing Google exchange.
2. Corrected root environment loading, placeholder/missing-role diagnostics, secret-safe representations and worker startup errors. Frontend `.env` is correctly supported.
3. Retained the SDK's automatic PKCE exchange; hardened exact callback URLs, safe destinations, account-validation navigation, reset guards and cancellation/expiry/503 messages. Added installed-SDK regression coverage without a second session mechanism.
4. Added database readiness, off-event-loop profile loading, safe database failure handling, invalid JWT-claim checks and nullable Google-picture handling.
5. Removed the parser's API import so it cannot reload server secrets; extracted PDF image utility preserves pixels/provenance and closes PDFium resources. Parser child disables dotenv loading.
6. Prepared branded existing-slot Auth email templates and precise hosted-dashboard instructions. No hosted template save or new notification/passwordless behavior was performed.
7. Diagnosed missing CA, pooler role-password-format rejection and the temporarily stale API URL password. Supplied the official public CA without weakening TLS or changing operator values; the user's final password correction cleared both connection checks.
8. Completed read-only schema/profile/API checks and the 263/20/build regression verification. Updated this assessment and runtime documentation. No live paper, embeddings, answer, evaluation or cleanup fixture was created during these read-only checks.
9. Fixed the demonstrated ingestion chunk-position defect without schema/domain/provider/ranking changes; 269 backend regressions pass. Inspected retained source/asset/job state, confirmed the latest failed parse left no building checkpoint, and completed a real controlled retry through 184 elements, 67 Jina vectors, READY and validated index reload. Restarted exactly one updated worker and verified local API/frontend availability. No live Groq answer, evaluation or destructive cleanup was performed.

The focused chunk-position fix and its live retry are complete. Credentials/connectivity are not blockers. Broader implementation scope remains unchanged; remaining work follows the user's five acceptance stages and must distinguish this verified worker milestone from pending browser/provider/security checks.

## Remaining tasks in dependency order

| Stage | Tasks and acceptance exit | Manual dependency |
|---|---|---|
| 1. Auth and running local application | Local services/readiness are now verified. Complete Google callback → valid `/api/me` → library, native signup/password login, recovery, email change, browser refresh/reopen/sign-out and hosted template save/delivery. | Controlled inbox/browser interactions; dashboard template/secure-email-change checks. |
| 2. First complete cloud ingestion | Worker milestone is accepted: real source/Docling/Jina/checkpoints/READY/reload. Complete authenticated API/browser upload/progress and retrieval with a real Jina query, using the accepted paper/index where possible. | Authenticated workspace from stage 1. Existing provider quotas/configuration. |
| 3. Complete ResearchLens workflow | Exercise reader/tables/figures/export/search/Groq/citations/evaluations/usage and ADMIN analytics. Compare exact retrieval against the unchanged pipeline. | Intended ADMIN provisioning and live account/session. |
| 4. Security and recovery | Establish A/B/ADMIN sessions; test ID substitution and direct Storage/SQL boundaries across private paths. Test crash/lease expiry, valid-vector reuse, provider failures, quotas, malformed data, demotion, deletion races/cleanup and secret/log boundaries on controlled fixtures. | Operator role changes and earlier exposure-remediation confirmation. No destructive action on existing user data. |
| 5. Deployment preparation and approval | Build/run on Linux; provision offline models/public CA, measure limits and size host; configure proxy/TLS/CORS/monitoring/restart/cleanup and exact production Auth URLs. Complete runbook and present the concrete deployment for approval. | Available Linux/Docker environment, final hosts/domain choices and dashboard URL changes. Deployment remains separately approval-gated. |

Estimate: **five staged acceptance gates are the roadmap**, with local availability in stage 1 and the first cloud-worker milestone in stage 2 now verified. Remaining work is acceptance and demonstrated corrective fixes, not new architecture builds. Elapsed time depends on pending browser/email/operator access and failure tests; one successful ingestion does not estimate the remaining security/Linux work.

Shortest safe path: use the now-working credentials, finish one real signed-in user's complete new-paper flow first, then prove two-user/ADMIN isolation and recovery, then verify the hosting runtime. Keep the existing schema, native Auth/SMTP, exact ranking and providers. Handle broader relevance calibration/semantic-citation research as the separately documented Phase 2 work; do not silently make it a new migration feature set or declare it completed by this migration.
