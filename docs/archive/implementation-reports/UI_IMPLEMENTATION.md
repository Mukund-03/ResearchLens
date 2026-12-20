# ResearchLens product implementation report

> Historical document — preserved as a development record. Its implementation and deployment status reflect the date it was written and must not be treated as the current system specification.

Prepared 17 November 2026. Product UI, navigation, authentication stability and protected operational visibility are implemented and locally validated. Hosted acceptance remains pending. Nothing was committed, pushed, deployed or applied to a hosted database; existing deployment and ingestion-reliability edits were preserved. The historical vector-persistence failure remains unidentified.

## A. UI changes

The existing olive/cream academic identity is retained. Shared cards, buttons, focus states and spacing support a research-focused homepage and workspace. The homepage describes the actual workflow: upload a paper, explore structured content/tables/figures, then ask questions and follow citations back to passages. Provider names, embedding dimensions, ranking algorithms and worker architecture are absent from ordinary product copy.

Ask & Answer now presents **Answer**, **Sources & Passages** and **Sources cited**. Retrieval scores/ranks and generation model names are hidden in the product view; backend calculations, response metadata and evaluation remain intact. Top-K keeps its existing default and API behavior behind **Advanced settings**. Mobile offers Answer/Sources tabs; desktop retains the split layout. Suggested questions collapse on small screens. Citation buttons open and highlight the corresponding passage, including citations inside answer text.

Requests retain the existing answer/evidence acceptance contract and stale-response fencing. Failed synthesis can show newly retrieved sources without retaining an old answer. Partial, insufficient and failed/evidence-only states remain explicit. Friendly controlled errors distinguish expiry, forbidden access, missing resources, revision conflicts, invalid input, upload limits, throttling and temporary service failure without echoing server exception bodies.

## B. Pages and components

Updated homepage/features/footer/navigation, login and registration forms, library, workspace shell/sidebar, Ask & Answer, structured reader, outline, tables, figures, export, profile and admin usage. Recovery/callback routes remain supported. Profile cards now form a centered vertical column with avatar, personal information, account/email information, authentication/security and a distinct danger zone. Avatar upload/removal, name update, email confirmation and deletion flows are preserved. Custom avatars render even when there is no OAuth avatar URL.

Long filenames wrap or truncate with contextual titles. Export actions wrap. Reader metadata wraps. Wide tables have a focusable scrolling region. Figure dialogs fit small screens, trap focus, close on Escape and restore focus. Page failures use a controlled ErrorBoundary rather than exposing a rendering exception. Form labels are associated with their inputs.

## C. Navigation and account menu

The workspace sidebar retains research views and gains an account area at its bottom. A shared account menu is also used in the normal navbar. It offers Profile, Account Settings, Sign Out and, for a verified ADMIN, Admin Dashboard. Profile opens `/profile`; Account Settings opens `/profile#security` and scrolls to the security card, avoiding duplicate pages. Sign Out uses the existing Supabase logout flow.

The menu closes on outside interaction, navigation and Escape, supports arrow-key navigation and focus restoration, and remains accessible inside the mobile navigation drawer. Closing the account menu does not unexpectedly close the drawer. Ordinary navigation no longer exposes Diagnostics or provider-readiness indicators.

## D. Evaluation

The Evaluation tab, workspace component and normal frontend links are removed. `/evaluation` redirects to `/library`; `/workspace/:documentId/evaluation` redirects to that document's workspace. The backend evaluation router, services, datasets, tests and offline tooling remain. No hybrid benchmark questions, labels, vectors or original dense baseline were changed by this UI phase.

## E. Admin Dashboard

Access: **`https://YOUR_FRONTEND_DOMAIN/admin`**, with `/admin/usage` retained as an alias. The active database profile must have role `ADMIN`; backend token validation and fresh profile authorization protect all operations/usage endpoints and the legacy `/api/system/status` endpoint. USER direct API calls are rejected before operational probes. Administrative authority is not granted by frontend navigation, email, registration metadata or a shared key.

The dashboard integrates the existing Groq Overview, Prompt Caching, Usage History and Model Breakdown with Health & diagnostics. Existing request/token/cache/latency/cost-estimate telemetry remains intact; absent metrics are not invented. Usage requests serialize and ignore obsolete completions. External checks disable switching to usage while running, preserving existing admission limits.

Health explicitly separates healthy, degraded, unavailable and unknown observations:

- API: completion of the authenticated request; browser round-trip latency.
- Database: actual restricted PostgreSQL transaction, not just configured credentials.
- Storage: explicitly initiated authenticated private bucket metadata checks, not object read/write acceptance.
- Jina: explicitly initiated short embedding request and existing vector validation.
- Groq: authenticated configured-model listing; this does not establish generation/grounding quality.
- Worker: active/expired persisted lease observations; idle worker liveness remains Unknown.
- Queue: read-only global counts and recent jobs when the prepared aggregate function is installed.

External observations become Unknown after five minutes. Last observed success/failure/category is retained. Provider checks are explicit, bounded and throttled; no additional provider or global concurrency increase was introduced. Configured models are displayed separately from health. Recent diagnostics contain at most 100 safe events from the API process and reset on restart. Worker-process details remain in worker-host logs; this dashboard does not pretend to aggregate independent process memory.

**Account provisioning, existing administrator presence, permissions and endpoint table:** see [ADMIN_ACCESS.md](../../deployment/ADMIN_ACCESS.md). Existing admin presence is unverified. Provision your own verified account through the existing trusted operator profile-role update; no default credentials or public role-promotion API were created.

**Database requirement:** `supabase/migrations/20261117090000_researchlens_admin_operations.sql` is prepared, not applied. Accurate global queue visibility needs this narrowly scoped read-only, ADMIN-gated function because ordinary ADMIN profiles retain owner-only paper RLS. It adds no tables/columns and widens no RLS/private Storage policies. Review/stage it, then obtain separate production approval. Without it, queue/idle-worker observations remain Unknown; other dashboard functionality remains usable. Admin access itself uses the existing role mechanism.

## F. Authentication and session configuration

Initial unresolved identity uses a loading state. Routine refresh/account verification retains already verified UI. Session reads/forced refreshes share one flight; SDK auth callbacks do not await SDK calls. A late 401 reuses a newer token where possible and gets at most one replay, fenced to the same user. Logout, account switching, terminal rejection and late account results cannot replay another user's request or restore stale verified state. Temporary verification failures preserve verified UI with a reconnect notice; the backend continues authenticating each request.

The only new public session setting is **`VITE_AUTH_PERSIST_SESSION`**, default `true`. `false` uses SDK memory storage and loses login on reload/close. `autoRefreshToken`, PKCE and provider-owned rotation remain. JWT expiration, rotation/reuse policy, inactivity and maximum lifetime are **hosted settings, unverified here**. A one-hour JWT is not a one-hour total session. No misleading frontend timeout variables were added.

See [SESSION_CONFIGURATION.md](../../deployment/SESSION_CONFIGURATION.md) for the full setting/current/recommended/location/environment table, close/reopen/inactivity/logout/security-change behavior and provider limitations. Recommendations are a 3600-second JWT, enabled rotation, provider-supported reuse interval, and conditional 24-hour inactivity/7-day maximum lifetime if supported by the existing plan. No plan upgrade was introduced. Real simultaneous-tab/revocation behavior must be checked against the hosted provider; installed SDK coordination must not be mistaken for acceptance of hosted settings.

## G. Document processing experience

Filename and durable document state are shown. Existing stages map to Opening your paper; Extracting document content; Organizing sections, tables, and figures; Preparing the paper for questions; Running final checks. Ready is shown only when the backend reports ready. Uploading is shown during the actual upload request. Figures/tables are grouped with the existing organization stage rather than presented as fictional independent completed steps. No percentage estimate is fabricated.

SSE retains existing authenticated concurrency/cleanup behavior. Durable status is recovered on mount/revisit/reload; stream failure falls back to visibility-aware bounded polling with backoff. Terminal updates close streams/timers, and duplicate/regressive events cannot cancel ready completion. Library cards retain queued/processing/failed/ready state. Retry calls the existing document retry endpoint, rather than re-uploading or replacing it. Failure messages show a next action without exposing job IDs, checkpoints, lease details or provider/database bodies. Ingestion/checkpoint/fencing semantics were not changed by this UI phase.

## H. Mobile responsiveness

Actual browser rendering used the real product components in a **test-only local fixture**, with synthetic session/API data. The fixture is not imported by the production entry and its sentinel values are absent from the production output. These checks establish component layout/interaction, not live provider or hosted Auth acceptance.

Measured **360, 390, 430, 768 and 1440 CSS-pixel widths** (800 CSS-pixel height) across home, login, registration, library, Ask & Answer/workspace, reader, outline, tables, figures, export, profile and admin: **60 combinations**, no measured page-level overflow or out-of-bounds elements. Internal scrolling remains for wide tables/admin tables/tabs. Browser zoom compensation was applied and `innerWidth` measured rather than assumed. See [viewport records](../../../benchmarks/product_validation/viewports.json) and saved screenshots in `benchmarks/product_validation/`.

Observed interactions additionally cover mobile citation-to-source highlighting; USER/ADMIN account entries; keyboard/Escape menu behavior; settings navigation; figure image decoding/dialog fit/focus restoration; partial/insufficient/failed outcomes; durable processing reload and failed-document retry; legacy Evaluation redirects; USER/guest admin redirects; all four usage panels; logout to login; forgotten-password form; expired reset submission disabled; callback without a session; and keyboard horizontal table scrolling. Final failed-answer submission selected Sources; the final answered preview measured 390px width with 390px document scroll width.

Visual inspection of saved mobile screenshots found no clipping/overlap in the sampled views. A physical phone/Safari session, real uploads/provider responses, larger real tables, avatar upload and true hosted multi-tab/refresh/password flows remain operator checks. Do not infer those from synthetic fixtures.

![Local mobile answer preview using synthetic fixture evidence](../../../benchmarks/product_validation/mobile-answer-final.jpg)

## I. Tests and production build

| Check | Exact outcome | Evidence/limits |
|---|---|---|
| Complete frontend suite, single process | **87 passed; 0 failed/cancelled/skipped** | `frontend-tests.log`; normal isolated runner encountered Windows `spawn EPERM`, so all test files ran with `--test-isolation=none` |
| Frontend lint | **Exit 0; 39 warnings; no errors** | `frontend-lint.log`; includes hook/compiler/unused-variable warnings, not a warning-free result |
| App TypeScript | **Passed, exit 0** | Separate `tsc --noEmit --incremental false` |
| Vite-config TypeScript | **Passed, exit 0** | Separate `tsc --noEmit --incremental false` |
| Production frontend build | **Passed** | `frontend-build.log`; native config loader; JS 730.16 kB / gzip 204.11 kB; >500 kB chunk warning remains |
| Focused backend: admin operations, cloud Auth, database reliability, deployment | **64 passed** | `focused-backend.log`; offline/mocked dependencies |
| Broader backend: preceding four plus usage and API | **122 run: 67 passed, 55 setup errors** | `backend-tests.log`; all errors are Windows `PermissionError` creating/accessing temporary test directories, no assertion failures. These 55 are not counted as passed |
| Diff whitespace | **Passed, exit 0** | `diff-check.log`; informational LF/CRLF notices |
| Production fixture exclusion | **Passed** | No fixture model/user/entry sentinels in `frontend/dist` |
| Viewport rendering | **60 recorded combinations; no page-level overflow** | Actual browser fixture rendering; widths above |
| Hosted Supabase/RLS/Storage, live Jina/Groq, production migration | **Unexecuted** | Requires authorized hosted operator acceptance |
| Docker/Linux runtime acceptance and full backend on unrestricted temp storage | **Pending** | Exact commands in deployment runbook; earlier sandbox/approval failures were not passed tests |

Commands executed from the repository root (frontend test command from `frontend/`):

```powershell
# From frontend/
node --test --test-isolation=none tests/*.test.mjs
# From repository root
npm --prefix frontend run lint
node frontend/node_modules/typescript/bin/tsc -p frontend/tsconfig.app.json --noEmit --incremental false
node frontend/node_modules/typescript/bin/tsc -p frontend/tsconfig.node.json --noEmit --incremental false
npm --prefix frontend run build -- --configLoader native
.\.venv-new\Scripts\python.exe -m unittest tests.test_admin_operations tests.test_cloud_auth tests.test_database_reliability tests.test_deployment
git diff --check
```

Operator rerun on an unrestricted development machine, without changing test assertions:

```powershell
.\.venv-new\Scripts\python.exe -m unittest tests.test_admin_operations tests.test_cloud_auth tests.test_database_reliability tests.test_usage tests.test_api tests.test_deployment
.\.venv-new\Scripts\python.exe -m unittest discover tests
npm --prefix frontend test
```

The temporary browser approval failure was a reviewer token-rate-limit failure, not an unsafe-action finding. Browser checks resumed through normal review. Earlier blocked native/live checks remain operator work; no approval workaround was used.

## J. Deployment requirements

1. Set Vercel's root to `frontend`, build `npm run build`, output `dist`, and production public variables from `frontend/.env.example`. The existing SPA rewrite handles workspace/profile/admin/recovery reloads. Use `APP_ENV=production` at build time and HTTPS deployed API/Auth URLs.
2. Configure Supabase's exact production site, `/auth/callback`, `/reset-password` and Google callback allowlists. Verify email confirmation/double-confirmation email changes. Privately record actual JWT/rotation/inactivity/max-lifetime settings from the provider.
3. Use exact frontend origins in backend `FRONTEND_ORIGINS`. Keep API/worker restricted DB roles, verified TLS and all provider/database/service secrets server-side. No secret belongs in `VITE_*`.
4. Provision your own verified ADMIN using [ADMIN_ACCESS.md](../../deployment/ADMIN_ACCESS.md), then test direct guest/USER denial, ADMIN success and demotion. Review/stage the prepared aggregate function and obtain separate production migration approval.
5. Complete hosted user A/B document/asset/evaluation isolation and actual provider/Storage acceptance; execute the privileged connectivity check intentionally, noting Jina quota use.
6. Complete parser Linux confinement and host resource/temp limits before allowing uploads. Worker host choice remains open. Use [DEPLOYMENT.md](../../deployment/DEPLOYMENT.md) for exact Docker builds, full test commands, API/worker startup/shutdown, environment configuration and hosted smoke checks. No hosting service was created.

## K. Important files changed by the product phase

| Files | Purpose |
|---|---|
| `frontend/src/App.tsx`, `Navbar.tsx`, `AccountMenu.tsx`, `WorkspaceSidebar.tsx`, `WorkspacePage.tsx` | Routes, shared account actions, mobile drawer, removal of normal diagnostics/evaluation |
| `LandingPage.tsx`, `FeatureSections.tsx`, `Footer.tsx`, `LibraryPage.tsx`, `index.css` | Product copy, library/status presentation and existing-palette primitives |
| `workspace/AskAnswerView.tsx`, `AnswerOutcomeNotice.tsx`, `api/responseValidation.ts` | Approachable answer/source display, citations, advanced controls, correct outcome acceptance |
| Reader/outline/tables/figures/export views, `useDialog.ts`, `ErrorBoundary.tsx` | Responsive content, table keyboard scroll, figure dialogs, safe page errors |
| `ProfilePage.tsx`, `AuthPage.tsx`, AuthProvider/session/requestSession/supabase/navigation/errors modules, `api/client.ts`, `api/errors.ts` | Single-column settings, accessible forms, refresh/replay fencing and safe product errors |
| `ProcessingModal.tsx`, `processingStatus.ts` | Durable, truthful stages and terminal/retry behavior |
| `AdminUsagePage.tsx`, `AdminOperations.tsx` | Existing usage dashboard integrated with observed operational visibility |
| `src/api/operations.py`, `routers/operations.py`, `routers/system.py`, `main.py`, `src/observability.py` | Minimal protected probes, routing and bounded safe API events; prior deployment changes retained |
| `supabase/migrations/20261117090000_researchlens_admin_operations.sql` | Prepared read-only ADMIN aggregate, no table/RLS changes; unapplied |
| `frontend/tests/product_auth.test.mjs`, `product_ui.test.mjs`, `hookHarness.mjs`, existing frontend assertions, `tests/test_admin_operations.py`, `tests/test_api.py` | Auth/session/UI regressions, direct authorization and truthful observations |
| `frontend/tests/fixtures/product-preview.*`, `product-figure.png`, `benchmarks/product_validation/` | Test-only rendered fixture, actual viewport records/screenshots and validation logs |
| `frontend/.env.example`, `ADMIN_ACCESS.md`, `SESSION_CONFIGURATION.md`, `UI_IMPLEMENTATION.md`, `DEPLOYMENT.md`, `PROGRESS.md`, `ARCHITECTURE.md` | Public session control, provisioning/session/deployment/report documentation |

The table groups related files; [product-files.txt](../../../benchmarks/product_validation/product-files.txt) lists their exact repository-relative paths, including the removed Evaluation component. Earlier parser/provider/database/deployment changes visible in Git are preserved work from the preceding phase, not new UI changes. No dependencies were added.

## L. Remaining work classification

| Classification | Work and reason |
|---|---|
| **Deployment blocker** | Linux parser/process/resource/temp/network acceptance on the actual API/worker hosts; worker host decision and adequate resources |
| **Deployment blocker** | Hosted Auth/RLS/private Storage/required existing migration acceptance; current deployed schema/settings remain unverified |
| **Required for complete admin operations** | Review/staging verification/separate production approval for the new aggregate function. Without it global queue visibility is incomplete, explicitly Unknown |
| **Recommended before deployment** | Rerun the 55 temp-directory-blocked tests/full backend suite on an unrestricted host; real phone, real upload/figure/table, two-tab refresh/revocation and profile/email/password smoke checks |
| **Recommended before deployment** | Actual optional provider health and usage checks with your ADMIN; configure host log retention; record session policy available on your current plan |
| **Safe to defer after initial release** | Broader bundle splitting and non-failing lint cleanup, larger manually reviewed benchmarks and future semantic verification work |

No calibration/general retrieval-quality claim is made. The product implementation is ready for the stated hosted acceptance work; this report does not certify an untested deployment.
