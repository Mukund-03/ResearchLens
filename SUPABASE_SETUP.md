# ResearchLens Supabase implementation and operator setup

Updated 2026-11-10. Project: `odhvvdqecmqyapmlfqmk`. Detailed assessment: [SUPABASE_STATUS.md](SUPABASE_STATUS.md).

## Status and verification boundary

The application code now uses Supabase Auth, restricted PostgreSQL connections and private Storage. The old local dataset is disconnected from the supported FastAPI application. No legacy application data was imported, backed up, deleted or converted.

Applied remotely: six foundation/lifecycle/Storage/cleanup/audit/admission migrations, whose versions/names matched hosted history on 2026-11-09. Do not replay them. Today's read-only checks confirm seven RLS application tables, pgvector 0.8.2 with 1024 dimensions, 71 validated constraints, 30 valid/ready indexes and three private buckets with their expected limits. One confirmed Google account has an active USER profile. Both restricted runtime logins now connect. The prior advisor/denial audit was performed on 2026-11-09; live multi-user ownership acceptance remains pending.

**Live acceptance is partial.** The latest uploaded paper now passed a controlled hosted retry through real isolated Docling, 184 elements, 67 ordered chunks, real 1024-dimensional Jina embeddings, READY publication and validated cloud-index reload. One updated worker runs; the local API readiness and frontend HTTP checks return 200. The backend's latest 269 passing tests and prior frontend 20 tests/build are regression evidence, separate from this live run. Browser OAuth/email delivery, real query/Groq, two-user RLS/Storage, deletion/recovery and hosted Linux limits remain pending.

The user configured Namecheap/Resend sending-domain verification, native Supabase SMTP with sender **ResearchLens <no-reply@auth.researchlens.mukundstack.me>**, Google Cloud OAuth and exact local Supabase redirects. These are operator-confirmed dashboard actions; actual delivery and complete browser outcomes remain to test. Branded email bodies are local prepared artifacts under `supabase/email-templates/`; hosted inspection/save requires dashboard access.

## 1. Restricted database credentials

In Supabase Connect, copy the connection hostname/port/database appropriate for your network. Use the session pooler if IPv4 connectivity requires it; do not purchase an IPv4 add-on just for development. Direct PostgreSQL is suitable with IPv6. Do not copy the `postgres` username into the runtime configuration. Custom-role pooler usernames generally include `researchlens_api.<project_ref>` or `researchlens_worker.<project_ref>`; confirm the Connect instructions for the selected pooler.

The existing development API/worker passwords are separately configured and both connections are verified. The following provisioning procedure is for a new environment or a demonstrated credential issue; preserve working credentials during normal continuation. As an operator in the SQL editor, provision two distinct strong passwords:

```sql
alter role researchlens_api password '<unique API password>';
alter role researchlens_worker password '<unique worker password>';
```

Replace placeholders privately in the dashboard, or use a password manager/operator PostgreSQL client. Do not send passwords in chat, commit them, or place them in a shell command history. The role creator already has operator ADMIN membership; the audit migration enabled SET for postgres. Neither runtime role receives postgres membership.

Set server-only environment variables in the real project-root `.env` or host environment. `.env.example` is a template and is never loaded. Process values take precedence, and running processes must restart after file changes. URL-encode only the password portion of connection URLs, once.

Use TLS with hostname/certificate verification (`sslmode=verify-full`) for deployment. `src/cloud/database.py` supplies the public `src/cloud/certs/supabase-prod-ca-2021.crt` for hosted Supabase verified connections if no `sslrootcert` URL option or `PGSSLROOTCERT` was provided. Explicit operator CA configuration takes precedence; no SSL mode is weakened and no certificate is downloaded at startup. The current API uses full verification; the worker currently uses `require` and must use verified TLS on its deployment host. See `src/cloud/certs/README.md` for provenance/rotation. Transaction pooling retains disabled prepared statements and transaction-local identity; session pooling is the initial recommendation. API/worker pools have at most four/two connections.

Keep `researchlens` and `researchlens_private` out of Data API **Exposed schemas**. Neither anon nor authenticated has application table access. Do not add broad grants or change runtime connections to postgres/service-role to bypass an error.

## 2. API keys and frontend environment

In Dashboard → Settings → API Keys obtain the publishable key and a server-only secret key (legacy anon/service_role keys are supported by the HTTP adapter as well).

Backend:

- `SUPABASE_URL=https://odhvvdqecmqyapmlfqmk.supabase.co`
- `SUPABASE_PUBLISHABLE_KEY`: publishable or legacy anon key.
- `DATABASE_URL`: restricted API login.
- `WORKER_DATABASE_URL`: restricted worker login.
- `SUPABASE_SECRET_KEY`: server-only secret or legacy service_role key.
- Existing `JINA_API_KEY` and `GROQ_API_KEY`.
- `FRONTEND_ORIGINS`: exact comma-separated frontend origins.

Frontend `frontend/.env` or `frontend/.env.local` (Vite supports both; `.env.local` overrides `.env`):

```env
VITE_API_BASE_URL=http://localhost:8000
VITE_SUPABASE_URL=https://odhvvdqecmqyapmlfqmk.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=<publishable key>
```

Vite variables are public build-time values. Never put a database password, secret/service_role key, OAuth client secret, Jina or Groq key in any `VITE_*` variable. Rebuild after changing production frontend values. The current example contains placeholders. An earlier populated-example exposure was reported and sanitized; track confirmation of the affected-credential remediation privately, as recorded in `SUPABASE_STATUS.md`.

The API validates tokens by calling native Auth `GET /auth/v1/user`, then checks project issuer, authenticated audience/role, expiration, subject and verified email. No unsigned decoded JWT grants access. Every protected request loads the current profile through the restricted database identity. Auth availability is therefore an application dependency; outage/expired sessions fail closed.

## 3. Email authentication

Current operator configuration: Resend's sending domain is verified and its Supabase SMTP integration is configured. Keep that integration; no separate Resend API implementation is used. The sending subdomain is an email identity, not the frontend Site URL. Site URL remains `http://localhost:5173` until final deployment configuration.

Dashboard → Authentication → Providers/Sign In:

1. Enable email/password signup and **Confirm email**.
2. Keep **Secure email change** enabled. Supabase's native flow verifies changes; the application never writes an email to its own tables.
3. Configure password length/strength, signup rate limits and abuse protection.
4. Configure custom SMTP for actual public users. Supabase's default email service is limited and not appropriate for arbitrary production recipients. Sender domain/DNS and provider credentials are operator-owned.
5. Set Site URL to the production frontend. Allow exact local and production callback/reset destinations under Authentication → URL Configuration:
   - `http://localhost:5173/auth/callback`
   - `http://localhost:5173/reset-password`
   - equivalent `127.0.0.1` entries only if used;
   - `https://<frontend-host>/auth/callback`
   - `https://<frontend-host>/reset-password`
6. The frontend now sends exact `/auth/callback` or `/reset-password` URLs, matching the local allowlist. Safe return destinations stay in tab session storage; no wildcard/query allowlist expansion is needed. `localhost` and `127.0.0.1` have separate browser storage.
7. Follow [the email-template instructions](supabase/email-templates/README.md) to inspect/save/reopen the existing confirmation, recovery and email-change slots. Customize security notifications only if already enabled; leave unsupported flows/toggles unchanged. Action links use native `{{ .ConfirmationURL }}`. Test delivered links in the originating browser and inspect mail-client rendering.

Registration with an unverified Auth account cannot use workspace APIs. Password reset and email changes use Supabase JS, not an application password database. Logout clears the browser session; ordinary Supabase access tokens may remain valid until their short expiry after logout. Inactive/deleting profiles are rejected immediately regardless of token expiry.

## 4. Google OAuth / OpenID Connect

The user has already configured a Web application client in the ResearchLens Google Cloud project, both local JavaScript origins, the hosted Supabase callback, the Supabase Google provider and four exact local callback/reset redirects. The live provider settings and an existing confirmed Google USER profile were verified. Complete browser `/auth/callback` → valid `/api/me` → workspace acceptance is still pending; do not recreate the client or rotate its working credentials.

Google Cloud Console:

1. Create/select the intended project; configure OAuth consent, app name, support email, authorized domains and requested identity scopes (`openid`, `email`, `profile`).
2. Create an OAuth client of type **Web application**.
3. Authorized redirect URI: `https://odhvvdqecmqyapmlfqmk.supabase.co/auth/v1/callback` (confirm with Supabase's provider panel).
4. Authorized JavaScript origins: local frontend origins and the final production origin. Add testing users while the Google app is in testing mode; publish/verify the consent configuration as required by Google.
5. Copy client ID/secret into Supabase's Google provider configuration. Store the secret only there; no frontend/backend Google secret is needed for hosted Supabase OAuth.
6. Enable Google sign-in in Supabase, and test the frontend callback allowlist.

The frontend calls native `signInWithOAuth({provider:'google'})`. New users receive USER via the Auth insert trigger, independent of supplied metadata/email. Returning users reuse the native identity. Use Supabase's verified-email identity linking rules; do not manually merge application data or permit linking to an arbitrary supplied UUID. Test an email/password account and Google identity with the same verified email. Do not implement a public account-linking/role-change endpoint. Google picture fallback uses a Google identity and an HTTPS googleusercontent host; custom private avatars override it.

The one Supabase JS client owns PKCE exchange and persistent refresh. The callback waits for the native SDK and validated backend account; it must not exchange the one-time code twice. The reported application 503 was on `/api/me`; root environment, TLS trust and API-role password blockers are now cleared. Restart the current API before retrying browser sign-in.

## 5. First ADMIN

Create and verify a real account using the normal Auth flow. Obtain its Auth UUID from Authentication → Users, verify the person/operator, then run operator SQL:

```sql
update researchlens.profiles set role='ADMIN'
where user_id='<verified Auth UUID>'::uuid and is_active;
```

Review affected rows. Demotion uses the same operator procedure with USER. Registration metadata and client emails do not control roles. There is no public promotion API. ADMIN is checked afresh by every dashboard request, including direct calls; document policies grant no cross-user access.

## 6. Buckets and ownership

Already created privately:

| Bucket | Contents | Per-object ceiling |
|---|---|---|
| research-pdfs | Original PDF | 50,000,000 bytes |
| research-assets | Normalized extracted PNG assets | 10,000,000 bytes |
| profile-avatars | Normalized PNG avatars | 2,000,000 bytes |

Storage download policies require an active user plus the exact current owned database reference. No direct client upload/delete policy exists. Backend/worker writes use the secret key **only after scoped PostgreSQL functions acquire ownership/lease locks**. Authenticated downloads carry the user's token, so Storage RLS complements backend checks. Images use authenticated Blobs and private/no-store responses; SSE carries a Bearer token with authenticated polling fallback. No signed URLs are needed initially.

Avatars accept actual PNG/JPEG/WebP bytes up to 2 MB and 16 megapixels, convert to RGB PNG, strip metadata and scale to 512 pixels. Source paths are `owner/document/source.pdf`; extracted paths are `owner/document/revision/element.png`; avatar paths are `owner/random-uuid.png`.

Uploads use complete-byte SHA-256 deduplication **within one owner only**. Failed uploads remain pending, can be retried by reupload, and are cleaned after 24 hours. Failed analyses retry through the library. Deletion first tombstones records and revokes leases; the worker deletes Storage prefixes via Storage's API before removing relational rows. Storage's metadata tables are never used to delete object bytes directly.

## 7. Worker and recovery

Secret-safe checks before startup:

```powershell
.venv/Scripts/python.exe -B -m src.cloud.check
.venv/Scripts/python.exe -B -m src.cloud.check --live
```

The live command is read-only: it checks restricted connections/schema, aggregate Auth metadata and private bucket settings. It does not claim jobs, upload files, create users, send email or delete data. Safe classifications distinguish missing CA, rejected role/password format and connectivity failures. `/api/health` checks liveness only; `/api/ready` additionally checks the restricted API connection.

Start exactly one API process and one worker initially:

```powershell
.venv/Scripts/python.exe -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
.venv/Scripts/python.exe -m src.cloud.worker
npm --prefix frontend run dev
```

Before starting the worker, ensure its local Docling model cache contains the models used by the supported parser (the installed baseline model assets were available locally). Network downloads are disabled in the parser child. Preload assets during an operator-controlled build/provisioning step and mount the cache at the runtime user's home cache location. A missing model fails safely and is retryable; do not enable ad hoc public-request downloads.

Jobs live in documents, with attempts, stage/progress, retry time and a two-minute fenced lease. A heartbeat renews every 25 seconds. Three attempts maximum; expired final attempts become failed. Exactly one job is processed at a time. Each parse uses a temporary directory, child process and 300-second deadline, a 4 GiB process-memory ceiling, 100-page ceiling, at most 50,000 elements / 5,000 chunks, 64 MB parsed artifact and 10 MB total assets. Linux also applies CPU/file limits. Windows memory Job Objects and a real synthetic parse were verified; Linux/container resource behaviour still needs verification.

Parsed content and asset references checkpoint before embedding. A missing referenced asset is reconstructed and checksum-checked from the source only on recovery. Existing valid vectors resume without Jina calls. Each batch validates dimensions/count/finite values/nonzero norm and stores float32 pgvector values with explicit positions/input hashes. A complete ordered manifest plus vector checksum is required before ready publication. Asset upload failures, cancelled leases, malformed vectors and failed parsing cannot mark ready.

Chunk positions are persistence metadata: `TextChunk.to_dict()` retains the domain schema without ordinals, while `src/cloud/codec.py::encode_chunks` adds consecutive zero-based `position` values in the list order returned by `LayoutAwareChunker`. The worker and persisted decoder reject missing/null/noninteger/duplicate/gapped/reordered positions. Do not sort or default missing positions, relax the SQL constraints, or edit applied migrations to address a producer mismatch. The 2026-11-10 omitted-position failure was fixed at this serialization boundary; live `job_parse` now commits positions 0–66 for the accepted 67-chunk paper.

The failed `job_parse` statement shares one transaction with revision/element/chunk insertion; its failure rolls back that checkpoint. `job_fail` separately queues the next bounded attempt or marks the third attempt failed and clears its lease. For an uploaded failed document, use the existing library Retry action (`POST /api/documents/{id}/retry`), which invokes owner-scoped `retry_document`. No manual record deletion, migration replay or reupload is required. The latest failure's lease-scoped snapshot confirmed no building revision, and its controlled retry completed on attempt 1; two earlier failed uploads retain their sources and remain retryable. Do not infer absence of unfinished rows from API RLS visibility alone.

Exact retrieval still reloads a single owned revision and invokes the same NumPy cosine/section-ranking code. No HNSW, SQL similarity ranking or changed evidence threshold is introduced. A revision/model or chunking change requires explicit rebuild/parity work; there is no silent model conversion.

The API's Jina quota is partitioned to 25 RPM/25K TPM and worker to 75 RPM/75K TPM, with independent explicit limiters. Run one process of each; replicas require coordinated budgets. Cost-sensitive endpoints have per-user/global minute budgets. Incoming bodies are capped before multipart parsing and concurrent requests are bounded; reverse proxy timeouts/rate limits are still needed for slow clients and public DoS protection.

Admission caps: 100 MB/user, 900 MB app PDF/assets budget (with temporary asset reservations), two pending jobs/user and eight globally, plus conservative database headroom. Parser limits can reject unusually large/image-heavy papers. These are resource limits, not calibrated relevance thresholds.

## 8. Evaluation, usage and deletion

Evaluation runs remain owner-scoped, including global-within-user list/metrics/CSV. CSV only updates labels for existing owned records; new/foreign record IDs are rejected and writes are atomic. Draft question construction is local, but its query retrieval calls Jina. Historical datasets are never imported.

The existing Groq dashboard and metrics are retained. Metadata-only usage records are fresh and global for ADMIN analytics, retain original cost estimation semantics and expire after 90 days. Estimates are not bills; rejected generations can consume unreported provider tokens. No document text/question/credential is stored in usage telemetry.

Account deletion deactivates the profile and tombstones every document/job in one transaction. Heartbeats/publication reject the old lease. The worker removes PDFs/assets, documents/revisions/elements/chunks/vectors/evaluations and related usage records, then avatar objects. A deletion marker remains until **native Auth admin deletion** succeeds; a transient Auth/Storage failure remains retryable. Native Auth deletion cascades the final profile only after application documents are gone. Do not bypass this workflow by deleting Auth users directly in the dashboard.

Cleanup failure is logged and retried; it does not block new ingestion forever. Crashed/replaced avatar objects are swept under profile locks. Temporary parser files are disposable; a killed host's temporary files need a host/container TTL cleanup policy.

## 9. Hosting recommendation and cost

Use a persistent Linux VM/container with one FastAPI process and one ingestion worker, plus Supabase Free and a free static frontend. Start with **8 GB VM RAM if both processes share a host**, allowing up to 4 GiB for the parser plus Python/domain data and API overhead; downsize only after measuring representative papers. A 4 GB host may suffice for many PDFs with a lower tested parser budget, but it cannot reliably promise a 4 GiB parser plus API/worker overhead. Supabase database compute cannot run Docling.

A small unmanaged VM is usually the lowest recurring cost, but the operator owns patching, TLS, firewall, restart supervision, secrets and monitoring. Hetzner's official current cloud catalog/price-adjustment pages list inexpensive 4/8 GB shared CPU options; availability, region, IPv4 and tax change the payable amount. Confirm the final selected SKU before purchase. No VM was purchased.

Render is simpler operationally (managed web service and persistent background worker), but two appropriately sized paid services usually cost more than a single VM. Its smallest 512 MB/free service is unsuitable for this parser. Railway-style usage billing is another option if a hard spend cap and measured memory/runtime are acceptable. No exact unverified bill or provider availability is promised.

Current official Supabase pricing: Free has 500 MB database, shared CPU/500 MB RAM, 1 GB Storage, 50K Auth MAU, 5 GB uncached plus 5 GB cached egress, and inactivity pausing after one week. Free upload maximum is 50 MB. Native outbound-email limits/provider delivery are a more immediate Auth constraint than MAU for ten users.

For 100 papers at 150–300 chunks each, vector bodies consume approximately 61–123 MB (`4*1024+8` bytes/vector). Chunk text, relational/TOAST/index overhead and parsed elements add workload-dependent space, often tens to hundreds of MB. At 4 MB PDF + 1 MB assets/paper, Storage is approximately 500 MB plus avatars. At 8 MB + 3 MB assets/paper it exceeds the Free Storage allowance. The real empty database was approximately 12 MB when inspected. Monitor actual database/Storage size and egress before upgrading; approximate indexing is not a solution to Storage limits.

Official references checked for this implementation:
- [Supabase pricing](https://supabase.com/pricing)
- [Storage upload limits](https://supabase.com/docs/guides/storage/uploads/file-limits)
- [Supabase API key types](https://supabase.com/docs/guides/getting-started/api-keys)
- [Google sign-in](https://supabase.com/docs/guides/auth/social-sign-in/auth-google)
- [Password authentication](https://supabase.com/docs/guides/auth/passwords)
- [Identity linking](https://supabase.com/docs/guides/auth/auth-identity-linking)
- [Render compute plans](https://render.com/docs/compute-plans)
- [Hetzner cloud catalog](https://www.hetzner.com/cloud/cost-optimized/)

## 10. Required live acceptance before deployment

1. Configure credentials and run both processes. Verify runtime login checks; API must refuse postgres, owner or BYPASSRLS connections. Do not disable the checks.
2. Register/verify user A, register/verify user B, provision one ADMIN. Verify email delivery, reset, secure email change, Google first/returning sign-in and same-email linking. Refresh/reopen browser and sign out.
3. A uploads a new synthetic PDF; B and ADMIN attempt every document/status/reader/outline/table/figure/PDF/export/search/generation/evaluation endpoint using A's IDs. All must return 404/403 without private content. Test direct Storage downloads and writes with A/B tokens.
4. Verify normal workspace features, complete tables/provenance, citations and previous evaluation metrics. Compare exact vector results on representative papers with the original pipeline using new controlled test data.
5. Kill/restart worker after source upload, parse checkpoint, asset upload and a vector batch. Verify eventual ready/failed status, no duplicate chunks/vectors, and reuse of existing vectors.
6. Delete a paper and an account during parsing/embedding/upload. Verify immediate denial, no ready publication, all Storage prefixes gone and all relational data/jobs/usage/profile/Auth user gone. Simulate Storage/Auth failures and retry.
7. Exercise upload/file/page/asset/queue/database quotas, corrupted content/vectors, simultaneous requests and missing models. Inspect bounded memory/CPU and cleanup.
8. Confirm only ADMIN can call every analytics API and that demotion is effective on the next request.
9. Verify TLS/CORS/reverse proxy request-body/time/rate limits, container/VM memory/PID limits, persistent model cache, restart supervision, logs without secrets/questions and worker cleanup monitoring.
10. Docker/Linux deployment artifact is preparation only until built and these checks pass. Do not call the application deployment-ready based only on source code, unit tests or migrations.

## Recovery / rollout

Review migrations and configure in an isolated development environment first. The production schema is already initialized empty in the selected project. No destructive down migration or legacy importer is provided. Stop API/worker to pause rollout; use forward corrective migrations for schema issues and fenced jobs for recovery. Never revert the supported API to unauthenticated local storage to resolve a cloud outage. Retain the legacy prototype only as unmaintained source, not as a public fallback.

The original survey is now reconciled in [PHASE2_REPORT.md](PHASE2_REPORT.md): Phase 2 is G01–G04 and G25–G27 only. Retrieval/evidence calibration, evaluation metrics and semantic support are later phases and were not started. Hosted abuse controls and platform acceptance remain deployment prerequisites.

### Phase 2 operator configuration (prepared, not deployed)

Review `20261112150000_researchlens_phase2_boundaries.sql` and apply it to a development Supabase project before any production rollout. It adds conditional upload cleanup and fixes atomic retry caps/transitions; it does not delete research data or change Storage/RLS ownership. The local SQL fixture exercised lifecycle/RLS with a substituted vector type because pgvector is unavailable on the development host; hosted pgvector integration remains required.

Set `FRONTEND_ORIGINS` to exact local/deployed origins. Parser settings in `.env.example` are bounded: pages ≤100, wall time/CPU ≤300 seconds, memory 512–4096 MB, ingestion 60–1800 seconds (default 1200). `PARSER_MODEL_CACHE` is the root Hugging Face cache with its `hub/` directory; provision all installed Docling models offline, readable by the runtime user. Both API structural preflight and the durable parser run without network downloads. `PARSER_STAGING_ROOT` must be a dedicated writable directory. `RECORD_SEARCH_EVALUATIONS=false` disables automatic question/passage persistence; explicit draft evaluations still retain owner-private content.

Compose now passes only each component's required database/provider credentials and mounts `/models` read-only. API 2 GiB and worker 5 GiB ceilings are illustrative sizing for an 8 GB shared host, including a 512 MB admission child and a configurable parser allowance. Benchmark actual papers; Linux additionally caps parser memory below the worker cgroup ceiling with 768 MB parent headroom. Do not advertise a 4 GiB parser allowance on a smaller host.

Verify Linux kernel Landlock (ABI ≥1), seccomp availability and cgroup CPU/memory/PID limits on the real host. Unsupported Linux isolation fails closed. Run the Linux-specific tests and real offline parsing before exposure; Windows tests do not establish Linux behavior. Windows Job Objects enforce termination/memory/CPU, but native filesystem/network access requires a restricted OS account/firewall/container. Configure bounded DNS resolver timeouts. For multiple API processes/instances, enforce aggregate ingress/rate/SSE/provider limits at the gateway; in-memory limits are per process. Apply a 50,100,000-byte gateway body ceiling plus request timeouts. Monitor failed-upload tombstones, worker leases and staging cleanup without logging content/secrets.

Keep all three buckets private and their existing ownership-reference policies. Keep native Google/email/recovery/secure-email-change settings and redirect allowlists; no dashboard settings were changed in this task. Existing usage retention is 90 days; evaluations/documents have no new automatic deletion policy. Hosting log rotation/retention and research/evaluation retention require operator/product decisions.
