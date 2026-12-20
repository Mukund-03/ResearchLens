# ResearchLens Supabase Setup & Configuration Guide

Project reference: `odhvvdqecmqyapmlfqmk`.

This document covers the Supabase PostgreSQL, Auth, RLS, Storage, and restricted-role configuration required by ResearchLens.

> [!NOTE]
> Hosted Supabase dashboard settings (exact JWT/session lifetimes, email template saves, and which post-foundation migrations are currently applied remotely) are **operator-managed** and cannot be verified solely from repository files. Never replay historical migrations blindly against an initialized database.

---

## 1. Restricted Database Roles & Credentials

ResearchLens separates application database access from database ownership:

| Role | Used By | Connection Variable | Pool Size | Privileges |
|---|---|---|---|---|
| `researchlens_api` | Render FastAPI backend | `DATABASE_URL` | Max `4` | Non-owner, non-`BYPASSRLS`; transaction-local verified identity via scoped RPCs & RLS |
| `researchlens_worker` | Azure VM Docker worker | `WORKER_DATABASE_URL` | Max `2` | Non-owner; durable job claim, checkpoints, cleanup sweeps |

### Provisioning or Rotating Role Passwords
In Supabase SQL Editor (never in application code or `VITE_*`):

```sql
alter role researchlens_api password '<unique API password>';
alter role researchlens_worker password '<unique worker password>';
```

- Use Supabase Connect's **session pooler** (port `5432`, or a validated direct IPv6 endpoint) with pooler usernames `researchlens_api.<PROJECT_REF>` and `researchlens_worker.<PROJECT_REF>`.
- URL-encode only the password portion of PostgreSQL URLs, once.
- Neither runtime role receives `postgres` membership.
- Keep `researchlens` and `researchlens_private` **excluded** from Supabase Data API **Exposed schemas**. Neither `anon` nor `authenticated` has direct table write grants.

### TLS & Certificate Requirements
- In production (`APP_ENV=production`), **both** `DATABASE_URL` and `WORKER_DATABASE_URL` must specify **`sslmode=verify-full`**. `Settings._require` fails startup otherwise.
- `src/cloud/database.py` supplies the bundled public CA certificate [src/cloud/certs/supabase-prod-ca-2021.crt](../../src/cloud/certs/supabase-prod-ca-2021.crt) automatically for hosted Supabase connections when neither `sslrootcert` nor `PGSSLROOTCERT` is set.
- Explicit operator CA configuration (`sslrootcert` / `PGSSLROOTCERT`) always takes precedence. See [src/cloud/certs/README.md](../../src/cloud/certs/README.md) for certificate provenance and rotation.
- Prepared statements are disabled for pooler compatibility; statement (`15`s), lock (`5`s), and idle-in-transaction (`60`s) timeouts remain active.

---

## 2. API Keys & Environment Separation

From Supabase Dashboard → **Settings → API Keys**:
- **Publishable Key** (or legacy `anon` key): Safe for frontend (`VITE_SUPABASE_PUBLISHABLE_KEY`) and backend (`SUPABASE_PUBLISHABLE_KEY`).
- **Secret Key** (or legacy `service_role` key): Strictly server-only (`SUPABASE_SECRET_KEY`) on Render API and Azure VM worker. Never place it in `VITE_*` variables or frontend code.

Frontend build validation (`frontend/config/environment.ts`) rejects missing public Auth settings, credential-bearing URLs, and server secret variable names.

---

## 3. Authentication & Token Validation

The backend validates every protected request's Bearer token against Supabase Auth (`GET /auth/v1/user`), verifying project issuer, authenticated audience/role, expiration, subject, and verified email. Unsigned decoded JWTs are never trusted. After token verification, FastAPI loads the user's active profile from `researchlens.profiles` via `researchlens_api`.

### Email & SMTP Configuration
- **Operator-configured SMTP**: Resend sending domain (`auth.researchlens.mukundstack.me`) with sender `ResearchLens <no-reply@auth.researchlens.mukundstack.me>` via native Supabase SMTP (no separate Resend API integration in app code).
- **Auth Settings**:
  1. Enable Email/Password sign-up with **Confirm email** enabled.
  2. Keep **Secure email change** enabled (double confirmation).
  3. Set **Site URL** to the production frontend origin (e.g., `https://<frontend-host>`).
  4. Allow exact redirect URLs under **Authentication → URL Configuration**:
     - `https://<frontend-host>/auth/callback`
     - `https://<frontend-host>/reset-password`
     - Local development equivalents (`http://localhost:5173/auth/callback`, `http://localhost:5173/reset-password`) if developing locally.
  5. Branded HTML email templates reside in [supabase/email-templates/](../../supabase/email-templates/README.md). Verify in the hosted Supabase dashboard that the desired slots are saved and active.

---

## 4. Google OAuth / OpenID Connect

1. In Google Cloud Console, configure a **Web application** OAuth client with scopes `openid`, `email`, and `profile`.
2. Authorized redirect URI: `https://odhvvdqecmqyapmlfqmk.supabase.co/auth/v1/callback` (confirm in Supabase's Google provider panel).
3. Authorized JavaScript origins: production frontend origin (plus local origin if developing locally).
4. Store the Google Client ID and Client Secret inside **Supabase → Authentication → Providers → Google** only (not in backend/frontend `.env` files).
5. On sign-in, `frontend` calls `supabase.auth.signInWithOAuth({ provider: 'google' })` using PKCE; new users receive role `USER` via the PostgreSQL insert trigger.

---

## 5. Private Storage Buckets, Ownership & RLS

| Bucket | Contents | Max Object Size | Access Policy |
|---|---|---|---|
| `research-pdfs` | Original uploaded PDFs (`<owner>/<document>/source.pdf`) | `50,000,000` bytes | Private; backend/worker access via scoped locks & SHA-256 verification |
| `research-assets` | Extracted PNG figures (`<owner>/<document>/<revision>/<element>.png`) | `10,000,000` bytes | Private; owner-scoped download via backend figure stream & SHA-256 check |
| `profile-avatars` | Normalized RGB PNG avatars (`<owner>/<uuid>.png`, `512`px) | `2,000,000` bytes | Private; owner-scoped |

- **Row-Level Security (RLS)**: Enabled on all seven tables (`profiles`, `documents`, `document_revisions`, `document_elements`, `document_chunks`, `evaluation_runs`, `llm_usage_records`).
- **Owner Isolation**: Users can access only their own documents, chunks, figures, and evaluations. `ADMIN` role does **not** grant access to other users' private papers or Storage objects.
- **Deduplication**: Uploads deduplicate by owner + complete-byte SHA-256 within one owner's library only.

---

## 6. Worker Database Access, Deletion & Recovery

### Secret-Safe Diagnostics
Run read-only connectivity and schema checks from an operator shell with credentials configured:

```powershell
.venv/Scripts/python.exe -B -m src.cloud.check
.venv/Scripts/python.exe -B -m src.cloud.check --live
```

`--live` performs read-only checks on restricted connections, schema/RLS/bucket settings, and Auth metadata without claiming jobs or modifying data.

### Durable Job Lifecycle & Recovery
- Jobs claim with a fenced two-minute lease and `25`-second heartbeats (`INGESTION_TIMEOUT_SECONDS=1200`), up to `3` attempts.
- **Checkpointing**: `job_parse` atomically stores the revision, elements, and ordered chunks (`position` `0..N-1`, `ordered-tables-v2` hash policy for new parses). Intact checkpoints resume at Stage 3 without re-downloading or re-parsing; `ensure_assets` verifies stored PNGs and only re-parses if assets are missing or corrupted.
- **Vector Retries**: `Worker.persist_vectors` embeds missing chunks in batches of `50` (`75` RPM / `75,000` TPM worker share) and retries transient DB errors up to `3` times with checkpoint reconciliation.
- **Failed Document Retry**: Owners retry failed uploads via **Retry** in the Library (`POST /api/documents/{id}/retry`), invoking owner-scoped `retry_document` without re-uploading.

### Deletion & Retention
- **Document Deletion**: Tombstones the document and revokes active leases; the worker deletes Storage prefixes (`research-assets`, `research-pdfs`) before removing relational rows.
- **Account Deletion**: Deactivates the profile and tombstones all owned documents atomically. The worker removes Storage prefixes, relational records, avatars, and finally deletes the Supabase Auth user via `/auth/v1/admin/users/{id}`. Never delete Auth users directly in the dashboard while owned objects remain.
- **Usage Retention**: `retention_cleanup` removes metadata-only `llm_usage_records` older than `90` days.

---

## 7. Migrations Inventory

Migrations are forward-only under `supabase/migrations/`. Reconcile applied migration history in the Supabase dashboard before running any new SQL—**never replay already-applied migrations**:
- `20261109123309_researchlens_foundation.sql`
- `20261109124438_researchlens_lifecycle_fencing.sql`
- `20261109125223_researchlens_private_storage.sql`
- `20261109125513_researchlens_cleanup_locks.sql`
- `20261109130636_researchlens_operator_policy_audit.sql`
- `20261109130905_researchlens_bounded_admission.sql`
- `20261112150000_researchlens_phase2_boundaries.sql` *(Phase 2 guardrails)*
- `20261112180000_researchlens_phase3_evaluation_integrity.sql` *(Phase 3 evaluation integrity)*
- `20261117090000_researchlens_admin_operations.sql` *(Admin global queue observations)*
