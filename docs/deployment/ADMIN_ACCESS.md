# ResearchLens Administrator Access & Authorization

This guide documents administrator provisioning, runtime role authorization, permission boundaries, and protected operational endpoints.

> [!NOTE]
> Hosted Supabase profile records and whether [supabase/migrations/20261117090000_researchlens_admin_operations.sql](../../supabase/migrations/20261117090000_researchlens_admin_operations.sql) is applied remotely are **operator-verified** and cannot be established from repository files alone.

## Open the dashboard

Use `https://YOUR_FRONTEND_DOMAIN/admin`. The existing `/admin/usage` address remains an alias. Sign in through the ordinary Supabase login flow. Authorized administrators also see **Admin Dashboard** in the account menu in the library, profile, homepage, and document sidebar.

The backend requires a verified Supabase user with an active ResearchLens profile whose database role is exactly `ADMIN`. `require_user` validates the project/token and loads the current profile; `verify_admin_access` rejects every other role. Cryptographic token caching does not cache administrative authority. Demotion takes effect on the next protected request. Hiding the frontend link is only a navigation convenience.

## Create or promote your own administrator

1. Register normally and verify your email, or sign in with the existing Google integration. New accounts receive `USER` through the existing Auth trigger.
2. In your trusted Supabase operator dashboard, identify your exact Auth user UUID. Verify that it belongs to you. Email addresses, registration metadata, and frontend environment variables cannot grant an administrator role.
3. Review the existing profile and then run the following through the operator SQL editor **only when you intentionally approve this promotion**:

```sql
select user_id, role, is_active
from researchlens.profiles
where user_id = '<YOUR_VERIFIED_AUTH_UUID>'::uuid;

begin;
update researchlens.profiles
set role = 'ADMIN'
where user_id = '<YOUR_VERIFIED_AUTH_UUID>'::uuid
  and is_active and deletion_requested_at is null
returning user_id, role, is_active;
-- Confirm exactly your intended row before COMMIT; otherwise ROLLBACK.
commit;
```

4. Refresh your profile or sign out and back in, then open `/admin`.
5. To revoke access, use the same operator procedure with `role = 'USER'`. Verify that a fresh direct admin API call returns 403.

No default administrator password, email, shared key, or public promotion endpoint exists. Do not place a service-role/secret key in `VITE_*` or give the browser a privileged database connection.

**Existing admin account: unverified.** This session did not inspect hosted profiles. An operator can check privately with:

```sql
select user_id, role, is_active
from researchlens.profiles
where role = 'ADMIN' and deletion_requested_at is null;
```

Do not include account identifiers or credentials in public reports.

## What the role permits

An administrator can inspect existing global Groq usage aggregates/history, observed dependency health, bounded safe API events, and read-only global ingestion counts/retries after the aggregate function is installed. They can explicitly request external connectivity checks, which may consume Jina quota.

The role does **not** bypass document ownership or private Storage policies. It does not confer other users' paper content, questions, images, exports, evaluation content, or a queue-modification/role-management API. Existing profile actions remain limited to the signed-in account. RLS policies were not widened.

## Protected APIs

| Endpoint | Behavior | Authorization |
|---|---|---|
| `GET /api/admin/operations` | Restricted database probe, queue observations, safe events, configured model names | Fresh active `ADMIN` profile |
| `POST /api/admin/operations/check` | External checks followed by the snapshot; existing admission limits and deadlines | Fresh active `ADMIN` profile; 60-second per-process probe throttle |
| `GET /api/admin/usage/overview` | Existing token/request/cost estimates | Fresh active `ADMIN` profile |
| `GET /api/admin/usage/cache` | Existing prompt-cache metrics/timeline | Fresh active `ADMIN` profile |
| `GET /api/admin/usage/models` | Existing per-model usage | Fresh active `ADMIN` profile |
| `GET /api/admin/usage/history` | Existing bounded, filtered, paginated usage records | Fresh active `ADMIN` profile |
| `GET /api/system/status` | Legacy configuration diagnostics; configuration is not health | Fresh active `ADMIN` profile |
| `GET /api/health`, `GET /api/ready` | Public liveness/restricted-database readiness | Public, safe responses |

Local tests verified 401 for guests and 403 for regular users on the new operational APIs and legacy configuration endpoint, plus direct USER denial on all four usage endpoints. These tests use the actual FastAPI dependency chain with synthetic principals; hosted Supabase/RLS acceptance remains separate.

## Aggregate function required for global queue visibility

The existing RLS intentionally gives administrators only their own papers. Accurate global queue counts therefore require the narrowly scoped read-only function defined in [supabase/migrations/20261117090000_researchlens_admin_operations.sql](../../supabase/migrations/20261117090000_researchlens_admin_operations.sql).

It adds no tables/columns and changes no RLS policies. It uses an empty search path, checks `researchlens_private.is_admin()` internally, and grants execution only to `researchlens_api`. Execution is revoked from public, anon, authenticated and worker roles. It returns counts, lease observations, timestamps, document IDs, stages, attempts and a controlled generic failure category, never filenames, owners, content, vectors, tokens or raw error messages.

**Hosted migration status:** Unverified from repository files alone. Confirm in the Supabase operator dashboard whether this migration has already been applied; never replay already-applied migrations. Without this function installed, the dashboard shows queue/worker observations as **Unknown** while the other checks remain usable. It is required for full operations-dashboard queue visibility, not for granting the existing `ADMIN` role.

## Health and retention limits

- Database health uses an actual restricted `select 1` transaction. API health reflects the completed authenticated request; browser round-trip latency is shown.
- Storage checks authenticated private metadata for the three existing buckets. They do not establish object read/write acceptance.
- Jina checks one short query embedding and vector validation through the existing integration/limits.
- Groq checks authenticated model listing and configured model availability. It does not claim answer generation or grounding was tested.
- External services begin Unknown, and observations older than five minutes become Unknown again. Last success/failure timestamps remain available. Unexecuted checks after an exhausted/cancelled operation remain Unknown.
- Worker health is inferred from active/expired database leases. An idle worker has Unknown liveness. No heartbeat service or fake uptime was added.
- Recent diagnostic events are the last 100 safe warning/failure events in the current API process. They reset at restart. Worker SQLSTATE/class/phase details remain in the worker host's existing safe logs; the API cannot read another process's memory.
- Existing Groq usage retention remains 90 days under the worker cleanup function. Documents/evaluations retain the existing deletion policy. Host log retention must be configured by the operator. Optional event collection cannot interrupt normal processing.

## Post-deployment smoke checks

With existing tokens stored privately in process environment variables, never printed:

```powershell
$productApi = 'https://YOUR_BACKEND.onrender.com'
$userHeaders = @{ Authorization = "Bearer $env:BETA_USER_A_TOKEN" }
$adminHeaders = @{ Authorization = "Bearer $env:BETA_ADMIN_TOKEN" }
# Expected 403 for USER, 401 with no token. Inspect status only; do not dump bodies.
foreach ($path in @('admin/operations','system/status','admin/usage/overview','admin/usage/cache','admin/usage/models','admin/usage/history')) {
    try { (Invoke-WebRequest "$productApi/api/$path" -Headers $userHeaders).StatusCode }
    catch { [int]$_.Exception.Response.StatusCode }
}
(Invoke-WebRequest "$productApi/api/admin/operations" -Headers $adminHeaders).StatusCode
# Optional explicit connectivity check; consumes a small amount of Jina quota.
(Invoke-WebRequest "$productApi/api/admin/operations/check" -Method Post -Headers $adminHeaders).StatusCode
```

Then verify the dashboard in the browser, USER direct denials, demotion, and A/B/admin document isolation.
