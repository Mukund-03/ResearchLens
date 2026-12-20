# ResearchLens Production Deployment & Operations Guide

ResearchLens is deployed across four separated platforms. This guide documents the authoritative production topology, environment variable boundaries, container build/acceptance commands, and operational procedures for the Azure Ubuntu VM ingestion worker.

> [!NOTE]
> Hosted dashboard settings (Render tier, Vercel domain/redirects, Supabase Auth policies, applied remote migrations, and Azure VM SKU/resource names) are managed externally by the operator and are marked as **operator-verified** where they cannot be verified from repository files alone.

---

## 1. Current Deployment Topology

| Component | Host / Service | Repository Target / Entry | Primary Responsibilities |
|---|---|---|---|
| **Frontend** | **Vercel** | `frontend/` (`npm run build` → `dist`) | Static React 19 + Vite SPA, Supabase Auth PKCE UI, workspace views, progressive figure queue |
| **Backend API** | **Render** | `Dockerfile` (`--target api`), `uvicorn src.api.main:app` | FastAPI orchestration, token/profile verification, PDF admission & preflight, hybrid retrieval, Groq synthesis, figure streaming, SSE |
| **Database, Auth & Storage** | **Supabase** | `supabase/migrations/` | PostgreSQL + `pgvector` (1024-dim), Auth + RLS, three private Storage buckets (`research-pdfs`, `research-assets`, `profile-avatars`) |
| **Ingestion Worker** | **Azure Ubuntu VM (Docker)** | `Dockerfile` (`--target worker`), `python -m src.cloud.worker` | Durable PostgreSQL job claiming, isolated Docling parsing, asset extraction/upload, Jina passage embeddings, tombstone cleanup |

### Operational Responsibilities
- **Vercel (Frontend)**: Serves static assets only. Holds only public `VITE_*` variables (`frontend/vercel.json` configures SPA rewrites and security headers). Never holds database URLs, provider keys, or Supabase secret keys.
- **Render (Backend API)**: Runs **one Uvicorn worker** (`--workers 1 --no-access-log --timeout-graceful-shutdown 130`), listening on `$PORT`, with `/api/ready` as the health check path. Retains its own bounded `512` MB PyPDFium2 admission child for upload preflight.
- **Azure Ubuntu VM (Ingestion Worker)**: Runs one Dockerized worker container (`python -m src.cloud.worker`) with preloaded offline Docling models in `/models/huggingface`. The VM is **started and stopped manually** by the operator to control hosting costs; the worker container is configured by the operator to **start automatically when the VM boots**.

---

## 2. Environment Variable Responsibilities

Use [deployment/api.env.example](../../deployment/api.env.example) (Render API) and [deployment/worker.env.example](../../deployment/worker.env.example) (Azure VM worker) as variable-name templates, and enter real values privately in the host environment.

When `APP_ENV=production`:
- `.env` file loading is disabled across settings, Jina, Groq, and API state.
- `/docs`, `/redoc`, and `/openapi.json` are disabled.
- Missing keys, non-HTTPS/wildcard `FRONTEND_ORIGINS`, or missing `sslmode=verify-full` fail startup immediately.

| Variable | API (Render) | Worker (Azure VM) | Frontend (Vercel) |
|---|---|---|---|
| `APP_ENV` | `production` | `production` | `production` (build env) |
| `SUPABASE_URL` | HTTPS project URL | Same project URL | `VITE_SUPABASE_URL` |
| `SUPABASE_PUBLISHABLE_KEY` | Public key | Not needed | `VITE_SUPABASE_PUBLISHABLE_KEY` |
| `SUPABASE_SECRET_KEY` | Server-only Auth/Storage operations | Server-only Storage/cleanup operations | Never |
| `DATABASE_URL` | Restricted `researchlens_api` login | Never | Never |
| `WORKER_DATABASE_URL` | Never | Restricted `researchlens_worker` login | Never |
| `JINA_API_KEY` | Query embeddings (`25` RPM / `25K` TPM share) | Passage embeddings (`75` RPM / `75K` TPM share) | Never |
| `GROQ_API_KEY` | Grounded RAG generation | Not needed | Never |
| `FRONTEND_ORIGINS` | Exact HTTPS frontend origin(s), comma-separated | Not needed | Not needed |
| `VITE_API_BASE_URL` | Not needed | Not needed | Exact HTTPS Render origin (no `/api` suffix) |
| `VITE_AUTH_PERSIST_SESSION` | Not needed | Not needed | `true` by default; see [SESSION_CONFIGURATION.md](SESSION_CONFIGURATION.md) |
| `PARSER_STAGING_ROOT` | `/tmp/researchlens-parser` | `/tmp/researchlens-parser` | Never |
| `PARSER_MODEL_CACHE` | Not needed (PDFium preflight only) | `/models/huggingface` (bundled in worker image) | Never |
| `PARSER_MAX_PAGES` | `100` | `100` (`1–100`) | Never |
| `PARSER_TIMEOUT_SECONDS` | Not needed | `300` (`10–300`) | Never |
| `PARSER_CPU_SECONDS` | Not needed | `300` (`10–300`) | Never |
| `PARSER_MEMORY_MB` | Not needed | `4096` (`512–4096`) | Never |
| `INGESTION_TIMEOUT_SECONDS` | Not needed | `1200` (`60–1800`) | Never |
| `RECORD_SEARCH_EVALUATIONS` | `false` | Not needed | Never |
| `PORT` | Supplied by Render (`Dockerfile` honors `$PORT`) | Not needed | Not needed |

---

## 3. TLS & Database Connection Requirements

- Both `DATABASE_URL` (`researchlens_api.<PROJECT_REF>`) and `WORKER_DATABASE_URL` (`researchlens_worker.<PROJECT_REF>`) must use **`sslmode=verify-full`** in production (`APP_ENV=production`).
- Use Supabase session-pooler port `5432` (or a validated direct connection) with URL-encoded passwords. Prepared statements are disabled; API pool max is `4` and worker pool max is `2`. Statement (`15`s), lock (`5`s), and idle-in-transaction (`60`s) timeouts apply.
- `src/cloud/database.py` supplies the bundled public [src/cloud/certs/supabase-prod-ca-2021.crt](../../src/cloud/certs/supabase-prod-ca-2021.crt) automatically for hosted Supabase verified connections when no `sslrootcert` URL parameter or `PGSSLROOTCERT` env var is set. See [src/cloud/certs/README.md](../../src/cloud/certs/README.md) for rotation instructions.
- Never use `postgres`, schema/table owners, superusers, `BYPASSRLS`, or service-role connections for `DATABASE_URL` or `WORKER_DATABASE_URL`.

---

## 4. Azure Ubuntu VM Worker Operations

Because the worker VM is started and stopped manually to control compute costs, uploaded papers remain in a queued/processing PostgreSQL state until the worker VM is running.

### Starting the Azure VM
1. Start the Azure Ubuntu VM through the operator's Azure Portal or Azure CLI session (*operator-verified VM name, resource group, and network rules*).
2. Wait for the VM to boot. By operator configuration, Docker starts the worker container automatically on boot (via container restart policy such as `unless-stopped` or host systemd unit).

### Checking Docker & Worker Container Status
SSH into the Azure Ubuntu VM and inspect the running container and safe operational logs:

```bash
docker ps
docker logs --tail 50 <worker-container-name>
```

Confirm:
- The container is running the `worker` target (`python -m src.cloud.worker`).
- Startup environment validation passed (`Settings.from_env()` / `require_worker()`).
- No `ConfigurationError` or `database_*` connection failures appear in logs.
- You can also verify active leases and database connectivity in the Admin Dashboard (`/admin`). Note that an idle worker with no queued jobs displays **Unknown** liveness on `/admin` because there is no separate heartbeat table outside active job leases.

### Starting or Rebuilding the Worker When Needed
When worker code, Docling models, or dependencies change, build the `worker` target on the Linux host without passing secrets as build args:

```bash
docker build --target worker -t researchlens-worker:prod .
```

The `worker` target pre-provisions public Docling Hugging Face weights into `/models/huggingface` during build (`python -m src.cloud.provision_models`). **Do not mount an empty volume over `/models` or `/models/huggingface`**, as that masks the bundled offline weights.

Ensure the container runs with hard host controls matching [compose.yaml](../../compose.yaml) (read-only root, bounded `/tmp` tmpfs e.g. `256m`, `cap-drop ALL`, `no-new-privileges:true`, bounded memory/CPU/PIDs, `init: true`, and at least a `60`-second stop grace period so `SIGTERM` can cancel active operation budgets and reap child parser processes).

### Stopping the VM Safely
1. Check via `/admin` or worker logs that no critical paper ingestion is mid-flight, or allow the worker to handle graceful shutdown:
   - Sending `SIGTERM` (`docker stop <worker-container-name>`) triggers `worker.stop`, sets cancellation on active parser children, and closes DB/HTTP pools cleanly.
   - If the VM is stopped abruptly, existing two-minute PostgreSQL lease fencing and checkpoints (`Stage 3`/`Stage 4`) allow the next worker startup to recover or retry safely (up to `3` attempts).
2. Stop/deallocate the Azure VM from the Azure Portal or CLI (*operator-verified*).

---

## 5. Render (API) & Vercel (Frontend) Configuration

### Vercel (Frontend)
- **Root Directory**: `frontend`
- **Framework**: Vite (Node 22.x)
- **Install / Build / Output**: `npm ci` / `npm run build` / `dist`
- **Environment Variables**: `APP_ENV=production`, `VITE_API_BASE_URL`, `VITE_SUPABASE_URL`, `VITE_SUPABASE_PUBLISHABLE_KEY`, `VITE_AUTH_PERSIST_SESSION=true`.
- Use fixed production origins; wildcard preview origins are not allowed by backend CORS (`FRONTEND_ORIGINS`). Ensure exact `/auth/callback` and `/reset-password` URLs are allowlisted in Supabase Auth.

### Render (Backend API)
- **Build**: Docker service using root `Dockerfile` (`api` target). Do not use a native Python build that skips container isolation.
- **Health Check Path**: `/api/ready` (verifies restricted `researchlens_api` PostgreSQL connectivity; `/api/health` is lightweight liveness).
- **Concurrency**: Keep **one instance** and **one Uvicorn worker** (`--workers 1`). Scaling to multiple API instances requires distributed gateway rate/SSE/admission limits first.
- **Memory Headroom**: The API spawns a bounded `512` MB PDFium child for upload preflight; ensure the Render instance tier has sufficient RAM for Python/FastAPI + preflight child + figure cache (`32` MiB).

---

## 6. Docker & Verification Commands

### Build & Confined Linux Isolation Verification
Run on a Linux/Docker host from the repository root (without secrets as build arguments). `Dockerfile` defines the `api`, `worker`, and `isolation-tests` targets (image tags such as `:prod` and `:test` below are operator-chosen; `isolation-tests` is for verification only and must never be deployed):

```bash
docker build --target api -t researchlens-api:prod .
docker build --target worker -t researchlens-worker:prod .
docker build --target isolation-tests -t researchlens-isolation:test .
docker run --rm --init --network none --read-only --memory 5g --cpus 2 --pids-limit 256 --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:size=256m,mode=1777 researchlens-isolation:test
```

To run the full offline backend suite inside the confined test image:

```bash
docker run --rm --init --network none --read-only --memory 5g --cpus 2 --pids-limit 256 --cap-drop ALL --security-opt no-new-privileges:true --tmpfs /tmp:size=256m,mode=1777 --mount type=bind,src="$(pwd)/supabase",dst=/app/supabase,readonly researchlens-isolation:test python -B -m unittest discover tests
```

### Live Configuration & Post-Deployment Smoke Checks
Run secret-safe live connectivity checks from an environment with real credentials provisioned (never logged or committed):

```powershell
.venv/Scripts/python.exe -B -m src.cloud.check --live
```

Post-deployment endpoint smoke checks (with tokens held only in private shell env vars):

```powershell
$api = 'https://YOUR_BACKEND.onrender.com'
(Invoke-WebRequest "$api/api/health").StatusCode
(Invoke-WebRequest "$api/api/ready").StatusCode

$userHeaders = @{ Authorization = "Bearer $env:USER_A_TOKEN" }
$otherHeaders = @{ Authorization = "Bearer $env:USER_B_TOKEN" }
$adminHeaders = @{ Authorization = "Bearer $env:ADMIN_TOKEN" }

(Invoke-WebRequest "$api/api/me" -Headers $userHeaders).StatusCode
# Cross-user document/PDF/figure access must return 403/404, never 200.
# Non-admin calls to /api/admin/* and /api/system/status must return 403.
(Invoke-WebRequest "$api/api/admin/operations" -Headers $adminHeaders).StatusCode
```

---

## 7. Troubleshooting Common Failures

| Symptom | Likely Cause | Resolution |
|---|---|---|
| Uploaded document stays queued (`queued`) | Azure Ubuntu VM worker is stopped or container exited | Start the Azure VM; verify `docker ps` and `docker logs` on the VM. |
| Startup fails with `ConfigurationError` | Missing/placeholder env var, non-HTTPS `FRONTEND_ORIGINS`, or missing `sslmode=verify-full` | Check host env vars against `deployment/api.env.example` or `deployment/worker.env.example`. |
| `missing_ca` / `invalid_certificate` on DB connect | Missing or overridden `sslrootcert` / `PGSSLROOTCERT` | Omit custom `sslrootcert` to use bundled `supabase-prod-ca-2021.crt`, or supply the project CA. |
| `parser_isolation_unavailable` on Linux worker | Host kernel lacks Landlock ABI ≥1 or required seccomp support | Run worker on a supported Ubuntu/Linux kernel with Landlock and seccomp enabled; never disable isolation. |
| Worker fails loading offline models | Empty volume mounted over `/models` or non-worker Docker target deployed | Ensure the `worker` Dockerfile target is used and `/models/huggingface` is not masked by a bind/volume mount. |
| Admin Dashboard shows Queue as `Unknown` | `supabase/migrations/20261117090000_researchlens_admin_operations.sql` not yet applied in hosted Supabase | Review and apply that migration in Supabase if global queue counts are desired; see [ADMIN_ACCESS.md](ADMIN_ACCESS.md). |
| CORS error from Vercel frontend | `FRONTEND_ORIGINS` missing exact `https://...` Vercel domain or contains trailing slash/path | Set exact comma-separated HTTPS origin(s) on Render and restart the API. |
