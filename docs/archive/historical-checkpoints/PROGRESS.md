# ResearchLens Development Progress

> Historical document — preserved as a development record. Its implementation and deployment status reflect the date it was written and must not be treated as the current system specification.

## Database diagnostics and vector persistence retries — 2026-11-16

Database failures now retain only original exception class, SQLSTATE (or explicit unknown), controlled category, transaction phase and elapsed time. Sanitized wrappers supply `database_*` codes while preserving existing HTTP quota/lifecycle mappings and unavailable-service handling. Permanent RPC errors remain permanent even if rollback also fails; raw driver messages, parameters, vectors and document content are not emitted by the new diagnostics.

The worker retains each successful Jina batch through up to two persistence-only retries with 0.5/1-second backoff, bounded by a 90-second local budget and the existing ingestion deadline. Before retrying it reloads the lease-fenced SQL checkpoint, requires the same building revision and immutable chunk/asset metadata, validates any already committed vectors against the generated float32 batch, and submits only missing vectors. A final lost commit acknowledgement can be resolved by one read without a fourth write. SQL overwrite rejection, lease checks, vector batch limits and whole-job retry scheduling are unchanged. Asset integrity checks run once within this uninterrupted attempt; exhausted retries and worker restarts still perform the normal asset checks. No cross-attempt embedding cache was introduced.

Verification: **50 focused offline tests passed**, including **22 new reliability tests** covering transient/permanent errors, transaction phases, rollback masking, ambiguous commits, partial persistence, lease loss, checkpoint changes and one Jina/asset-check pass. The relevant persistence/ingestion/figure run executed **64 tests: 57 passed and seven staging-dependent tests failed before parsing because of Windows temporary-directory access restrictions**. The disposable PostgreSQL fixture failed during `initdb` setup with the same temporary-root restriction; its **13 SQL tests did not execute**. Syntax checks and `git diff --check` passed. No hosted PostgreSQL/pgvector fault injection, provider calls, schema/migration edits, timeout increases, dependency changes, frontend changes, commit, push or deployment occurred. The original historical database failure remains unidentified.

Operator rerun after resolving the local temporary-directory/process restrictions:

```powershell
.\.venv-new\Scripts\python.exe -m unittest tests.test_database_reliability tests.test_cloud_database tests.test_cloud_checks tests.test_cloud_auth -v
.\.venv-new\Scripts\python.exe -m unittest tests.test_cloud_persistence tests.test_ingestion_regression tests.test_phase2_database tests.test_figure_images -v
```

## Private beta implementation and deployment preparation — 2026-11-16

Closed confirmed gaps without redoing Phase 1–3, hybrid retrieval or figure loading: provider Retry-After now preserves the upstream wait for deadline decisions; uncited factual generation fails acceptance and wholly uncited refusals use controlled server text; same-document owner/revision changes remount answer sessions; malformed source-page values cannot become page 1; PDF downloads verify registered size/hash; parser/export logs omit raw errors and filenames; API/worker shutdown closes initialized resources. Explicit production mode disables dotenv credential discovery, requires verified database TLS and deployed HTTPS CORS origins, checks startup configuration and hides public schema routes. Frontend builds validate public Auth settings and reject server secrets.

Prepared API/worker/test Docker targets, build-time offline Docling model provisioning, hardened Compose and Vercel settings, separate production environment templates and exact operator acceptance/startup steps in [DEPLOYMENT.md](../../deployment/DEPLOYMENT.md). The optional 24-case G22/G23 experiment uses the existing Groq adapter, only actually cited evidence, four-way labels and false-acceptance/rejection/latency/token/cost metrics. Human review and live semantic results are pending; no verifier was added to normal queries.

Verification boundaries: the initial full backend run passed **434 tests with one Linux-only skip**, including real Windows parser and disposable PostgreSQL checks. After changes, **38 focused tests** passed; final independent provider/semantic/database tests passed **47**, and six selected production/deadline/refusal/shutdown regressions passed. Frontend **67 tests**, explicit TypeScript checks and production build passed; lint completed with **30 warnings**. Frozen benchmark integrity passed **7 tests** again. A later full backend rerun was blocked by an unreadable installed Torch header; Windows sandbox temp/process limits and a failed automatic approval service also prevent final native/hosted checks. Docker/WSL are unavailable. No fresh hosted Supabase/provider/real-paper result is claimed. The user requested exact operator commands for blocked checks.

Remaining deployment blockers are final clean Linux/Docker acceptance (including real-paper parsing), verified hard host restrictions for both API admission and worker, and current hosted migration/Auth/ownership acceptance. A worker provider has not been selected or created. No production migration, deployment, new dependency, paid service, commit, push, benchmark edit or destructive cleanup occurred. [DEPLOYMENT_IMPLEMENTATION.md](../implementation-reports/DEPLOYMENT_IMPLEMENTATION.md) distinguishes completed implementation from pending runtime acceptance.

## Cloud ingestion checkpoint regression - 2026-11-13

Reproduced `ValueError: Persisted chunk parity mismatch` with both reported source PDFs, through offline Docling and then the actual worker with mocked external I/O. The Sensors paper produced 91 chunks, 24 assets and six tables (one with duplicate headers); the mental-health paper produced 74 chunks, 17 assets and no tables. Every mismatch was a character-span JSON list compared to a Python tuple. Document hashes and serialized chunk digests matched. The retry logs showed asset verification of existing checkpoints, not repeated PDF parsing. Initial failures were labeled persistence stage 3; retries misleadingly retained stage 1.

Provenance now serializes character spans as lists while keeping tuples internally. Strict checkpoint/chunk validation remains unchanged. Recovery reports stage 3 with operation, revision, checkpoint and retry context, controlled exception messages and a safe source function. Unknown exception bodies are withheld; credentials and extracted text are excluded. The separate duplicate-header domain serialization defect is fixed with positional cells and explicit table axes. New document hashes cover every table cell under `ordered-tables-v2`; unmarked immutable revisions retain `legacy-v1` hashes. Missing-asset recovery checks that original hash policy before restoring assets.

Verification: **394 backend tests run, 393 passed, one Linux-only isolation test skipped on Windows**; the disposable PostgreSQL/RLS tests passed. **30 new ingestion/table/diagnostic regressions** cover initial ingestion, retries, existing/missing assets, legacy checkpoints, multi-level/duplicate/blank headers, empty cells, provenance corruption and immutable hashes. Both real paper payloads reach READY in initial-ingestion and retry simulations with fake embeddings; intact retries perform zero reparses/uploads. Frontend **43 tests passed**, explicit TypeScript checking and production build passed, and lint passed with **30 existing warnings**. `git diff --check` passed. Earlier cleanup changes, datasets and current provider configuration are preserved.

No paid Jina/Groq calls, live retries, production migrations, deletion, commit, push, deployment or hybrid retrieval work occurred. Live READY remains unverified. [INGESTION_REGRESSION_REPORT.md](../implementation-reports/INGESTION_REGRESSION_REPORT.md) records the evidence, changed files, test results and the owner-operated retry procedure.

## Repository cleanup before hybrid retrieval — 2026-11-13

Removed the initial Python UI entry point `app.py`, `src/ui/`, UI-only credential tests, and the unused React roadmap placeholder and companion links. Removed the retired embedding adapter, SDK integration, obsolete limiter configuration, compatibility response fields, fixture identifiers and local environment block. The two obsolete packages have been uninstalled from the project virtual environment; supported dependency manifests were already clean.

Jina `jina-embeddings-v5-text-small` remains the sole embedding provider at 1024 dimensions. Its request implementation is unchanged, including asymmetric tasks, normalization, batching, retries and validation. Worker ingestion remains 75 RPM / 75,000 TPM and API query embedding remains 25 RPM / 25,000 TPM. Missing credentials and upstream failures remain controlled and visible. Supabase PostgreSQL + pgvector, private Storage, durable jobs/revisions, Auth/RLS, Docling, Groq and Phase 1-3 guardrails remain unchanged.

Historical milestones and research artifacts are retained. The checked-in evaluation CSV retains all 20 rows, original scores and provenance; only its embedding label changes to `retired-baseline`, avoiding any claim that those scores measure current Jina retrieval. Current documentation and frontend content describe the supported architecture exclusively. No hybrid retrieval, new dependencies, paid API calls, commits, pushes or deployments are part of this cleanup.

Verification: **118 isolated backend tests passed** (76 embedding/retrieval/storage/chunking/model/evaluation tests and 42 generation/cloud configuration/database tests), plus **two configuration-status HTTP smoke checks**. Frontend **43 tests passed**; configured lint passed with **30 existing warnings**; explicit TypeScript checks, the production build and `git diff --check` passed. The build retains its existing bundle-size warning. Syntax checks passed for **79 Python files**; **171 protected files** are byte-for-byte unchanged, and the complete Jina client and provider-factory logic match the pre-cleanup source.

The **full backend discovery command was attempted twice and could not complete**: installed PyTorch **2.14.1** crashes in its Windows DLL loader before test execution. A standalone `import torch` reproduces the failure without loading ResearchLens code. Parser dependencies were preserved; no passing full-suite or fresh backend runtime acceptance is claimed for this cleanup. Active code, configuration, documentation and frontend/build assets contain no retired runtime/provider identifiers. Remaining matches are retained ignored research metadata, old verification outputs and upstream dependency examples; see [CLEANUP_REPORT.md](../implementation-reports/CLEANUP_REPORT.md) for the full inventory and limitations.

## RAG Guardrails Phase 3 — extraction and evidence reliability — 2026-11-13

Completed the remaining repository implementation and audited **G08, G09, G14–G19, G28 and G29** against the current source and task-supplied requirements. [PHASE3_REPORT.md](../phase-reports/PHASE3_REPORT.md) records the individual findings, changes, verification and limitations. All existing uncommitted Phase 1/2, Supabase, Auth/UI and cache work was preserved.

Confirmed and fixed refusal classification occurring after conflict checks and frontend acceptance of contradictory partial/insufficient outcomes. Also fixed split-context separator overflow and configuration validation, preserved source ranges for neighboring context, protected scientific notation/quotations during explicit multipart decomposition, kept competing measurements together during context budgeting, and made exhausted-context responses truthful. Persisted evaluation ranks can no longer be invented or truncated; invalid labels/revision bindings are excluded from metrics, SQL rejects malformed ranks/labels/empty identities, and label-only CSV imports reject unknown records atomically.

Verification: backend **378 run, 377 passed, one Linux-only test skipped**, zero failures/errors; frontend **43 passed**; both explicit TypeScript checks, production build, configured frontend lint (exit 0, **30 existing warnings**), Python AST checks (**75 files**) and `git diff --check` passed. The full backend run includes **48 Phase 3 regressions** and **13 disposable PostgreSQL tests**, with only the unavailable pgvector type/norm substituted in that fixture. Real offline Docling and Windows parser protections remain covered. The production build retains its existing bundle-size warning.

Evidence sufficiency remains explicitly **uncalibrated**. Offline benchmark tooling validates saved human judgments, but no human-labeled held-out baseline, threshold, retrieval-quality improvement or semantic support accuracy is claimed. Legacy ready/building revisions retain their original chunk policy and validated vector checkpoints. Docling, Jina, Groq, Supabase and pgvector remain the supported stack. No paid provider calls, new dependencies, production migration, commit, push, deployment, G22/G23 or Phase 4/5 work occurred.

## RAG Guardrails Phase 2 — resource and exposure boundaries — 2026-11-12

Implemented the remaining G01–G04/G25–G27 repository boundaries while preserving the Supabase architecture and existing uncommitted Auth/UI/cache work. The individual Phase 1 audit and full Phase 2 change/configuration/test report are in [PHASE2_REPORT.md](../phase-reports/PHASE2_REPORT.md). Phase 1 is substantially implemented; source geometry, every-claim citation association and source-download checksum remain partial. Adapter zero/float32-invalid vectors were fixed narrowly so G25 provider failures cannot become insufficient evidence. No retrieval/semantic/later-phase work was started.

Upload byte/body deadlines and native preflight, parser resource/network/filesystem/staging budgets, atomic retry/upload cleanup transitions, fresh cached-user authorization, bounded provider/API/SSE execution and content-private telemetry were added. The forward-only Phase 2 migration is prepared only; no production data/migration/dashboard/deployment/provider call/commit/push occurred. Existing research data was retained.

Verification: offline backend **329 run, 328 passed, one Linux-only test skipped**, zero failures/errors; frontend **39 tests passed**, TypeScript/Vite production build passed with the existing bundle warning, frontend lint exit 0 with 30 existing warnings, Python syntax checks and `git diff --check` passed. Disposable local PostgreSQL **12 tests passed** for actual lifecycle/RLS policies using a substituted vector type (local pgvector unavailable). Windows native parser resource/supervisor-crash/cleanup and real offline Docling tests passed. A corrupt bytecode cache in the now-removed UI dependency caused one intermediate legacy-test import failure; the final suite uses an isolated bytecode-cache prefix without modifying dependencies.

Repository scope is complete; full production acceptance still requires the new migration/hosted pgvector/Auth/Storage verification, offline model provisioning, Linux seccomp/Landlock/cgroups or Windows native confinement, gateway aggregate/DNS limits and operator retention configuration. Phase 2 stops here; do not begin Phase 3 automatically. Historical project milestones named “Phase 2” below refer to earlier feature/migration plans, not the survey's RAG Guardrails Phase 2.

## Email Change Verification & Profile/Session Synchronization Fix — 2026-11-12

**Fixed why verified email updates appeared accepted on callback or left `Current Registered Email` unchanged in the UI.**

- **Root Cause Identified**:
  1. **Silent `#message=` Swallow During Supabase Double Confirmation**: With Supabase **Secure Email Change** enabled by default, clicking ONLY the link sent to the new email redirects to `/auth/callback#message=Confirmation+link+accepted.+Please+proceed+to+confirm+link+sent+to+the+other+email` (without `?code=` or `?error=`). `AuthCallback` previously saw a valid existing session and immediately navigated away, never warning the user that a second confirmation in their current/old email was still required before `auth.users.email` changes.
  2. **Stale `account.email` in `AuthProvider.tsx` for Same `user_id`**: Both `TOKEN_REFRESHED` and `SIGNED_IN` returned early whenever `next.user.id === accountRef.current.user_id`, so `/api/me` was skipped after email confirmation and `account.email` kept showing the old email even after `session.user.email` changed.
  3. **No Session Force-Refresh Across Tabs/Browsers & Missing Google OAuth Distinction**: Returning to the Profile tab after confirming in another browser/tab read the cached `localStorage` JWT without calling `refreshSession()`. Additionally, Google OAuth-only accounts had an unrestricted Email Change form even though their login identity is managed by Google OAuth.
- **Implemented Fix**:
  1. **`frontend/src/auth/errors.ts` & `frontend/src/pages/AuthPage.tsx` (`AuthCallback`)**: Added controlled `redirectNotice(url)` parsing for `#message=` / `?message=`, pausing auto-redirect to display a clear **"First Confirmation Accepted (Step 1 of 2)"** screen when Secure Email Change awaits confirmation from the other inbox. Added a check preventing redirect until `account.email` matches an updated `session.user.email`.
  2. **`frontend/src/auth/session.ts` & `frontend/src/auth/AuthProvider.tsx`**: Added `shouldRefreshAccountOnAuthEvent` so `SIGNED_IN`, `TOKEN_REFRESHED`, and `USER_UPDATED` automatically trigger a background `/api/me` refresh whenever `next.user.email !== account.email` (even on identical `user_id`), and added `forceSessionRefresh` via `supabase.auth.refreshSession()` (minting a fresh JWT that also bypasses stale backend token cache entries).
  3. **`frontend/src/pages/ProfilePage.tsx`**: Added window-focus/mount verification status sync while `pendingEmail` is present plus an explicit **"Check Verification Status"** button, updated instructions explaining double confirmation and same-browser PKCE links, and added a **"Managed by Google OAuth"** notice when signed in via Google-only OAuth without an email/password identity.
- **Verification Evidence**:
  - `npm --prefix frontend test`: **39/39 passed** (0 failures, 0 skips — added unit tests for `redirectNotice`, `shouldRefreshAccountOnAuthEvent`, and `loadSession(..., { forceRefresh: true })`).
  - `npm --prefix frontend run build`: **0 errors** (`tsc -b && vite build`).
  - `.venv\Scripts\python.exe -m unittest tests/test_cloud_persistence.py tests/test_api.py`: **61/61 passed** (`OK`).

---

## Ask & Answer Caching, Question Typing & State Persistence Fix — 2026-11-12

**Resolved the issue where Ask & Answer state, typed questions, and retrieved evidence chunks were not persisting on tab switch or navigation.**

- **Root Cause Identified**:
  1. **Strict Guard on Undefined Revision & Account**: In `AskAnswerView.tsx`, caching was guarded by `if (userId && revisionId && !isLoading)`. When `doc.active_revision_id` was `undefined` or null (local documents, active draft revisions), `revisionId` evaluated to `undefined`, silently preventing `getCachedRagState` and `setCachedRagState` from executing.
  2. **Question Typing Synchronization**: The user's typed question was only synchronized within `useEffect` when answers or chunks existed, meaning actively typed queries were lost if navigating away prior to running synthesis.
  3. **Multi-Tier Persistence**: In-memory `ragDataCache` was not backed by session storage, so browser refreshes or cold tab returns wiped the RAG state.
- **Implemented Fix**:
  1. **Resilient User and Revision Fallback**: Defaulted `effectiveUserId = account?.user_id || session?.user?.id || 'anonymous'` and `effectiveRevisionId = revisionId || 'active'`. Both getter and setter now always resolve clean stable keys.
  2. **Synchronous Typing Cache Sync**: In `AskAnswerView.tsx`, user keystrokes in `<input onChange>` and `<select onChange>` immediately push updates into `setCachedRagState`, ensuring any typed question is persisted instantly even if tabbed away mid-sentence.
  3. **Multi-Tier `sessionStorage` Backing**: `getCachedRagState` and `setCachedRagState` in `documentCache.ts` now synchronize to `window.sessionStorage` (`rl_rag_*`), providing durability across full page refreshes, tab switches, and returns from the Library.
- **Verification Evidence**:
  - `npm --prefix frontend test`: **36/36 tests passed** (including RAG typing persistence and isolation).
  - `npm --prefix frontend run build`: **0 errors**.

---

## Comprehensive 10-Point UX, Security, Auth & Deletion Implementation — 2026-11-11

**Implemented all 10 coordinated improvements across authentication, security, state persistence, profile reactivity, post-login UX, and safe background document deletion.**

1. **Ask & Answer State Persistence**:
   - Implemented `getCachedRagState`, `setCachedRagState`, and `clearRagCache` in `frontend/src/cache/documentCache.ts`, scoped by `[userId, documentId, revisionId]`.
   - Updated `frontend/src/components/workspace/AskAnswerView.tsx` with lazy reducer and state initialization from cache.
   - Preserves user question, synthesized answer, retrieved evidence passages, citations, active citation chip selection, and chunk expansion when navigating between workspace sections (Figures, Tables, Outline, Reader, Library).
   - Fresh submissions always initiate new semantic retrieval and LLM synthesis even if the question text is unchanged.
2. **Dedicated Password Recovery-Only Mode**:
   - Extended `AuthProvider.tsx` with `isRecovery: boolean` and `exitRecovery: () => void`.
   - Listens for `PASSWORD_RECOVERY` events in Supabase auth state change.
   - Suppresses `/api/me` profile fetches while in recovery mode.
   - Protected routes (`ProtectedRoute`) block access to `/library`, `/profile`, `/workspace/:id`, and `/admin/*`, redirecting to `/reset-password`.
   - `Navbar.tsx` replaces navigation links and profile dropdown with a dedicated "Password Recovery Mode" banner and "Return to Sign In" button.
   - Successful reset globally signs out the recovery session via Supabase, clears recovery state, and displays a prominent "Return to Sign In" CTA.
3. **Profile Password Reset Flow & Google Account Handling**:
   - In `ProfilePage.tsx`, detect Google OAuth-only accounts (`session.user.app_metadata.provider === 'google'`).
   - For Google-only accounts, hidden the password reset action and rendered an informational Google OAuth management card.
   - For password-capable accounts, triggering password reset dispatches the standard recovery email and guides the user into the recovery-only flow.
4. **Compulsory Full Name on Registration**:
   - Added compulsory "Full Name" input to `/register` in `frontend/src/pages/AuthPage.tsx`.
   - Validated: trimmed, non-empty, 2–100 characters.
   - Passed in Supabase `signUp({ options: { data: { full_name: trimmedName } } })`, triggering the PostgreSQL profile creation trigger with the user's display name.
5. **Post-Login Experience & Landing Redirection**:
   - In `AuthPage.tsx`, successful authentication displays a smooth success confirmation and redirect notice.
   - Redirects by default to the canonical Upload Paper home page (`/`) rather than `/library`.
6. **Accessible Show/Hide Password Toggle**:
   - Created reusable component `frontend/src/components/PasswordInput.tsx` with left Lock icon, password text input, and accessible `Eye`/`EyeOff` icon toggle.
   - Integrated across all password fields: Sign In, Sign Up (password & confirm), and Reset Password (new password & confirm).
7. **Email-Change Verification & Persistence**:
   - In `ProfilePage.tsx`, inspect `session.user.new_email`. If present, renders a prominent "Verification Email Sent" banner.
   - Retains the existing verified email in the header and profile details until Supabase confirms the update.
8. **Immediate Profile Picture Updates & Cache Invalidation**:
   - In `src/api/auth.py`, added `invalidate_token` to `TokenValidationCache`.
   - In `src/api/routers/account.py`, invalidates the user's cached token on avatar upload, removal, and profile edits so `/api/me` immediately returns fresh data.
   - In `frontend/src/pages/ProfilePage.tsx`, avatar updates trigger `refresh({ background: false })` and bump the avatar key, immediately reflecting changes across the Profile page and Navbar without page reload.
9. **Unified Post-Login Redirection**:
   - Updated `frontend/src/auth/navigation.ts` so `safeReturn` treats `/` as a valid destination and defaults to `/`.
   - Updated landing page and auth callbacks to use `/` as the primary home destination.
10. **Safe, Fast, Complete Background Document Deletion**:
    - **Tombstone State**: `delete_document` in `src/cloud/repository.py` marks `ingestion_status = 'deleting'` and sets `delete_requested_at = clock_timestamp()` in a single transaction, returning HTTP 202 Accepted immediately.
    - **Immediate Access Block**: Updated `repository.py` methods (`row`, `get_document`, `snapshot`, `list_documents`, `read_pdf`, `read_asset`) to filter out documents with `delete_requested_at is not null`. Any subsequent request to read PDF, assets, tables, outline, chunks, or generate answers immediately returns HTTP 404 Not Found.
    - **UI Reactivity**: `LibraryPage.tsx` optimistically removes the document from the list and purges client caches (`invalidateDocumentCache`).
    - **Physical Background Cleanup**: Worker cleans up `research-pdfs` storage, `research-assets` storage, and database records before final row removal.
11. **Verification Evidence**:
    - **Backend Test Suite**: **278/278 tests passed** in 10.52s (`.venv\Scripts\python.exe -m unittest discover tests`).
    - **Frontend Test Suite**: **35/35 tests passed** in 0.64s (`npm --prefix frontend test`).
    - **Frontend Production Build**: `tsc -b && vite build` completed cleanly with **0 errors**.

---

## Investigation & Fix: Recurring Supabase Storage `profile-avatars` Listing Requests — 2026-11-11

**The unnecessary recurring `POST /storage/v1/object/list/profile-avatars` requests occurring every ~5–10 seconds in the worker were diagnosed, resolved, and verified.**

- **Root Cause Identified**:
  - In `src/cloud/worker.py`, the worker's polling loop `Worker.run()` invokes `self.cleanup()` on every iteration (every 5 seconds when idle).
  - Inside `Worker.cleanup()`, an unthrottled avatar sweep loop called `self.db.rpc('avatar_cleanup_candidates')` followed by `self.storage.list_objects('profile-avatars', str(candidate['user_id']))` for **every active user account** in `researchlens.profiles`.
  - While intended as a defensive sweep for orphaned avatar assets from mid-upload transaction crashes, placing this unconditioned sweep inside the main 5-second polling loop caused `python-httpx/0.28.1` to issue `POST https://<project>.supabase.co/storage/v1/object/list/profile-avatars` requests every 5–10 seconds continuously, even with zero document ingestion or user activity.
- **Implemented Fix**:
  - **Decoupled Recurring Cleanup from Avatar Sweep**: Removed the unthrottled `avatar_cleanup_candidates` loop from the high-frequency `Worker.cleanup()` routine in `src/cloud/worker.py`.
  - **Event-Driven Cleanup Preserved**: `Worker.cleanup()` now strictly executes Storage API operations only when legitimate candidates are returned by `cleanup_candidates`:
    - Document storage deletions (`research-assets`, `research-pdfs`) run only when documents are flagged for deletion.
    - Profile avatar directory removals (`profile-avatars`) run only when an account is flagged for deletion in `candidates['accounts']`.
    - When the application is idle, `cleanup()` issues **zero Storage API requests**.
  - **Dedicated Maintenance Utility**: Isolated the sweep logic into `Worker.sweep_orphaned_avatars()` so it can be explicitly invoked during maintenance without polluting the worker's 5-second poll cycle.
  - **Zero Regression on Avatar Operations**: Preserved on-demand avatar upload (`PUT /api/avatar`), avatar download (`GET /api/avatar`), avatar deletion (`DELETE /api/avatar`), Storage RLS, and private bucket policies.
- **Verification Evidence**:
  - **New Automated Persistence Tests**: Added unit tests in `tests/test_cloud_persistence.py`:
    - `test_cleanup_when_idle_does_not_access_storage`: Verified `worker.cleanup()` with empty documents and accounts issues zero storage calls (`list_objects`, `delete_prefix`, `remove`, `get`, `put`).
    - `test_sweep_orphaned_avatars_cleans_unreferenced_files`: Verified `worker.sweep_orphaned_avatars()` properly lists and removes unreferenced avatar keys when explicitly invoked.
  - **Backend Test Suite**: **275/275 tests passed** (`.venv\Scripts\python.exe -m unittest discover tests`) in 16.011s with 0 errors.

---

## Final Major UI/UX Batch: Auth Redesign, Workspace Polish, Outline & Tables Caching — 2026-11-11

**All final major UI/UX improvements, design system unifications, and caching architectures are implemented and verified across all tests and production builds.**

- **Authentication & Profile Pages Redesign**:
  - Fully redesigned `AuthPage.tsx` (`/login`, `/register`, `/forgot-password`, `/reset-password`) using the ResearchLens warm scientific palette (`#FDFCF8`, `#FFFFFF`, `#626B45`, `#252821`, `#73766F`, `#EAE8E0`).
  - Implemented compliant Google OAuth button with official 4-color Google G icon and "Continue with Google" typography.
  - Added clear validation, loading spinners, success banners, and error alerts with distinct visual hierarchy.
  - Redesigned `AuthCallback` with centered verification cards, spinners, and account retry triggers.
  - Redesigned `ProfilePage.tsx` with dedicated cards for personal avatar management, display name editing, authoritative email management, security credentials reset, and a distinct red-bordered Danger Zone for permanent account deletion.
- **General Workspace Cleanup & Diagnostics Organization**:
  - Hidden raw document UUIDs from normal user-facing headers in `WorkspacePage.tsx`, displaying clean document titles with elegant filename secondary indicators.
  - Moved crowded technical diagnostics (FastAPI port 8000, Jina AI embeddings, Groq model names, vector dimensions) out of the main reading flow into an on-demand "System Diagnostics" modal accessible from a clean "System Online" indicator.
  - Retained a single, prominent Library shortcut button in `WorkspaceSidebar.tsx`.
- **Ask & Answer Polish**:
  - Enhanced evidence cards with responsive text wrapping (`break-words`), subtle secondary chunk identifiers, and unmistakable highlight animations when clicking bracketed citations (`[1]`, `[2]`).
  - Improved layout across mobile and desktop breakpoints while strictly preserving cosine retrieval ranking, similarity scoring, and Groq answer synthesis.
- **Shared Document Caching Architecture (`documentCache.ts`)**:
  - **Paper Outline Caching**: Scoped by `[userId, documentId, revisionId]` with automatic deduplication (`inflightOutline`) and memory caching. Prevents duplicate GET requests when switching away and returning. Legitimate empty outlines are cached.
  - **Tables Caching (including Empty Results)**: Scoped by `[userId, documentId, revisionId]`. Legitimate empty table responses (`count: 0, tables: []`) are cached as successful results so returning to the Tables page never triggers repeated GET requests.
  - **Shared Invalidation**: Atomic cache invalidation across all categories (figures, tables, outline, blobs) upon document deletion (`invalidateDocumentCache`) and user logout (`clearUserDocumentCache`).
  - **Background Prefetching**: When a document reaches `READY`, `prefetchDocumentAssets` non-blockingly prefetches figures, tables, and outline simultaneously.
- **Verification Evidence**:
  - Frontend test suite: **34/34 tests passed** (including 7 new caching tests in `document_cache.test.mjs`).
  - Production build: `npm --prefix frontend run build` completed in 447ms with **0 errors**.
  - Backend test suite: **273/273 unit and cloud tests passed** in 10.641s with **0 errors**.

---

## Critical Runtime Regression Fix: Dark Blue Blank Screen & View Crash Resolution — 2026-11-11

**The critical runtime regressions causing dark blue / blank screens across Figures, Structured Reader, and Paper Outline "Read" button were diagnosed, fixed, and verified.**

- **Root Causes Identified**:
  1. **Table Data Format Mismatch in Structured Reader (`TypeError: row.map is not a function`)**:
     - `src/models.py::DocumentElement.to_dict()` outputs table rows using pandas `orient="records"`, producing an array of dictionary records (`[{"col1": "val1", ...}]`) rather than an array of scalar arrays.
     - `StructuredReaderView.tsx` unconditionally called `row.map(...)` on `el.table_data.rows`, causing an immediate uncaught `TypeError` during render whenever any document element contained table data.
     - Because clicking "Read" on section headings in `OutlineView.tsx` navigated directly to `StructuredReaderView`, clicking "Read" also crashed on the identical render error.
  2. **Unsafe Synchronous Blob URL Resolution in `PrivateImage.tsx` (`TypeError: Overload resolution failed`)**:
     - In `PrivateImage.tsx`, `URL.createObjectURL(cached)` was called synchronously inside the `useState` initializer without validating whether `cached` was an instance of `Blob` or wrapping in `try...catch`.
     - When binary assets were prefetched or cached from IndexedDB/network as `ArrayBuffer` or `Uint8Array`, `URL.createObjectURL` threw an unhandled TypeError during React render in `FiguresView` and `StructuredReaderView`.
  3. **Root Body Background Color Exposing `#0b1120` on Unhandled Unmount**:
     - `frontend/index.html` retained legacy dark blue `<body class="bg-[#0b1120] text-slate-100">`. Any unhandled render exception caused React 19 to unmount the entire `#root` tree, exposing the dark blue canvas.
- **Implemented Fixes**:
  - **Defensive Table Rendering**: In `StructuredReaderView.tsx`, normalized row cells to dynamically handle both scalar cell arrays (`string[]`) and dictionary records (`Record<string, unknown>`).
  - **Safe Blob URL Utility**: In `PrivateImage.tsx`, introduced `createSafeBlobUrl` that validates `data instanceof Blob` (auto-wrapping `ArrayBuffer` / `Uint8Array` in `new Blob([data], { type: 'image/png' })`), checks `URL.createObjectURL` availability, and catches any runtime resolution exceptions without aborting component renders.
  - **Robust Cache Deserialization**: In `frontend/src/cache/figureCache.ts`, hardened `idbGet` and `fetchFigureAssetBlob` to guarantee instances of `Blob`.
  - **React Error Boundary Protection**: Created `frontend/src/components/ErrorBoundary.tsx` and wrapped each workspace tab view with `<ErrorBoundary key={activeTab}>`, ensuring any localized tab failure renders an in-workspace error card with a retry button instead of unmounting the entire application.
  - **HTML Theme Alignment**: Updated `frontend/index.html` body to `bg-[#FDFCF8] text-[#252821]`, preventing dark blue flashes.
  - **Navigation & Outline Safety**: Guarded `OutlineView.tsx` and `FiguresView.tsx` "View in Reader" and section navigation listeners against null/undefined element IDs.
- **Verification Evidence**:
  - **Resilience Test Suite**: Created `frontend/tests/views_resilience.test.mjs` verifying server-side and client rendering of `StructuredReaderView` (with `orient="records"` table data) and `FiguresView` (with non-Blob cached assets).
  - **Frontend Tests**: **27/27 tests passed** (0 failures).
  - **Production Build**: `npm --prefix frontend run build` succeeded in 449ms with **0 errors**.
  - **Backend Suite**: **273/273 tests passed** in 10.364s with **0 errors**.

**All Batch 2 & Batch 3 functional bugfixes, navigation separations, and reading improvements are implemented and verified.**

- **Paper Outline Bugfix**:
  - Investigated and resolved the root cause of `"Server busy. Retry shortly."` (HTTP 429). The ASGI `InputLimits` middleware had an overly restrictive default concurrency limit (`max_active=8`). Burst client loads (such as simultaneous outline, status, and background figure prefetching) tripped this limit. Increased `max_active` to 64 while maintaining body byte protections.
  - Hardened `get_document_figures` in `src/api/routers/documents.py` to ensure cloud storage image URLs are consistently generated for valid figure assets.
  - Verified `OutlineView.tsx` directly reuses persisted `ParsedDocument.get_sections()` without expensive parsing or external network calls.
- **Dedicated Tables & Figures Pages**:
  - Completely removed the `Tables | Figures` top-right toggle from both views.
  - Created standalone `TablesView.tsx` with dedicated heading, table metadata (`rows × cols`, page provenance), CSV download, Markdown copy, and responsive horizontal overflow handling.
  - Created standalone `FiguresView.tsx` with figure provenance (`Figure #`, page number), zoom modal, "View in Reader" navigation, and elimination of repeated "No caption detected" banners.
- **Structured Reader Polish**:
  - Implemented interactive Section Outline jumper with active section tracking synchronized with reader scrolling.
  - Added in-memory search with query match count and next/previous match navigation.
  - Integrated expandable figure modals and structured table views directly within the reading column while preserving page transition markers.
- **Library Sidebar Cleanup**:
  - Removed the redundant second Library navigation button in `WorkspaceSidebar.tsx`, leaving a clean, single, prominent Library shortcut.
- **Verification Evidence**:
  - Frontend test suite: **25/25 tests passed** in 508ms.
  - Production build: `npm --prefix frontend run build` completed in 603ms with **0 errors**.
  - Backend test suite: **273/273 unit and cloud tests passed** in 11.558s.

---

## Batch 1: UX, Figure Caching, Library Redesign & Ingestion Progress — 2026-11-11

**Batch 1 frontend performance and UX enhancements are implemented and verified across test suites and production build.**

- **Figure Metadata & Binary Asset Prefetching/Caching**:
  - Implemented scoped query keys `[userId, 'figures', documentId, revisionId]` and `figureAssetKey(userId, documentId, elementId)` in `frontend/src/cache/figureCache.ts`.
  - Added multi-tier storage: memory cache + IndexedDB (`researchlens_assets` / `figure_blobs`) to safely cache binary Blobs without using `localStorage`.
  - Background prefetching triggers non-blockingly upon document reaching `READY`.
  - Switching between views (Ask & Answer, Structured Reader, Tables & Figures) reuses cached metadata and binary assets without duplicate network requests.
  - Figure cache is safely invalidated on document deletion and wiped on sign-out (`clearUserFigureCache`), preventing cross-tenant leakage.
- **Library Page Redesign & Workspace Navigation**:
  - Redesigned `LibraryPage.tsx` using the ResearchLens design system (tokens, `#626B45` accents, `#FDFCF8` backgrounds, status pills, responsive layout, elegant truncation of long filenames).
  - Added Library as a first-class navigation item in `WorkspaceSidebar.tsx` with one-click return to research library.
  - Enabled immediate action controls: Open Workspace, Retry Analysis (for failed documents), and Delete with confirmation.
- **Durable Ingestion Progress Tracking**:
  - Extended repository and worker progress reporting across genuine stages: `Downloading PDF` (stage 1), `Parsing with Docling` (stage 2), `Persisting document data` (stage 3), `Generating Jina embeddings` (stage 4), and `Ready` (stage 5).
  - Library polls dynamically for active/in-progress jobs and stops polling as soon as all documents reach terminal states (`ready` or `failed`).
  - Preserved existing Retry analysis for failed documents without inventing mock progress percentages.
- **Verification Evidence**:
  - Frontend test suite: **25/25 tests passed** in 454ms (including 4 new regression tests covering figure metadata/blob caching, isolation, and eviction in `frontend/tests/figure_cache.test.mjs`).
  - Production build: `npm --prefix frontend run build` completed with **0 errors**.
  - Backend test suite: **273/273 unit and cloud tests passed** in 11.737s.

---

## Cloud ingestion chunk-position correction — 2026-11-10

**The reported `document_chunks.position` failure is fixed and verified against hosted Supabase. The latest failed upload reached READY on its first controlled retry.** This continuation is limited to the demonstrated ingestion defect; broader Auth, workflow, ownership/recovery and deployment acceptance remains pending.

- Root cause: `TextChunk` stores canonical order implicitly in the list returned by `LayoutAwareChunker`; its domain `to_dict()` intentionally has no persistence `position`. `parse_job` used those dictionaries directly, omitting the key consumed by `job_parse`. Both the applied SQL and ready-index loader require consecutive zero-based positions.
- Fix: `src/cloud/codec.py::encode_chunks` adds `0…n−1` in canonical list order. `parse_job` uses it; the worker rejects missing/null/noninteger/duplicate/gapped/reordered positions before the parse checkpoint, asset uploads or embeddings. Persisted chunk decoding uses the same check before asset recovery. Domain dictionaries, chunk IDs, content/manifests, embedding text, providers and ranking remain unchanged. No SQL migration or constraint change was needed.
- Regression evidence: **22 focused tests passed**; the full backend suite passed **269 tests**, exit code 0, 9.425 seconds with cached models offline. The first full-suite sandbox attempt hit Windows temporary-directory permissions; the authorized rerun passed without skipped failures. Tests cover actual parser-artifact generation with a real PDFium fixture and real chunker, fresh worker checkpoint/publication, malformed positions, persisted decoding, deterministic ordering, domain/hash/embedding parity and existing partial-vector recovery. Mocked parser/provider/database tests are not live integration evidence.
- Live failure-state inspection: three uploaded documents were failed after three attempts, with no active revision and cleared leases. Each retained exactly one source PDF and had zero extracted asset objects. The latest document's **valid-lease `job_snapshot` returned no building revision**, confirming that its failed parse transaction left no partial parse checkpoint. This check does not rely on owner RLS hiding unfinished rows.
- Live retry: used the existing owner-scoped `retry_document`, restricted worker `claim_job` and unchanged lease/heartbeat/transaction functions. The real isolated Docling parse committed **184 elements and 67 chunks at positions 0–66**. Real Jina passage embeddings committed in batches of **50 and 17**, with **1024 dimensions**. `job_publish` succeeded; the document is **READY, attempt 1, lease cleared**. Reload through the restricted API role passed document/content hash, chunk manifest, vector checksum, embedding-input and deterministic re-chunk parity checks. The controlled acceptance run took approximately 83 seconds, including inspection.
- Runtime: replaced the older workspace workers with exactly one updated persistent worker. Current local API readiness and frontend HTTP checks both returned **200**. Service identifiers are recorded in ignored `.cache/local-services.json`. No credentials were overwritten or printed, no legacy data was imported, and nothing was committed, pushed or deployed.

The two earlier uploads remain failed with their source PDFs retained; the existing library Retry action can now use the corrected producer. The accepted paper can be used for the remaining browser/query/Groq/citation/evaluation checks without rebuilding its verified index. Current per-function acceptance boundaries are in [SUPABASE_STATUS.md](SUPABASE_STATUS.md).

## Historical Supabase assessment and connection recovery — 2026-11-10

**Earlier assessment checkpoint, before the chunk-position correction and live retry above.** Both restricted database connections had recovered; application acceptance was pending and scope expansion was paused for assessment. Its 263-test/no-running-API observations describe that earlier checkpoint. [SUPABASE_STATUS.md](SUPABASE_STATUS.md) now contains the current evidence and the user's five-stage acceptance roadmap. The 2026-11-09 checkpoint below is also historical; its zero-user/missing-environment observations are no longer current.

### Completed in this session

- Preserved the existing migration, fresh dataset, owner/RLS boundaries, native Supabase Auth/SMTP, USER/ADMIN model and exact Jina/Groq/retrieval behavior. No migration replay, legacy import, commit, push, purchase or deployment occurred.
- Traced the application 503 to `GET /api/me` and its backend configuration/database dependency. Fixed explicit root `.env` loading with host-value precedence, safe configuration/worker diagnostics, database error mapping and off-event-loop profile loading. Frontend `.env` is supported and matches the backend public configuration.
- Hardened exact allowlisted callback/reset routing, safe destinations, validated-account navigation, reset guards and cancellation/expiry/error messages. Kept the Supabase SDK's automatic PKCE exchange and persistent sessions; added no duplicate code exchange or new Auth mechanism.
- Added `/api/ready`, invalid-claim checks, nullable Google-picture handling and credential-free secret-field representations. Removed the parser's API import; PDF image crop/close regressions pass and child dotenv loading is disabled.
- Prepared branded confirmation/recovery/email-change templates plus conditional replacements for four existing security notifications. Hosted templates were not inspected/saved; no notification toggle or passwordless flow changed. See `supabase/email-templates/README.md` for exact dashboard steps.
- Found missing TLS trust roots, then the pooler's invalid-role-password-format rejection, followed by the temporary API URL/password mismatch. Shipped the official public Supabase CA as a fallback for verified hosted connections, preserving explicit CA settings and TLS modes. The user's final private API password update cleared the connection checks; no real environment values were overwritten.

### Verification now recorded

- Live safe checks: API and worker configurations/connections pass; runtime logins are restricted/non-owner/non-BYPASSRLS; all seven RLS tables, pgvector 0.8.2 / 1024 dimensions and the profile trigger are present. Native Auth enables email/Google and requires confirmation. All three private buckets have the expected limits.
- Read-only remote catalogs: **71 validated constraints, 30 valid/ready indexes, nine foreign-key relationships**, seven application SELECT policies and the authenticated Storage download policy. The six migration versions/names were last matched to hosted history on 2026-11-09; runtime roles cannot inspect operator history, and no management connector is currently available.
- One confirmed Google account has one active USER profile, verified using the live restricted API database connection. No authenticated browser token was used for this profile inspection.
- Real-database application HTTP checks without dependency overrides: health/readiness **200**, guest `/api/me` **401**, invalid-token `/api/me` **401**. No API responded on local port 8000 at the final process check.
- Full backend suite: **263 tests passed**, exit code 0, 14.732 seconds; cached Docling models with offline mode. An initial sandbox run failed on Windows temporary-directory permissions; the authorized outside-sandbox rerun passed with no skipped application failures.
- Frontend: **20 tests passed**, zero failures/skips; TypeScript/Vite production build passed. The installed-SDK HTTP fixtures are local tests, not live OAuth/session evidence. The build retains a nonblocking large-bundle warning.
- Operator reports: Namecheap domain/DNS and Resend sending domain verified; native Supabase SMTP installed with ResearchLens sender; Google Cloud client, Supabase provider and exact local redirect URLs configured. SMTP delivery/hosted template/browser acceptance remains unverified here.

### Next work and manual dependencies

1. Start one current API/worker/frontend and complete browser Auth, valid-token `/api/me`, two verified users and one operator-provisioned ADMIN; save/reopen hosted email templates and verify actual messages.
2. Complete one new controlled cloud paper through Storage, jobs, Docling, real Jina vectors, ready reload, exact retrieval, Groq/citations, evaluation and usage. Then run the full A/B/ADMIN ownership matrix.
3. Verify worker crash/restart, partial-vector recovery, quotas/provider failures, deletion races/cleanup, demotion and secret/log boundaries; fix demonstrated defects with focused tests.
4. Build/measure on an available Linux/Docker runtime, provision models, configure proxy/TLS/CORS/monitoring/cleanup, select hosts and set production Auth URLs. Present a concrete deployment for separate approval.

The earlier populated-example credential exposure was reported and the example sanitized. The API password has since been replaced; confirmation of remediation for the previously affected worker password/server key remains operator-owned. This checkpoint contains no credential values and requests no unrelated rotation.

## Historical Supabase implementation checkpoint — 2026-11-09

**Paused at a resumable implementation/verification checkpoint for the user's AFK handoff. The migration is not complete or deployment-ready.** Source integration exists for stages 1–8; live acceptance and remaining hardening are outstanding. Do not interpret the historical completed milestones below as acceptance of the Supabase application.

### Implemented and inspected

- **Stage 1, database foundation:** Six complete migration files exist locally and their versions/names match the remote migration history for `odhvvdqecmqyapmlfqmk`. The seven application tables are `profiles`, `documents`, `document_revisions`, `document_elements`, `document_chunks`, `evaluation_runs`, and `llm_usage_records`. All have RLS and zero rows. pgvector 0.8.2 is installed; embeddings use 1024 dimensions. Restricted `researchlens_api` and `researchlens_worker` roles have no superuser, BYPASSRLS, CREATE ROLE or CREATE DATABASE privileges. Runtime transactions check their actual login, reject owners/privileged roles, and set verified identity transaction-locally. Fixed-purpose functions scope writes and worker leases.
- **Stage 2, identity:** FastAPI verifies access tokens through native Supabase Auth, validates project/token context and email confirmation, and loads a fresh active profile. `/api/me` exposes Auth account/profile information. USER/ADMIN authorization replaces the shared admin-key mechanism. ADMIN analytics do not grant cross-user document access; no public role-change endpoint exists.
- **Stage 3, frontend/profile:** Supabase JS persistent PKCE sessions, login/registration, Google sign-in, password-reset and native verified email-change flows; public homepage and protected workspace/library/profile/admin routes; safe login return destinations. Profile editing and private custom avatars with Google-picture fallback are wired. Provider delivery and browser flows remain unverified.
- **Stage 4, Storage/ownership:** Three empty private buckets exist: `research-pdfs` (50 MB/object), `research-assets` (10 MB/object), `profile-avatars` (2 MB/object). Owned download references and backend checks precede privileged writes/deletes. Authenticated Blob images/downloads and Bearer-authenticated progress streaming replace public asset access. Library list/delete/retry/PDF APIs exist. Actual HTTP Storage operations need acceptance tests.
- **Stage 5, durable ingestion:** One independent worker claims PostgreSQL jobs with bounded concurrency, attempts, heartbeats and fenced leases. Parsed content/assets checkpoint before embeddings; retries preserve valid vector batches. Parser subprocess uses a timeout, memory/page/artifact/asset/chunk limits, a filtered secret-free environment and offline model configuration. Cleanup and deletion are retryable. Actual crash/deletion races and hosted Linux limits remain unverified.
- **Stage 6, retrieval persistence:** Domain codecs preserve structured tables, ordered chunks and provenance. PostgreSQL vectors reload into the existing exact NumPy cosine/section-aware ranking pipeline. Fixture tests verify identical serialized passages/scores after vector serialization. No ANN index, ranking/threshold/model change, or legacy importer was introduced. Representative-paper and live PostgreSQL parity remain pending.
- **Stage 7, evaluation/analytics:** Evaluations and CSV label updates are owner-scoped. Groq's existing dashboard and metadata-only metrics use PostgreSQL and fresh backend ADMIN checks. The dashboard starts empty; retention cleanup is implemented. Live role demotion and positive/negative ownership tests remain pending.
- **Stage 8, account/operations preparation:** Account deletion deactivates profiles, tombstones documents/jobs and revokes leases before worker Storage/application/Auth cleanup. Failed external deletion retains a retryable marker. Upload/body limits and API request budgets exist. Docker/Compose and dependency manifests are preparation artifacts only; no image build, hosting purchase or deployment occurred.
- Fresh-start decision is preserved: no historical PDFs, extracted assets, chunks, vectors, evaluation datasets/runs or Groq records were imported, backed up, converted or deleted. Existing local data is disconnected from the supported API. Legacy source remains available for explicit tests/prototype use.

### Verification at this checkpoint

- `.venv/Scripts/python.exe -B -m unittest discover tests`: **233 tests passed**, zero failures/errors/skips, final exit code 0 (9.442 seconds reported). Includes the existing real Docling synthetic-PDF conversion and new mocked Auth/database/persistence/ownership/recovery tests. The Docling test made Hugging Face model-revision metadata GET requests and reused installed cached weights; this invocation was not strictly network-isolated. No live Jina/Groq or application Supabase acceptance was run.
- `npm --prefix frontend run build`: **passed**, TypeScript/Vite production build, exit code 0.
- `npm --prefix frontend test`: initial sandbox run failed before tests with Node `spawn EPERM`; rerun outside the sandbox **passed all 11 tests**, zero failures/skips, exit code 0.
- Read-only MCP reinspection: intended project URL, six migration records matching disk, all seven empty RLS application tables, three private buckets, zero Storage objects and zero Auth users; restricted role flags above; security advisors returned no findings. Advisor results are not a proof of application security or live two-user RLS.
- `git diff --check`: passed before the documentation handoff update; final recheck and status/diff inspection are recorded at the end of this checkpoint.

### In progress and incomplete

- End-to-end stages 2–8 acceptance requires real, verified Auth users and restricted database/Storage credentials. Source code and mocked tests alone do not complete those stages.
- Positive two-user database RLS and direct Storage policy tests; USER/ADMIN ID-substitution tests across **every** private API; fresh role demotion; real ingestion/retrieval/citations/evaluation; worker restart/lease expiry and deletion race/failure tests.
- Google first/returning sign-in and same-email identity handling; delivered signup/reset/email-change messages; persistent sessions and custom-avatar replace/remove in a browser.
- Representative synthetic/new-paper retrieval parity, resource measurement and calibrated relevance/evidence sufficiency. Existing thresholds remain unchanged. Prompt-injection protections retain the existing system-prompt boundary; broader adversarial tests and justified additional defenses are still required. No semantic citation support guarantee is claimed.
- Linux/container builds and parser resource enforcement, reverse proxy TLS/body/time/rate controls, model-cache provisioning, restart supervision, secret-safe logging audit, orphan/temp-file cleanup monitoring and operational runbook. The Docker model-cache volume starts empty and must be provisioned; do not launch it publicly as-is.
- Reconcile the original RAG Guardrails Phase 2 checklist (not present in the planning baseline) before marking that phase complete.

### Files changed in this implementation (all uncommitted)

- Database: `supabase/migrations/20261109123309_researchlens_foundation.sql`, `20261109124438_researchlens_lifecycle_fencing.sql`, `20261109125223_researchlens_private_storage.sql`, `20261109125513_researchlens_cleanup_locks.sql`, `20261109130636_researchlens_operator_policy_audit.sql`, `20261109130905_researchlens_bounded_admission.sql`.
- New backend package: `src/cloud/__init__.py`, `codec.py`, `database.py`, `isolation.py`, `limits.py`, `parse_job.py`, `repository.py`, `runtime.py`, `settings.py`, `storage.py`, `worker.py`.
- Backend/API: `src/api/auth.py`, `main.py`, `schemas.py`, `state.py`; routers `account.py` (new), `admin.py`, `documents.py`, `evaluation.py`, `generation.py`, `retrieval.py`, `system.py`; `src/retrieval.py` only removes question text from logs.
- Frontend: `frontend/package.json`, `package-lock.json`, `src/App.tsx`, `src/api/client.ts`, `src/components/Navbar.tsx`, `ProcessingModal.tsx`, `PrivateImage.tsx` (new), `workspace/StructuredReaderView.tsx`, `workspace/TablesFiguresView.tsx`; pages `AdminUsagePage.tsx`, `LandingPage.tsx`, `WorkspacePage.tsx`, and new `AuthPage.tsx`, `LibraryPage.tsx`, `ProfilePage.tsx`; new `src/auth/AuthProvider.tsx`, `navigation.ts`, `supabase.ts`.
- Tests: `tests/test_api.py`, `test_usage.py`, new `test_cloud_auth.py`, `test_cloud_database.py`, `test_cloud_persistence.py`, and `frontend/tests/auth.test.mjs`.
- Configuration/deployment templates: `.env.example`, new `requirements.txt`, `Dockerfile`, `compose.yaml`, `.dockerignore`. Real environment files and credentials were not populated.
- Documentation: `PROGRESS.md`, `ARCHITECTURE.md`, `README.md`, `DECISIONS.md`; new `SUPABASE_SETUP.md`; existing untracked `SUPABASE_MIGRATION_PLAN.md` is the planning baseline, whose legacy-migration assumptions are superseded by the approved fresh start.

### Manual configuration required

Follow `SUPABASE_SETUP.md` for precise operator steps. Privately provision distinct restricted API/worker passwords and set backend `DATABASE_URL`, `WORKER_DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `SUPABASE_SECRET_KEY`, existing Jina/Groq keys and exact frontend origins. Configure only the public URL/publishable key/API base URL in frontend `.env.local`. These credentials were absent/unconfigured; never replace restricted roles with postgres to work around access failures.

Enable/verify native email confirmation, secure email change, SMTP, exact local/production callback/reset allowlists and Google provider/Google Cloud OAuth credentials. Create two verified test accounts, then operator-provision one intended ADMIN UUID. Keep application/private schemas out of the Data API exposed-schema list. Prepare verified PostgreSQL TLS, model assets and a measured persistent worker host. No provider credentials, SMTP configuration or hosting was invented.

### Exact next steps to resume

1. Read this checkpoint, `AGENTS.md`, `SUPABASE_SETUP.md`, and the migration baseline with the user's updated decisions. Inspect `git status --short` and current diffs; preserve all existing uncommitted changes. Do not import/delete legacy data.
2. Confirm local migration versions still match `list_migrations`; **do not replay the six applied migrations**. Inspect existing schema/policies before any additional change.
3. Configure operator-owned credentials privately using setup sections 1–5. Start exactly one API and one worker with a provisioned Docling cache; keep the frontend on localhost until acceptance passes.
4. Run setup section 10's live acceptance matrix in stage order using new controlled test PDFs and two distinct verified accounts: database role/RLS, Auth/profile/routes, Storage ownership, durable ingestion/restarts, exact retrieval/provenance, evaluations/ADMIN analytics, account deletion/races. Include direct HTTP/Storage and SQL tests, not only UI restrictions.
5. Address each demonstrated failure with focused changes and meaningful tests. Add adversarial retrieved-content tests and finish remaining calibrated guardrails without arbitrary ranking/threshold changes or indiscriminate extra LLM calls.
6. Build/benchmark Docker on Linux, verify parser CPU/memory/network/temp-file limits and operational controls; select hosting without buying/upgrading/deploying unless separately instructed. Update documentation only with verified results.
7. Re-run backend unittest discovery, frontend tests and production build after changes. Inspect final status/diff and record acceptance evidence and outstanding manual actions. Mark stages complete only once their behavior is verified. Return to the remaining original Phase 2 work afterwards.

### Final handoff safety

No further implementation stage or migration was started during the handoff. All verification commands above have completed. No commits, pushes, hosting deployment, paid upgrades or destructive cleanup were performed. The working tree intentionally contains the listed implementation files for review/resumption; it is not a clean Git checkout. Missing runtime configuration fails closed rather than restoring local data or accepting the old shared admin key.

Final handoff review inspected 64 modified/untracked files, including new files omitted by ordinary `git diff`. Python AST parsing found no syntax errors; scans found no merge markers, unexpected empty files or added secret-key/JWT credential-pattern matches (this is a targeted check, not a comprehensive security audit). Tracked API/frontend/test diffs and configuration templates were reviewed; local migration filenames match all six remotely recorded versions. Final `git status --short`, diff summary and `git diff --check` were inspected after documentation updates; whitespace validation passed. Git emits only its configured LF-to-CRLF conversion warnings. No real environment/credential file is listed among the changes. Backend and frontend verification processes launched for this checkpoint have exited; no worker or deployment was started during the handoff.


## 1. Current Development Stage
**Stage**: Supabase source integration checkpoint; live acceptance and security/operational verification pending. RAG Guardrails Phase 1 was completed and verified on 2026-11-08; the original remaining Phase 2 work resumes after migration acceptance.

## 2. Completed Work
- [x] **RAG Guardrails Phase 1 — Deterministic Correctness & Reliability**:
  - Extraction accepts complete usable Docling output with source-page coverage/provenance checks; empty/partial/unusable results cannot silently become ready. Sparse equations, real tables, and image-heavy pages with usable content remain valid. Rejected results retain diagnostics.
  - Jina response validation enforces configured dimensions, finite numeric entries, exact count, and unique/ranged integer indices. Invalid responses never enter query cache or persisted indexes; oversized inputs fail without splitting logical vector mappings.
  - Full and partial vector caches now use validated format `2.0`, explicit ordered mappings, configuration identity, SHA-256 corruption checks, and atomic persistence with propagated errors. Current-document chunk/provenance comparison governs readiness and partial resumption. Cache-key version `v4_validated_index` invalidates older indexes; explicit reindexing rebuilds them.
  - Generation rejects malformed/empty/truncated/incomplete Groq responses and invalid citations with HTTP 502. Citation IDs and document/chunk/page/section provenance are validated against current evidence. This phase does not verify semantic claim support. Existing prompts, ranking, models, and fresh retrieval per question remain intact.
  - Frontend citation fields match the backend contract; all cited pages render. Runtime response validation and request-state resets prevent malformed responses or old answers/evidence being displayed as current results. Previous document sessions ignore late responses.
  - No new dependencies, services, models, schema migrations, or LLM calls. Architecture/acceptance decisions documented in `ARCHITECTURE.md` and `DECISIONS.md`.
  - Verification: **214 Python tests passed, zero failures/errors/skips**, using unittest discovery with external socket connections disabled and loopback permitted for FastAPI's in-process test infrastructure. The original real Docling PDF conversion test passed using installed local model assets. **8 frontend Node tests passed**; **frontend TypeScript/Vite production build passed**. Windows sandbox worker/temp-directory restrictions required verification outside the sandbox; no live Jina/Groq experiments, installs, or test deletions were used.
- [x] **Phase 4 Dedicated Admin API Usage Dashboard & Groq Prompt Caching Telemetry**:
  - **Zero-PII Backend Telemetry Store (`src/usage.py`)**:
    - Created normalized `UsageRecord` dataclass matching a future relational (PostgreSQL) schema: `id`, `timestamp`, `model`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `cached_tokens`, `latency_ms`, `success`, `error_type`, `cost_estimate_usd`.
    - Strictly omitted all sensitive content: no user prompts, questions, paper text, or API credentials stored.
    - Built thread-safe, atomic file persistence (`data/usage/usage.json`) in `UsageStore`.
    - Analytical aggregation methods: `get_overview()`, `get_cache_stats()`, `get_model_stats()`, and `get_history()` (with pagination, status/model filters).
    - Configurable model pricing (`ModelPricing`) including Groq's 50% discount on cached input tokens.
  - **Failure-Isolated Generation Hook (`src/generation.py`)**:
    - Extracted `prompt_tokens`, `completion_tokens`, `total_tokens`, and `prompt_tokens_details.cached_tokens` from Groq responses.
    - Accurately timed end-to-end generation latency with `time.perf_counter()`.
    - Wrapped telemetry recording in isolated `try...except` blocks ensuring generation requests never fail if the telemetry store encounters an error.
    - Updated `GeneratedAnswer` domain model and schemas to pass structured usage metadata.
  - **Backend Admin Authorization Boundary (`src/api/auth.py`, `src/api/routers/admin.py`)**:
    - Secured admin endpoints (`/api/admin/usage/overview`, `/cache`, `/models`, `/history`) via `verify_admin_access` dependency.
    - Constant-time secret verification (`hmac.compare_digest`) against `ADMIN_API_KEY` with local fallback `dev-admin-secret-key-change-in-prod`.
    - Rejects unauthorized access with HTTP 401 and descriptive resolution guidance.
  - **Frontend Admin Dashboard (`frontend/src/pages/AdminUsagePage.tsx`)**:
    - Built dedicated administrative UI at isolated route `/admin/usage` (deliberately not linked in public main navigation).
    - Top bar with real-time refresh, API key management modal with local storage persistence, and connection status badge.
    - Overview KPIs: Total Requests, Token Consumption, Estimated Costs, Avg Generation Latency.
    - Dedicated Prompt Caching Analytics: Cache hit rate gauge, cached vs uncached tokens visual progress bar, and cumulative dollar savings.
    - Model Breakdown table with per-model tokens, success rates, and costs.
    - Request History log table with status badges, latency indicators, cache hit tags, error messages, and pagination controls.
  - **Automated Verification**:
    - 23 unit tests in `tests/test_usage.py` verifying usage parsing, cache hit rates, cost calculations, store persistence, pagination, failure isolation, and admin auth headers.
    - Total test suite: 177 unit tests passing 100% offline.
    - Production frontend build verified with zero TypeScript errors.
- [x] **Jina AI Ingestion Pipeline & Strict Provider Enforcement**:
  - **Single Active Provider**: Enforced `jina-embeddings-v5-text-small` (1024 dimensions) as the exclusive embedding provider in the active FastAPI backend (`src/api/state.py`), eliminating embedding provider fallbacks.
  - **Explicit Failure Mode**: Resolved the silent failure where documents skipped embedding if the provider was unconfigured; pipeline now explicitly fails with `RuntimeError` and status `error`, exposing root cause.
  - **Cache & Re-Upload State Validation**: Updated document upload routing (`src/api/routers/documents.py`) and task reconstruction to check `retrieval_service.is_document_ready()` rather than blindly short-circuiting to `ready`.
  - **Structured Diagnostic Ingestion Logging**: Added comprehensive structured logs across pipeline stages (document start, layout elements/sections, chunks created, provider/model/dimension, request batching, vector counts received, cache storage completion) without leaking secrets.
  - **End-to-End Live Verification**: Verified full ingestion pipeline with Docling parsing, LayoutAwareChunker (21 chunks), live Jina API calls (`https://api.jina.ai/v1/embeddings`), 1024-dim vectors, local cache persistence, and semantic retrieval.
  - **Automated Test Suite**: 154 offline unit/integration tests passing (including 35 API tests, 23 embedding tests).
- [x] **Phase 1 Document Reader Baseline**:
  - Implemented domain models (`ParsedDocument`, `DocumentElement`, `DocumentMetadata`, `ElementType`, `BoundingBox`).
  - Implemented Docling parsing engine with `PyPdfiumDocumentBackend` for clean ligature decoding.
  - Implemented Page 1 multi-column front-matter reading-order normalization (`normalize_page1_frontmatter_reading_order`).
  - Implemented the initial Python UI prototype with 5 core tabs (subsequently retired and removed) (Reading, Tables, Figures, Outline, Export).
- [x] **Phase 2 Semantic Retrieval & Rate-Limit Hardening**:
  - **Early Embedding Integration & Rate-Limit Pacing (Historical Baseline)**:
    - Introduced conservative token budgeting, a shared rolling-window limiter, Retry-After handling, retry categories and credential-safe diagnostics.
    - The original SDK-specific token counting and oversized-text splitting were superseded by Jina integration and Phase 1 response/input validation; the retired adapter and account configuration are now removed.
  - **Automatic Indexing Lifecycle & Partial Batch Persistence (`src/retrieval.py`, `src/storage.py`)**:
    - Shifted indexing lifecycle from lazy (on first search) to automatic (immediately after PDF extraction and chunking).
    - Added partial-batch persistence (`save_partial`, `load_partial`, `delete_partial` in `LocalVectorStore`) so interrupted indexing resumes from the last completed batch without re-embedding earlier chunks.
    - Enforced that `find_evidence` queries only embed the new question (query embeddings) against existing local vectors without re-indexing document chunks.
    - Added `is_document_ready()` validation preventing search while indexing is in progress or failed.
  - **Initial UI Indexing Progress & Rerun Safety (Historical, UI Files Removed)**:
    - Added dedicated processing status card tracking the 5 stages: (1) PDF extraction, (2) Text chunking, (3) Document embedding generation, (4) Saving embeddings, (5) Ready to search.
    - Displaying completed chunks, total chunks, progress percentage, and active rate-limit wait notifications.
    - Secured prototype rerun safety: changing widgets or filters does not restart indexing; cached vectors survive reruns.
    - Failed indexing preserves the extracted document and provides a "🔄 Retry Indexing" action.
  - **Automated Testing Suite (50 Unit Tests Passing 100%)**:
    - `tests/test_models.py`: 4 tests
    - `tests/test_extractor.py`: 4 tests
    - `tests/test_parser.py`: 4 tests
    - `tests/test_chunker.py`: 15 tests (including split publication metadata fragment suppression, cross-page non-suppression, and legitimate numeric content retention)
    - `tests/test_embeddings.py`: 15 tests (historical mocked embedding client, batch limits, rate-limit pacing, Retry-After header, billing error, token counting, key security)
    - `tests/test_storage.py`: 9 tests (full cache, partial batch persistence, resumption, cache invalidation, deletion)
    - `tests/test_retrieval.py`: 8 tests (cosine ranking, top-5 limit, lifecycle ready checks, search blocking, partial resumption, query-only embedding)
    - `tests/test_retrieval_evaluation.py`: 10 tests (section-aware ranking, overview favoring abstract/conclusion over references, citation retrieval, methodology/results queries, missing metadata safety, ranking disabled fallback)
    - `tests/test_models.py`: 5 tests (RetrievedPassage serialization, defaults, and provenance integrity)
    - `tests/test_evaluation.py`: 11 tests (EvaluationStore persistence, duplicate prevention, relevance labels, CSV export/import, quote/newline preservation, error handling)
    - Total: 81 offline unit tests executing in ~5 seconds with zero real API calls or network dependencies.
- [x] **Phase 2.3 Retrieval Evaluation & Results Export Feature**:
  - **Isolated Evaluation Layer (`src/evaluation.py`)**:
    - Built standalone `EvaluationRecord`, `EvaluationRun`, and `EvaluationStore` completely decoupled from core retrieval logic.
    - Persistent local storage in `data/evaluation/evaluations.json` with atomic file writes.
    - Deterministic query run signatures (`compute_signature`) preventing duplicate additions upon repeated prototype interactions.
    - Full passage text preservation, page numbers, rank positions, section metadata, raw cosine similarities, and ranking scores.
  - **Relevance Labeling (0 / 1 / 2)**:
    - Added `relevance_label` support (2 = directly relevant, 1 = partially relevant, 0 = irrelevant, None = unlabeled).
    - Interactive in-app selectbox editor updating local storage reactively.
  - **Standardized CSV Export & Re-Import**:
    - Downloadable CSV containing all 17 canonical evaluation columns with RFC 4180 quote and newline escaping.
    - CSV sync uploader safely matching records by ID and updating relevance labels.
  - **Initial Evaluation Tab & Query Action (Historical UI)**:
    - "➕ Add to Evaluation Set" button in the Evidence Search results view.
    - Dedicated "🧪 Evaluation" tab in the initial prototype displaying summary metric cards, action bar (Export, Import, Clear), document/status filters, and run history.
    - Persistent access across app restarts, also viewable in the welcome state.

- [x] **Phase 2.5 Evaluation Workflow Stability & Automated Draft Generation**:
  - **Durable Local Label Persistence**:
    - Relevance labels (`0 = Irrelevant`, `1 = Supporting Context`, `2 = Direct Answer`) are saved immediately to `data/evaluation/evaluations.json` via atomic file replacement upon widget interaction.
    - Wired `on_change` callback (`_on_relevance_label_changed`) directly to `EvaluationStore.update_record_label`, eliminating loss of labeling progress on app/browser restarts or unexpected reloads.
  - **Stable Question Selector Interface**:
    - Replaced the collapsible question list with a stable Question Selector in the initial prototype.
    - The selected question remains active across reruns and widget changes via stable session state keys (`eval_selected_run_id`).
    - Renders its 5 retrieved passages in a clean, stable layout without accordion collapsing or position jumps.
    - Added progress metrics: questions fully labeled, passages labeled, passages remaining, and label breakdown (2 / 1 / 0).
  - **Automated Grounded Draft Dataset Generation**:
    - Implemented `generate_draft_evaluation_dataset` in `src/evaluation.py` to extract grounded queries from indexed paper chunks without external API calls or cost.
    - Grounded in section headers, key scientific concepts, and section types; links questions to their `expected_chunk_id` for automated Top-5 Recall evaluation.
    - Explicitly labels test cases with `origin="synthetic_draft"` vs. `origin="manual"`, allowing users to review, filter, or clear draft cases independently.
- [x] **Phase 2.6 Evaluation Dataset Generator Hardening & Centralized Embedding Rate-Limiting**:
  - **Retrieval Interface Fix (`src/retrieval.py`; initial UI subsequently removed)**:
    - Fixed `AttributeError: 'SemanticRetrievalService' object has no attribute 'semantic_retriever'` by correctly utilizing `retrieval_service.retriever` and adding first-class `retrieve()` and `retrieve_batch()` methods on `SemanticRetrievalService`.
    - Directly reuses loaded document vectors (`cached_data[1]`) without re-generating document embeddings.
  - **Centralized Rolling-Window Rate-Limiter (`src/embeddings.py`)**:
    - Created a shared global singleton `_GLOBAL_RATE_LIMITER` so embedding clients share a process-local rolling quota window. The historical account defaults were superseded by the current Jina configuration.
    - Implemented batched query embedding `embed_queries(queries: list[str])` sending all draft questions in a single API call (~150 tokens), avoiding multiple discrete API calls and preventing rate-limit stalls.
    - Added an internal query embedding cache avoiding duplicate embedding requests for identical queries.
  - **Resilient Evaluation Dataset Generation & Resumption (Historical Prototype UI)**:
    - Deduplicates draft queries against already stored evaluation runs before embedding or retrieving.
    - Resumes gracefully if interrupted without repeating completed embedding work or duplicating evaluation records.
  - **Regression Test Coverage**:
    - Added tests for `SemanticRetrievalService.retrieve_batch`, shared rate limiter singleton, batched `embed_queries` API requests, and draft generation resumption across `tests/test_retrieval.py`, `tests/test_embeddings.py`, and `tests/test_evaluation.py`.

- [x] **Phase 3 Grounded LLM Synthesis & Research Q&A (RAG Milestone 1 & 2)**:
  - **Groq Integration & Model Configuration (`src/generation.py`)**:
    - Direct OpenAI-compatible client integration connecting to official Groq API endpoint (`https://api.groq.com/openai/v1`).
    - Configured for `openai/gpt-oss-20b` default (with `openai/gpt-oss-120b` fallback).
    - API keys loaded purely from environment variables (provider keys; current supported keys are `GROQ_API_KEY` and `JINA_API_KEY`) and local `.env` files via `python-dotenv`.
    - Removed all raw API key input fields from the initial prototype sidebar; replaced with non-leaking Configured / Missing status indicators and setup guidance.
    - Placeholder-only `.env.example` committed; actual `.env` strictly git-ignored.
  - **Plain Text Answer Generation & Conservative Normalizer (`src/generation.py`)**:
    - System prompt strictly instructs model to avoid Markdown bold, italics, headings, decorative asterisks, and unnecessary quotes around ordinary phrases.
    - Implemented `clean_answer_markdown` function to conservatively clean accidental formatting while preserving mathematical expressions (`2 * x`), technical identifiers (`AES_256`), and citation brackets (`[1]`, `[2]`).
  - **Decoupled Architecture & Domain Models (`src/models.py`, `src/generation.py`)**:
    - `GroundedCitation` and `GeneratedAnswer` domain models maintain domain abstraction.
    - Application-side citation validation resolves claims against true document metadata, preventing hallucinations and detecting citation anomalies.
  - **Streamlined Professional RAG UI (`app.py`, `src/ui/components.py`, `src/ui/styles.py`)**:
    - Cohesive blue, white, and grey design direction avoiding excessive emojis and visual clutter.
    - Compact query submission layout: full-width question input with inline model selector, top-k number input, and submit button.
    - Clean typography in `.rag-answer-box` with readable line height.
    - Dedicated, compact `.citation-card` components displaying page provenance, section heading, cosine similarity, and exact passage text without excessive scrolling.
  - **Automated Testing Suite (112 Tests Passing 100% Offline)**:
    - 23 tests in `tests/test_generation.py` verifying prompt formatting, plain-text normalization, citation extraction and deduplication, out-of-bounds citation rejection, mocked generation, refusal handling, missing credential safety without remote calls, and verification that UI components never render or leak secret keys.
    - Full offline test suite: 112 tests passing in 7.4s with zero external network dependencies.

- [x] **Phase 1 Migration: FastAPI Backend Layer**:
  - Implemented decoupled REST API in `src/api/` with FastAPI, Pydantic v2 schemas, and dependency-injected `AppState`.
  - Created endpoints for document upload, processing status, structured document retrieval, vector evidence retrieval, grounded Groq synthesis, and evaluation dataset management.
  - Added Server-Sent Events (SSE) `/api/documents/{id}/events` providing truthful 5-stage document lifecycle progress.
  - Tested with offline mocked unit tests in `tests/test_api.py`.
  - Kept the initial prototype during the API transition; it has since been retired and removed.

- [x] **Phase 2 Migration: Frontend Foundation, Landing Page & Groq Resilience**:
  - **Groq Integration Investigation & Hardening (`src/generation.py`, `src/api/routers/generation.py`)**:
    - Identified root causes: runtime `.env` changes were ignored due to single initial evaluation; generic exceptions masked actual errors; synchronous network calls ran on FastAPI main event loop.
    - Implemented `load_dotenv()` reloading and dynamic environment checks in `GenerationService.is_configured()` and `_get_client()`.
    - Added dedicated exception subclasses: `GroqAuthenticationError` (401), `GroqRateLimitError` (429), `GroqModelNotFoundError` (404), `GroqConnectionError` (504), `GroqAPIKeyMissingError` (503).
    - Added `sanitize_api_error` masking API keys and bearer tokens from all logs and client responses.
    - Offloaded synthesis invocation via `asyncio.to_thread` for non-blocking FastAPI async execution.
    - Verified 23 unit tests in `tests/test_generation.py` pass cleanly offline.
  - **React + Vite + TypeScript Frontend (`frontend/`)**:
    - Initialized Vite + React 19 + TypeScript + Tailwind CSS v4 in `frontend/`.
    - Configured centralized API client (`frontend/src/api/client.ts`) referencing `VITE_API_BASE_URL` with typed schemas.
    - Configured CORS in FastAPI allowing local frontend dev ports (5173, 3000).
    - Preserved zero-secrets frontend contract (API keys strictly maintained on backend).
  - **Landing Page Design & Scientific Research Aesthetic**:
    - Implemented visual palette: Deep Navy (`#0b1120`, `#172554`), Cool White (`#f8fafc`), Teal (`#14b8a6`), slate accents.
    - Full-screen Hero section with background grid, clear scientific branding, and headline.
    - `Navbar.tsx` introduced embedding and Groq configuration indicators. Current UI shows Jina/Groq only; prototype companion links have been removed.
    - PDF Drag-and-Drop + File Picker `Dropzone.tsx` with MIME/extension and 50MB file size validation, selected file preview card, and duplicate submission locking.
    - 4 Technical Feature Pillars (`FeatureSections.tsx`): Evidence-Grounded Research Q&A, Structured Paper Reading & Layout Navigation, Tables/Figures & Document Insights, Research Evaluation & Benchmark Exports.
    - Academic `Footer.tsx` with architecture badges.
  - **Truthful Processing Experience (`ProcessingModal.tsx`)**:
    - Animated research lens / scanning document loader.
    - Real-time progress tracking actual backend states: Validate & Hash -> Docling Layout Analysis -> Structure Normalization -> Semantic Chunking -> Vector Indexing.
    - Integrated Server-Sent Events (`/api/documents/{id}/events`) with automatic fallback to polling `/api/documents/{id}/status`.
    - Graceful error recovery with user-friendly error banners and retry action.
  - **Minimal Workspace Scope (Historical Placeholder, Subsequently Removed)**:
    - Post-processing placeholder on `/workspace/:documentId`.
    - Displays confirmed document metadata (document ID, filename, pages, structured elements, tables, figures).
    - The initial handoff UI was superseded by the full React workspace; the unused placeholder and its companion links are now removed.
    - Clean call-to-action to upload another paper.
  - **Build Verification**:
    - `npm run build` succeeds cleanly with 0 TypeScript errors.
    - Vite dev server running on `http://localhost:5173/`.

- [x] **Phase 3.5 Academic Visual & Architectural Redesign (Completed & Verified)**:
  - **Light Academic Research Design System (`#FDFCF8` Aesthetic)**:
    - Replaced the dark navy/cyan dashboard with a calm, scholarly academic palette:
      - Application background: `#FDFCF8`
      - Surface: `#FFFFFF`
      - Primary text: `#252821`
      - Secondary text: `#73766F`
      - Primary accent: `#626B45` (olive green)
      - Subtle gold accent: `#E9DFC0`
      - Muted surface: `#F5F4EE`
      - Border: `#EAE8E0`
    - Restrained 4–8px corner radii, zero emojis, refined typographic hierarchy.
    - Updated `Navbar.tsx`, `Footer.tsx`, `LandingPage.tsx`, `Dropzone.tsx`, `ProcessingModal.tsx`, `FeatureSections.tsx`, and `WorkspaceSidebar.tsx`.
  - **Genuine Desktop Split Ask & Answer (`AskAnswerView.tsx`)**:
    - Replaced vertical stack with genuine desktop two-column split layout:
      - Top: Compact query bar with input, Top-K selector, and "Ask Paper" button.
      - Left column (~45%): Supporting Evidence Passages with independent scroll, cosine similarity ranks, and section provenance.
      - Right column (~55%): Grounded Synthesis with independent scroll, model details, and verified bracket citations.
    - Interactive citation links: clicking citation chip `[1]`, `[2]` in synthesis smoothly scrolls to and highlights the corresponding evidence passage in the left column.
  - **Real Figure Extraction & Serving Endpoint (`documents.py`, `TablesFiguresView.tsx`)**:
    - Implemented `GET /api/documents/{document_id}/figures/{element_id}/image` endpoint with regex ID validation, disk cache (`data/figures/{doc_id}/{elem_id}.png`), and high-resolution on-demand extraction via `pypdfium2`.
    - Enabled `generate_picture_images = True` in `DoclingParser`.
    - Replaced placeholder bounding box cards in `TablesFiguresView.tsx` with real `<img>` rendering, click-to-enlarge modal dialog, and direct image download.
  - **Academic Structured Reader Flow (`StructuredReaderView.tsx`)**:
    - Replaced artificial paragraph cards with a clean continuous academic reading stream (standard paragraph spacing and typography).
    - Added collapsible left mini outline sidebar for rapid section jumping.
    - Clear page transition indicators (`Page N`) and clean formula block styling.
  - **Verification & Test Coverage**:
    - `npm run build` succeeds cleanly in 207ms with zero errors.
    - All 140 backend unit and integration tests passing 100% offline.

- [x] **Phase 3.6 Bug-Fixing & Data-Correctness Pass (Completed & Verified)**:
  - **Bug 1: Real Figure Extraction & Serving Pipeline**:
    - Root Cause 1: `DocumentElement` lacked a `.bbox` convenience property mapping `self.provenance[0].bbox`, causing `has_img` checks to evaluate to False. Added `@property def bbox(self) -> Optional[BoundingBox]` to `DocumentElement` in `src/models.py`.
    - Root Cause 2: Vite lacked an `/api` proxy in `frontend/vite.config.ts`, returning SPA `index.html` (text/html) instead of delegating to FastAPI on `:8000`, which caused the browser `<img>` to fail loading. Added `proxy: { '/api': { target: 'http://localhost:8000', changeOrigin: true } }`.
    - Root Cause 3: Uploaded PDF bytes and parsed documents were purely in-memory in `AppState`. Added durable disk persistence in `src/api/state.py` (`data/documents/{doc_id}.pdf` and `{doc_id}.meta.json`), background pre-extraction of figure images (`data/figures/{doc_id}/{elem_id}.png`), and automated recovery on server restarts.
    - Secure figure serving: `GET /api/documents/{document_id}/figures/{element_id}/image` in `src/api/routers/documents.py` validates path traversal, checks regex identifier safety, and delivers cached PNGs or extracts dynamically with `pypdfium2`.
    - Frontend figure components: `TablesFiguresView.tsx` and `StructuredReaderView.tsx` updated with real image rendering, spinners, error retry fallbacks, and modal enlargements.
  - **Bug 2 & 3: Container Constraints & Vertical Scrolling**:
    - Root Cause: In `frontend/src/pages/WorkspacePage.tsx`, the content view container `<div className="flex-1 overflow-hidden">` lacked flex column layout and `min-h-0`. Child view containers used `flex-1 overflow-y-auto` which expanded to full content height inside an unconstrained flex item, causing the outer container to clip all scrolling.
    - Added `min-h-0 flex flex-col` to `WorkspacePage.tsx` and ensured outer wrapper containers in `OutlineView.tsx`, `TablesFiguresView.tsx`, `EvaluationView.tsx`, and `ExportView.tsx` use `<div className="flex-1 min-h-0 h-full overflow-y-auto w-full">` with inner constrained content wrappers (`max-w-4xl mx-auto`).
    - Verified smooth vertical scrolling across all tabs without horizontal overflow.
  - **Bug 4: Cosine Similarity Scoring & Serialized Field Mapping**:
    - Root Cause: In `src/models.py`, `RetrievedPassage.to_dict()` serialized `similarity_score`, `raw_similarity`, and `ranking_score`, but the frontend expected `cosine_similarity`. As a result, `(passage.cosine_similarity ?? passage.score ?? 0)` evaluated both to `undefined` and fell back to `0.00`.
    - Added `"cosine_similarity": self.raw_similarity` and `"score": self.ranking_score` to `RetrievedPassage.to_dict()` in `src/models.py` and `EvaluationRecord.to_dict()` in `src/evaluation.py`.
    - Updated TypeScript interfaces in `frontend/src/api/client.ts` to include optional fields `cosine_similarity`, `raw_similarity`, `similarity_score`, `score`.
    - Replaced hardcoded `0.00` fallbacks in `AskAnswerView.tsx` and `EvaluationView.tsx` with robust checks `{typeof val === 'number' && !isNaN(val) ? val.toFixed(3) : 'N/A'}` and relabeled metric header to `Cosine:`.
  - **Table Extraction Validation**:
    - Inspected `ReasearchPaper2doc.pdf` (`media_1792414403138.pdf`) across all 10 pages; verified it contains 37 figures and genuinely 0 tabular elements.
    - Added unit test in `tests/test_api.py` (`test_get_document_tables_structured_columns_rows`) verifying that papers with tables parse columns and rows correctly into structured JSON.
    - Provided informative empty-state feedback in `TablesFiguresView.tsx` when papers contain no tables.
  - **Verification & Empirical Validation**:
    - 145 unit tests passing 100% offline (`python -m unittest discover tests`).
    - Frontend production build (`npm run build`) builds cleanly with zero errors.
    - Live end-to-end verification against running FastAPI (`:8000`) and Vite (`:5173`) confirmed 37 figures extracted, HTTP 200 PNG image delivery, and real cosine similarities (e.g. 0.5812, 0.5452, 0.5425) without embedding rate-limit violations.

- [x] **Phase 3.7 Jina AI Embedding Migration & Initial UI Retirement (Completed & Verified)**:
  - **Initial UI Retirement**:
    - Officially retired the initial Python UI as an actively maintained application. React + FastAPI established as the sole primary application.
    - The archived `app.py` and `src/ui/` files were subsequently removed during the 2026-11-13 repository cleanup; shared domain processing and research data remain.
    - Cleaned up primary documentation (`README.md`, `PROJECT.md`, `AGENTS.md`, `ARCHITECTURE.md`, `DECISIONS.md`) to guide users exclusively to React + FastAPI.
  - **Jina AI Embeddings (`jina-embeddings-v5-text-small`) Integration**:
    - Implemented `JinaEmbeddingService` in `src/embeddings.py` adhering to `EmbeddingService(ABC)`.
    - Integrated with synchronous `POST https://api.jina.ai/v1/embeddings` using `httpx`.
    - Configured 1024 output dimensions, `"normalized": True`, and asymmetric task LoRA routing (`retrieval.passage` for document chunks, `retrieval.query` for search questions).
    - Configured rolling-window rate-limiting and token budgeting for Jina's 100 RPM and 100,000 TPM tier with `Retry-After` header extraction and jittered backoff.
  - **Cache Isolation**:
    - Deterministic composite SHA-256 cache keys incorporate the model name (`jina-embeddings-v5-text-small`), guaranteeing that current Jina vectors and incompatible historical vectors remain cleanly segregated on disk without manual cache purging.
  - **FastAPI State & System Status**:
    - Updated `AppState.get_embedding_service()` in `src/api/state.py` to activate `JinaEmbeddingService` by default.
    - Updated `SystemStatusResponse` in `src/api/schemas.py` and `src/api/routers/system.py` to provide generic `embedding_*` fields and Jina configuration information. Retired-provider aliases were subsequently removed.
  - **React Frontend Reflection**:
    - Updated `SystemStatus` interface in `frontend/src/api/client.ts`.
    - Updated `WorkspaceSidebar.tsx`, `Navbar.tsx`, `ProcessingModal.tsx`, `FeatureSections.tsx`, `LandingPage.tsx`, and `Footer.tsx` to display Jina AI status accurately.
  - **Verification & Test Coverage**:
    - Added unit test suite `TestJinaEmbeddingService` in `tests/test_embeddings.py` covering request construction, task routing, query caching, authentication errors, rate-limit retries, and cache isolation.
    - Verified all 153 tests pass 100% offline via `python -m unittest discover tests`.
    - Verified frontend production build succeeds cleanly via `npm --prefix frontend run build`.

## 3. Work In Progress
- [ ] Supabase live acceptance and remaining hardening, as detailed in the checkpoint above. Historical local-application end-to-end results do not validate the new Supabase runtime.

## 4. Outstanding Tasks (Phase 4 Roadmap)
- [ ] **Phase 4: Advanced Cross-Referencing & Enhanced Visuals**:
  - Split-pane side-by-side reading view with synchronized PDF canvas annotations.
  - Direct bounding box coordinate highlighting for cited passages.
  - In-text bracket references linked to bibliography items.
  - Formula rendering enhancements with KaTeX / MathJax normalization.

## 5. Startup and Configuration Instructions

The supported application's current instructions are in `SUPABASE_SETUP.md`. Configure restricted Supabase API/worker credentials, native Auth and frontend public values first; start one independent worker with provisioned local models alongside FastAPI. The server fails closed without cloud configuration.

### Prerequisites
- Python 3.13+ virtual environment in `.venv/`
- Node.js 22.12+ with `npm` (required by Vite 8)

### Backend Startup (FastAPI)
```powershell
.\.venv\Scripts\python -m uvicorn src.api.main:app --host 0.0.0.0 --port 8000 --reload
```
- API Base URL: `http://localhost:8000`
- Interactive API Docs: `http://localhost:8000/docs`

### Frontend Startup (React + Vite)
```powershell
cd frontend
npm install
npm run dev
```
- Frontend URL: `http://localhost:5173`

### Environment Configuration (.env)
Place the following keys in your root `.env` file (never commit this file):
```bash
# Jina AI API key (required for semantic chunking & retrieval)
JINA_API_KEY="your-jina-api-key-here"

# Groq API key (required for grounded RAG answer synthesis)
GROQ_API_KEY="your-groq-api-key-here"

# Also configure the Supabase values in .env.example using SUPABASE_SETUP.md.
# ADMIN_API_KEY is no longer used; an operator-provisioned ADMIN session is required.
```
Frontend `.env` in `frontend/.env`:
```bash
VITE_API_BASE_URL="http://localhost:8000"
```

### Accessing Admin Usage Dashboard
- Admin Dashboard URL: `http://localhost:5173/admin/usage`
- The dashboard is linked for authenticated ADMIN profiles only.
- Sign in as an operator-provisioned ADMIN; backend authorization applies to every endpoint. No key settings modal or shared admin key is used.

## 6. Known Limitations
- **Jina AI Free Tier Limits**: 100 RPM and 100,000 TPM restrictions enforced by centralized global rate limiter.
- **Groq Free Tier Rate Limits**: Standard TPM/RPM limits apply per model. Model defaults to `openai/gpt-oss-20b`.

## Product UI and protected operations — 2026-11-17

- Implemented research-focused landing/library/workspace copy, shared account actions and mobile drawer; removed normal diagnostics, provider/ranking labels and frontend Evaluation while preserving backend/offline evaluation. Ask & Answer retains citations/acceptance and unchanged advanced Top-K; mobile Answer/Sources tabs keep evidence readable.
- Profile is one centered column with existing avatar/email/security/deletion actions. Auth uses single-flight resolution and one same-account 401 replay, ignores obsolete results, and preserves verified UI during routine refresh/temporary outages. `VITE_AUTH_PERSIST_SESSION` controls browser persistence only; hosted JWT/session policies remain unverified.
- Durable processing uses honest backend stage labels/SSE/status recovery; no invented percentage. Terminal duplicate events and retry preserve the existing document/pipeline. Figure dialogs, forms, tables and account menus gained accessible focus/keyboard/mobile behavior.
- Admin `/admin` (existing `/admin/usage` alias) integrates existing Groq usage with actual restricted database and optional provider/private bucket observations, bounded safe API events and lease/queue observations. Backend ADMIN authorization protects the new endpoints and legacy system diagnostics. The read-only admin aggregate migration is prepared only; no RLS/table/policy changes or hosted role promotions were applied.
- Final local validation: 87 frontend tests passed, 64 focused backend tests passed; both TypeScript checks and production build passed. Lint exits 0 with 39 warnings; build retains a 730.16 kB JS chunk warning. The broader backend attempt ran 122 tests: 67 passed and 55 Windows temporary-directory PermissionError setup errors; operator rerun required. Actual fixture browser rendering recorded 60 page/viewport combinations at 360/390/430/768/1440 CSS pixels, no page overflow; citations/menu/logout/recovery/table scrolling and outcome/status flows were exercised.
- Hosted Auth/Storage/RLS/provider checks, administrator presence and Linux deployment acceptance are unverified. See `UI_IMPLEMENTATION.md` for A–L results/limitations, `ADMIN_ACCESS.md` for secure access/provisioning and `SESSION_CONFIGURATION.md` for the lifetime/settings table. No commit, push, deployment or production migration occurred.

### Local admin operations 404 recovery — 2026-11-17

Confirmed the source router and `/api` registration were correct, but the port-8000 Uvicorn process had started before the operations implementation and had reload disabled. Restarted only that verified API process; both live operations routes now reach authentication (401 without a token) and appear in live OpenAPI. AdminOperations now gives a backend-specific 404 message instead of a missing-paper message. Added exported-app/factory registration and reachability tests plus GET/POST panel-error regression coverage. Admin backend tests: 15 passed; complete frontend: 88 passed; TypeScript/production build and diff checks passed. Authorization, roles, RLS, migrations and workers remain unchanged. See `ADMIN_ROUTING_FIX.md` for exact evidence and restart command.



