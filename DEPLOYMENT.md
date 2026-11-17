# Private beta deployment runbook

Prepared 2026-11-16. Nothing was deployed, committed, pushed or migrated. The working tree contains the implementation changes. Run the pending acceptance commands before opening the beta. `DEPLOYMENT_IMPLEMENTATION.md` records exactly what ran here.

## Production configuration

Use `deployment/api.env.example` and `deployment/worker.env.example` as **variable-name templates**, then enter actual values privately in the selected hosts. Do not upload the example placeholders as configuration. `APP_ENV=production` disables project `.env` loading across settings, Jina, Groq and API state, hides `/docs`, `/redoc` and `/openapi.json`, and checks configuration before API startup. Missing keys, local/non-HTTPS CORS origins and nonverified database TLS fail startup. Development remains compatible with the existing private `.env`.

| Variable | API on Render | Independent worker | Frontend on Vercel |
|---|---|---|---|
| `APP_ENV` | `production` | `production` | `production` (build environment) |
| `SUPABASE_URL` | HTTPS project URL | Same project | `VITE_SUPABASE_URL` |
| `SUPABASE_PUBLISHABLE_KEY` | Public key | Not needed | `VITE_SUPABASE_PUBLISHABLE_KEY` |
| `SUPABASE_SECRET_KEY` | Server-only Auth/Storage operations | Server-only Storage/cleanup operations | Never |
| `DATABASE_URL` | Restricted `researchlens_api` login | Never | Never |
| `WORKER_DATABASE_URL` | Never | Restricted `researchlens_worker` login | Never |
| `JINA_API_KEY` | Queries, existing 25 RPM / 25K TPM share | Existing 75 RPM / 75K TPM share | Never |
| `GROQ_API_KEY` | Existing grounded generation | Not needed | Never |
| `FRONTEND_ORIGINS` | Exact production frontend HTTPS origin(s), comma-separated | Not needed | Not needed |
| `VITE_API_BASE_URL` | Not needed | Not needed | Exact HTTPS Render origin, no `/api` suffix |
| `VITE_AUTH_PERSIST_SESSION` | Not needed | Not needed | `true` by default; see `SESSION_CONFIGURATION.md` |
| `PARSER_STAGING_ROOT` | `/tmp/researchlens-parser` | `/tmp/researchlens-parser` | Never |
| `PARSER_MODEL_CACHE` | Not needed for PDFium admission | `/models/huggingface` from worker image | Never |
| `RECORD_SEARCH_EVALUATIONS` | `false` | Not needed | Never |
| `PORT` | Supplied by Render; Docker CMD honors it | Not needed | Not needed |

Parser defaults remain 100 pages, 300 seconds wall time, 300 CPU seconds, 4,096 MB address-space/memory budget, 64 MB JSON output, 200 MB monitored staging, 10 MB total assets and 512 assets. `INGESTION_TIMEOUT_SECONDS=1200` remains the worker operation deadline. Do not raise limits to mask failures. A 256 MiB hard tmpfs limit supplements staging monitoring. The API needs its own bounded 512 MB PDF admission child even with a remote worker.

Use session-pooler port 5432 (or a validated direct connection) with username `researchlens_api.PROJECT_REF` / `researchlens_worker.PROJECT_REF`, URL-encoded passwords and `?sslmode=verify-full`. Preserve explicit `sslrootcert` settings or use the shipped Supabase CA. API pool maximum is four; worker maximum is two; prepared statements are disabled. Statement, lock and idle-transaction timeouts stay 15/5/60 seconds. Do not use `postgres`, schema/table owners, superusers, BYPASSRLS or service-role database connections.

All `VITE_*` values are public, included in the JS bundle. Build validation rejects missing public Auth configuration, secret/service-role keys, credential-bearing URLs and server secret variable names. Production endpoints must use HTTPS. The Vercel frontend is static; bearer authentication and ownership are enforced in FastAPI/Supabase, never by CORS alone. Private bucket policies and RLS are unchanged.

## Build and Linux acceptance — run first

On a Docker/Linux machine, from the repository root, **without application secrets as build arguments**:

```bash
docker build --target api -t researchlens-api:beta .
docker build --target worker -t researchlens-worker:beta .
docker build --target isolation-tests -t researchlens-isolation:beta .
docker run --rm --init --network none --read-only --memory 5g --cpus 2 --pids-limit 256 --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:size=256m,mode=1777 researchlens-isolation:beta
```

The worker target initializes exactly the current Docling PDF pipeline during build and includes its public Hugging Face weights plus file checksum manifest. OCR/enrichment models are not added. Runtime children remain offline and keyless. The API target does not include weights. **Do not mount an empty model volume over `/models`**. Runtime images copy application sources only; the `isolation-tests` target additionally contains tests and the synthetic semantic dataset and must not be deployed.

The final command tests actual slow/crashed process reaping and cleanup, native Windows-independent Linux CPU/memory/network/filesystem/fork restrictions, supervisor death, cached Docling conversion, missing offline models, staging/output/render caps and preflight. Linux tests must pass on the **same kernel/security policy as the chosen production hosts**. No `--privileged` or blanket seccomp disabling is an acceptable workaround. A skipped Linux-only check on Windows is not acceptance.

Full suite inside the test image, including Auth, ownership, provider mocks, ingestion concurrency, SSE, citations and figure loading:

```bash
docker run --rm --init --network none --read-only --memory 5g --cpus 2 --pids-limit 256 --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:size=256m,mode=1777 --mount type=bind,src="$(pwd)/supabase",dst=/app/supabase,readonly researchlens-isolation:beta python -B -m unittest discover tests
```

The existing disposable PostgreSQL tests skip if `initdb`/`pg_ctl` are absent in the image. Run them on a Linux/Windows development host with those binaries on PATH, or use the already-passed local Windows result as the SQL fixture evidence; neither result establishes hosted pgvector/Auth acceptance. Do not install a new database service for production.

On a clean local Python 3.13 / Node 22.12+ environment, with existing dependencies installed:

```powershell
.venv/Scripts/python.exe -B -m unittest discover tests
.venv/Scripts/python.exe -B -m unittest discover -s benchmarks/hybrid_retrieval_baseline -p test_*.py
npm --prefix frontend test
npm --prefix frontend run lint
node frontend/node_modules/typescript/bin/tsc -p frontend/tsconfig.app.json --noEmit --incremental false
node frontend/node_modules/typescript/bin/tsc -p frontend/tsconfig.node.json --noEmit --incremental false
npm --prefix frontend run build
git diff --check
```

The original 36 questions, labels, query vectors, source snapshots and dense baseline must remain untouched. Do not rerun exporters/dataset generators over that corpus. Do not treat high provisional benchmark scores or positive raw cosine as calibrated answerability.

## Target host restrictions

| Requirement | Repository mechanism | Host acceptance / limitation |
|---|---|---|
| Native parser termination | Separate process/group; wall timer, cancellation, SIGKILL/wait; Linux parent-death signal | Real slow/crash/CPU/death tests must pass on Linux. |
| Memory/CPU/PIDs | Linux AS/CPU rlimits; seccomp denies process creation; Compose cgroup memory/CPU/PID limits | Compose: API 2 GiB/1 CPU/128 PIDs, worker 5 GiB/2 CPUs/256 PIDs. These are existing preparation budgets, not measured Render/Modal acceptance. |
| Filesystem | Landlock allows runtime/models read and job-directory write; no `.env` or parent `/proc` access | Require supported Landlock/seccomp. Unsupported kernels fail closed as `parser_isolation_unavailable`. |
| Parser network/credentials | Environment allowlist, offline flags, native seccomp; no inherited connections | Worker still needs HTTPS to Supabase/Jina; API to Supabase/Jina/Groq. Restrict **children**, not the whole normal worker network. |
| Output/temp | File/output/asset/count limits, monitored staging, finally cleanup and restart sweep | Polling alone is not a hard aggregate disk quota. Require bounded tmpfs or filesystem quota, read-only root and unprivileged UID. |
| DNS deadlines | Provider socket reads/writes/backoff honor total budgets | `getaddrinfo` uses host DNS. Compose supplies timeout/attempt options; verify host resolver bounds. Unbounded hosted DNS remains an operational limitation. |
| Admission | One API process, fixed existing global/user/operation/SSE/image limits | Keep one instance/worker. Autoscaling/multiple API replicas needs a distributed gateway limiter first. Image limit remains three; global work remains eight. |

**Render:** configure a Docker web service using the root `Dockerfile` (default final `api` target), health path `/api/ready`, and the API environment table. Do not use a native build that bypasses the container controls. Render does not consume Compose resource/tmpfs/PID/security settings automatically. Verify actual kernel support, resource budgets and hard temp-storage restrictions with the provider before enabling uploads. A 512 MB host cannot accommodate a bounded 512 MB admission child plus the API and document working data; no free-tier acceptance is claimed. No paid plan or service was created here. Liveness `/api/health` remains lightweight; readiness checks the restricted database and returns 503 safely on failure. Technical configuration at `/api/system/status` now requires ADMIN. Public `/api/health` and `/api/ready` remain safe liveness/readiness checks.

**Modal candidate worker:** no Modal deployment adapter or subscription was created because the host choice remains open. This worker is a continuous CPU-capable PostgreSQL poller; no GPU is required. A function timeout or ephemeral GPU instance does not establish native process/resource/filesystem confinement. Confirm Landlock/seccomp support, hard temp quotas, bounded CPU/memory/PIDs, SIGTERM handling and sustainable continuous operation before choosing it. If the platform cannot enforce them, the safe alternative is the prepared unprivileged worker Docker image on an operator-controlled Linux host with Compose-equivalent controls. Keep the same database queue and models. If Render cannot confine the **admission child**, run the API image on such a host as well; moving only the worker does not solve that gap. Do not weaken isolation to fit an unsupported host.

## Hosted database and Auth acceptance — before opening beta

Run with real production environment variables privately provisioned; the diagnostic does not apply migrations:

```powershell
.venv/Scripts/python.exe -B -m src.cloud.check --live
```

Reconcile existing hosted migration history with the repository in Supabase's operator dashboard. Specifically check the prepared Phase 2 boundaries and Phase 3 evaluation-integrity migrations and their actual applied status. The earlier report lists them as prepared; this session could not fetch current history. **Do not apply or replay any production migration without separate explicit approval.** Missing required hosted guardrail functions/constraints are a deployment blocker. RLS and bucket checks alone do not prove effective ownership.

Use two real USER sessions A/B and one operator-provisioned ADMIN. The following PowerShell smoke check reads an existing A-owned READY document; it creates no accounts or data. Store tokens only in process environment; do not print them or paste them into logs:

```powershell
$betaApi = 'https://YOUR_BACKEND.onrender.com'
$ownedDocument = 'A_OWNED_DOCUMENT_UUID'
$ownedElement = 'A_OWNED_PICTURE_ELEMENT_ID'
$ownerHeaders = @{Authorization="Bearer $env:BETA_USER_A_TOKEN"}
$foreignHeaders = @{Authorization="Bearer $env:BETA_USER_B_TOKEN"}
(Invoke-WebRequest "$betaApi/api/health").StatusCode
(Invoke-WebRequest "$betaApi/api/ready").StatusCode
(Invoke-WebRequest "$betaApi/api/me" -Headers $ownerHeaders).StatusCode
(Invoke-WebRequest "$betaApi/api/documents/$ownedDocument" -Headers $ownerHeaders).StatusCode
# Expected denial (403/404), never 200:
Invoke-WebRequest "$betaApi/api/documents/$ownedDocument" -Headers $foreignHeaders
Invoke-WebRequest "$betaApi/api/documents/$ownedDocument/pdf" -Headers $foreignHeaders
Invoke-WebRequest "$betaApi/api/documents/$ownedDocument/figures/$ownedElement/image" -Headers $foreignHeaders
# USER must receive 403; intended ADMIN must receive 200:
Invoke-WebRequest "$betaApi/api/admin/usage/overview" -Headers $ownerHeaders
Invoke-WebRequest "$betaApi/api/admin/usage/overview" -Headers @{Authorization="Bearer $env:BETA_ADMIN_TOKEN"}
```

In browsers, verify delivered email confirmation/recovery and Google PKCE sign-in, `/api/me`, reload/refresh and logout; exact `/auth/callback` and `/auth/reset-password` URLs must be allowlisted in Supabase. Inspect only the owner's evaluation records; a B session must never receive A's questions/passages. Repeat figure/PDF denial directly against private Storage with B's user token, and confirm anonymous access is denied. Demote/deactivate the ADMIN/account via the existing operator process and verify the next request's fresh profile check denies it. No browser credentials or actual ownership fixture were supplied in this session.

## Real papers, ingestion and answers

Retain the previous successful real-paper evidence: Sensors 21 pages/91 chunks/24 assets with six complex tables, mental-health 16 pages/74 chunks/17 assets, and the previously verified 40-figure cryptography paper. The existing repeated-body/publisher-header, formulas/multipage table and image-queue tests passed in the initial full suite. These reports are evidence of completed work, not a reason to regenerate benchmarks.

Fresh offline parse/checkpoint parity for the two local representative sources, no providers or database writes:

```powershell
.venv/Scripts/python.exe -B benchmarks/deployment_validation/run_papers.py .cache/ingestion-regression/sensors-23-03919.pdf .cache/ingestion-regression/parse-63b38e90-3b89-4903-98d8-67b2eb74d9bf/source.pdf --output .cache/beta-real-papers.json
```

The output is exclusively created. Use a new filename for another run. Add the local image-heavy source or another paper to the same command if available. The runner uses the actual isolated Docling process, preserves source hashes, checks acceptance and exact JSON/chunk parity, reports page/table/formula/image/multipage/repeated-body counts, and cleans staging. It cannot claim hosted READY, complete scientific extraction or semantic support. On Linux, run the same script with absolute mounted paths and the prepared model cache on the target worker host.

For full hosted acceptance, upload these approved papers through the existing authenticated UI; confirm one job/source per duplicate hash, READY only after valid nonempty extraction/index publication, failed/partial PDFs never READY, repeated text retained, tables/formulas/page attribution and every figure load. Offer two concurrent owner uploads, check health/status/SSE while processing, and restart the worker during one job to verify fenced checkpoint recovery and no duplicate publication. Do not change quotas or retry/reprocess existing production documents just to run this check. Delete only explicit disposable smoke-test data through the normal owner UI afterward.

Ask a few source-inspected questions including one unsupported and one multipart question. Check factual values/units and immediate claim citations against actual pages. Nonpositive raw cosine and quarantined evidence must not reach Groq. Trigger model/provider failure via local fixtures, not production secret corruption. Check evidence-only, partial, insufficient and failed UI states, late responses, same-document revision replacement, logout and three-slot lazy image loading. Native parser cancellation must be a terminated process, not an asyncio-only timeout.

## Frontend and service startup

Once host/migration/runtime acceptance is satisfied and deployment is separately authorized:

1. In Vercel, select the existing repository, root directory `frontend`, Vite framework, Node 22.x, install `npm ci`, build `npm run build`, output `dist`. Enter `APP_ENV=production` and the three public `VITE_*` variables. `frontend/vercel.json` includes SPA callback/profile routes and basic response headers. Use a fixed frontend domain; preview origins are not wildcard-allowed.
2. In Render, select Docker/root `Dockerfile`, enter only the API variables, retain one instance and `/api/ready` health path. The container binds `0.0.0.0:$PORT`, disables access logs that can echo URL contents, and keeps one Uvicorn worker. Verify CORS accepts the frontend origin and rejects an unrelated origin. Configure the actual hard resource/security controls established above.
3. Start exactly one independent worker from `researchlens-worker:beta`, using only worker variables, with the verified host controls. `python -m src.cloud.worker` is its command. SIGTERM/SIGINT sets cancellation; parser work is killed/reaped; database leases/checkpoints permit recovery. Pools/HTTP clients close even if startup staging cleanup fails. Configure at least a 60-second stop grace period; existing SQL lease recovery remains the fallback for abrupt host death.
4. Repeat readiness, Auth/ownership, one real ingestion/answer and figure browser smoke checks using final domains before inviting users. Roll back application images if acceptance fails; never reset database state or replay migrations as rollback.

For operator-controlled Linux staging using the unchanged architecture and privately supplied local development environment:

```bash
docker compose build
docker compose up -d api worker
docker compose logs --tail 50 api worker
docker compose stop
```

These commands start services **when the operator chooses to run them**. This session did not run them. Compose passes separate API/worker credentials, maintains original limits, provides read-only roots, bounded tmpfs, DNS options, dropped capabilities and init/reaping. Do not increase worker/replica counts without revisiting aggregate admission/provider shares.

## Logging, retention and deferred verification

Operational events contain IDs, counts, durations and safe failure categories; parser/export failures log exception classes rather than document filenames/text. Provider bodies stay behind adapters. Search content recording stays off by default; explicit evaluation questions/passages remain owner-private. Optional telemetry failure cannot fail an otherwise valid query.

Usage metadata cleanup is 90 days, performed by the existing worker. Documents, assets and explicit evaluations have no invented automatic expiry: they remain until owner/document/account deletion triggers the durable cleanup path. Failed/upload tombstones and missing-asset recovery retain existing policies. Temporary parser directories are removed on return and swept after supervisor death; hard tmpfs bounds storage while a process runs. Local benchmark artifacts contain private research content; keep them outside deployed images and web roots. Host log retention is an operator setting, not an application promise.

G22/G23 remains offline: manually review `benchmarks/semantic_verification/REVIEW.md`/dataset, then run `run_experiment.py --live` with the existing Groq key. It records false acceptance/rejection, four-way accuracy, latency, tokens and optional cost rates. No live semantic result was measured here; no synchronous verifier was inserted. A larger human-reviewed benchmark, calibrated answerability and semantic verification are safe to defer for the initial beta.
