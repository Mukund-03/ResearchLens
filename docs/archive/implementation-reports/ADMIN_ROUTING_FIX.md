# Admin operations routing fix — 17 November 2026

> Historical document — preserved as a development record. Its implementation and deployment status reflect the date it was written and must not be treated as the current system specification.

**Exact cause:** the local API on port 8000 was running an older in-memory application. Its listener was PID 21172, started 16 November at 22:40:39 from this repository with `python -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000`. Process metadata confirmed `--reload` was absent. The operations router/main registration was saved at 00:22:37 on 17 November, after the server started.

The running OpenAPI document contained all four existing Groq usage endpoints but neither operations endpoint. Both `GET /api/admin/operations` and `POST /api/admin/operations/check` returned 404. A fresh import from `E:\Projects\ReasearchLens\src\api\main.py` included both routes. This establishes a stale process, rather than an authorization or migration problem.

## Source and prefix

- `src/api/routers/operations.py`: router prefix `/admin/operations`; GET decorator `''` calls `operations_snapshot`; POST decorator `/check` calls `check_operations`.
- `src/api/main.py:create_app`: imports the operations router and includes it under `/api`.
- `frontend/src/components/AdminOperations.tsx`: requests `/api/admin/operations` and `/api/admin/operations/check`, exactly matching the registered paths. No duplicate `/api` prefix or route spelling fix was needed.
- Backend ADMIN authorization is already attached to the router and handlers. It remains unchanged.

During anonymous diagnostics, the source/live canonical account route was `/api/me` (401 without a token); `/api/auth/me` returned 404 during the pre-restart probe. The reported authenticated `/api/auth/me` 200 could not be reproduced by that probe. No authentication alias or authorization change was introduced; the operations failure is independently established by the live route inventory and stale process metadata.

## Minimal changes and recovery

1. Restarted only the verified stale local API process with its existing host/port/options. Windows initially denied stopping it inside the sandbox; a narrowly scoped escalation succeeded. The new listener is PID 21008. No worker, role, policy or migration was changed.
2. Scoped 404 handling to AdminOperations: **“Health and diagnostics are unavailable on this backend. Restart or update the API, then try again.”** The old text came from `userError`, whose global 404 mapping assumes a missing paper/resource and overrides its supplied fallback. That shared mapping and other frontend behavior remain intact.
3. Added regression tests for factory and exported Uvicorn app route/method registration, exported-app 401 reachability, and the panel's GET/POST 404 error display. Existing ADMIN 200/USER 403 tests remain. The focused frontend test also received a complete synthetic `window.location` so it can run independently of test import order.

Changed files in this fix: `frontend/src/components/AdminOperations.tsx`, `frontend/tests/product_ui.test.mjs`, `tests/test_admin_operations.py`, `PROGRESS.md`, and this report. Backend routing source required no change.

## Results

| Check | Result |
|---|---|
| Live `/api/health` after restart | 200 |
| Live GET `/api/admin/operations`, no token | 401, previously 404 |
| Live POST `/api/admin/operations/check`, no token | 401, previously 404 |
| Live OpenAPI after restart | Correct GET/POST routes present |
| `python -m unittest tests.test_admin_operations` | 15 passed, including simulated ADMIN 200 and USER 403 |
| Focused `product_ui.test.mjs` | 12 passed |
| Complete single-process frontend tests | 88 passed, no failures/skips |
| Production build (`--configLoader native`, includes TypeScript) | Passed; existing bundle-size warning |
| `git diff --check` | Passed; informational LF/CRLF notices |

No authenticated live external health probe was executed and no provider health claim is made. Refresh the existing dashboard so its GET uses the restarted API. Any subsequent dependency/queue error is separate from the resolved route registration failure.

For future local source changes, stop the API in its owning terminal and restart from the repository root:

```powershell
.\.venv-new\Scripts\python.exe -m uvicorn src.api.main:app --host 127.0.0.1 --port 8000
```

For development only, adding `--reload` avoids keeping an old route table after edits. Production must retain its normal non-reloading startup. Do not change migrations or roles to fix a missing HTTP route.
