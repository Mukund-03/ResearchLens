# Private beta implementation result — 2026-11-16

> Historical document — preserved as a development record. Its implementation and deployment status reflect the date it was written and must not be treated as the current system specification.

Confirmed implementation gaps were fixed; hosted deployment readiness is **conditional on the remaining runtime acceptance below**. Existing Phase 1–3 reports, hybrid implementation and figure measurements were used as evidence, not reimplemented. The original survey was not present in the repository/local project files inspected; the prior reports preserve its guardrail references. Initial Git status was clean. No reset, clean, commit, push, deployment, production migration, benchmark replacement or paid service occurred.

## Fixed blockers and acceptance gaps

| Gap | Concrete change |
|---|---|
| Long Retry-After became an early retry | Jina/Groq HTTP status handling retains the actual upstream minimum wait. A wait outside the total deadline fails without another request; the existing retry cap is unchanged. |
| Uncited factual output accepted | Nonrefusal generation requires evidence citations; an uncited refusal is replaced with canonical server text to prevent mixed factual/refusal output bypass. Frontend rejects uncited answered/partial contracts. Existing positive raw-cosine and quarantine gates remain unchanged. |
| Same-document revision/owner retained stale answer state | Answer component now remounts by owner/document/revision. Existing late-response IDs, request clearing, cache isolation and figure concurrency remain. |
| Fractional/string/boolean pages could be coerced into page 1 | Source provenance keeps invalid/unknown page values invalid; page-map keys must be positive integers; no-page extraction no longer defaults its count to 1. Existing extraction acceptance still rejects partial/failed/empty documents and preserves warnings/errors. |
| Source-PDF downloads did not validate registered content | Owner-authorized, deletion-locked reads check exact size and SHA-256 before returning bytes. No RLS/storage policy changed. |
| Production accepted development credential/TLS/CORS paths | Explicit production mode disables dotenv discovery in all provider/API loaders, requires verified database TLS and explicit HTTPS origins, validates required config before startup and hides schema endpoints. Public build config rejects bundled server secrets. |
| Cleanup could leave initialized clients/pools open | API lifespan uses finally cleanup; worker startup/loop closes resources even on staging failure. Docker init and explicit stop grace periods are prepared. |
| Operational errors could log raw PDF/error/request content | Parser/export logs retain classes rather than raw exception text/filenames. Q&A frontend logs only safe status categories instead of Axios request objects. Preserved extraction diagnostics remain in normalized owner-scoped document data. |
| Worker image had no provisioned models | New worker target loads exactly the existing Docling pipeline at image-build time, packages the public offline cache and checksum manifest, and avoids the empty-volume mask. Target build itself remains unverified here. |

Citation placement is retained as plain text with server-resolved references. Citation presence and valid IDs still do not prove every scientific assertion is entailed; the semantic experiment addresses that separately without mandatory query verification. No evidence threshold, calibrated confidence claim or aggressive extraction threshold was added.

## Files changed

- Runtime/configuration: `src/cloud/settings.py`, `src/api/main.py`, `src/api/state.py`, `src/cloud/worker.py`, `src/cloud/repository.py`, `src/embeddings.py`, `src/provider_policy.py`, `src/generation.py`, `src/extractor.py`, `src/parser.py`.
- Frontend: `frontend/src/api/responseValidation.ts`, `frontend/src/components/workspace/AskAnswerView.tsx`, `frontend/vite.config.ts`, `frontend/config/environment.ts`, `frontend/.env.example`, `frontend/vercel.json`.
- Packaging/configuration: `Dockerfile`, `.dockerignore`, `compose.yaml`, `.env.example`, `src/cloud/provision_models.py`, `deployment/api.env.example`, `deployment/worker.env.example`.
- Regression/acceptance tooling: `tests/test_deployment.py`, `tests/test_parser_isolation_runtime.py`, `tests/test_semantic_verification.py`, `frontend/tests/guardrails.test.mjs`, `frontend/tests/deployment.test.mjs`, `benchmarks/deployment_validation/run_papers.py`.
- Optional Phase 4: `src/semantic_verification.py`, `benchmarks/semantic_verification/dataset.json`, `run_experiment.py`, `README.md`, `REVIEW.md`.
- Documentation: `DEPLOYMENT.md`, this file, `PROGRESS.md`, `ARCHITECTURE.md`.

No existing migration, RLS policy, figure queue/cache implementation, BM25/RRF/dense retriever, original dense baseline or 36-question benchmark artifact changed. Dependency manifests are unchanged. New testing/model-provisioning code uses existing libraries and Python's standard library.

## Tests executed and exact evidence boundaries

| Check | Result in this session |
|---|---|
| Initial complete backend `.venv/Scripts/python.exe -B -m unittest discover tests` | **434 run, OK, one Linux-only skip**, 56.175s, after authorized native/temp access. Includes actual Windows memory/CPU, timeout/crash/supervisor-death, offline Docling, authentication/ownership, disposable SQL races/RLS, providers, SSE and figure tests. This run preceded the implementation changes. |
| Focused production/semantic/generation tests after initial fixes | **38 passed**, 1.099s. Includes source-download integrity, production startup/schema/Auth/CORS/TLS, shutdown and original page-coercion fix. |
| Final provider, semantic and database tests | **47 passed**, 0.319s: `tests.test_semantic_verification`, `tests.test_generation`, `tests.test_embeddings`, `tests.test_cloud_database`. Mock provider transport/usage does not establish live accuracy. |
| Six final selected production/deadline/refusal/shutdown regressions | **6 passed**. Tests production no-dotenv, TLS/CORS/provider-key denial, absolute worker paths, no early Retry-After, uncited output and mixed-refusal sanitization, and cleanup failure handling. |
| Full frontend tests | Initial **63 passed**; after citation fix **64 passed**; final **67 passed** including identity remount/public config. Final ran all files with `node --test --test-isolation=none frontend/tests/*.test.mjs` because the sandbox later rejected child spawning. Standard `npm test` was attempted; its later subprocess EPERM is an environment failure. |
| Lint / explicit TypeScript / production frontend build | Lint exit 0, **30 warnings**, zero errors. Both app/node no-emit checks passed; final build passed. Existing large-bundle advisory remains. |
| Frozen hybrid benchmark integrity | **7 passed twice**, final 1.448s. Questions, relevance labels, cached vectors and original dense artifacts unchanged. |
| Semantic dataset default runner | **24 cases validated, zero provider requests**. SHA-256 `9b45b57599e6ef2fc34333c3921235815862b4e08894bb4ff6f9b25c6113fcc1`. |
| Syntax/configuration/final diff | **98 Python files** parsed with AST; Vercel/dataset JSON and Compose YAML parsed; `git diff --check` passed. Protected benchmark/migration/dependency paths have no diff. This does not replace a Docker build. |
| Final complete backend/native parser rerun | **Blocked**, not passed: Windows sandbox temp errors, then import-time WinError 1392 on `.venv/Lib/site-packages/torch/include/ATen/ops/slow_conv_dilated2d_native.h`. No application test assertion ran in the final import-blocked attempt. Do not treat initial 434 as final changed-tree certification. |
| New Docker/Linux isolation test target | **Not run**: Docker absent and WSL not installed. New real-process regressions are prepared, not claimed as executed. |
| Fresh real-paper parse/checkpoint validation | **Not run** due native/approval/runtime limitations. Prior real Sensors/mental-health parses and 40-figure evidence are retained; no new READY claim. Exact repeat commands and script are prepared. |
| Fresh hosted Supabase probe / provider experiment | **Not executed**: automatic approval review failed with an Azure resource mismatch. User requested operator commands. No new hosted/live-provider result is claimed. |

Logs reside in `.cache/deployment-*`; that directory is ignored and contains environment-failed attempts as well as passed runs. Initial full run is `deployment-backend-tests-authorized.txt`, focused result `deployment-unit-tests.txt`, independent final result `deployment-final-provider-tests.txt`, and frozen integrity `deployment-benchmark-final.txt`. Successful final frontend output is saved in `deployment-frontend-final.txt` (67 passed); the earlier redirected frontend log records sandbox spawning failure, not the final passing run.

## Phase 4 results and decision

Implemented an offline Groq experiment with 24 hand-authored controlled cases, six categories and six examples of each supported/partial/contradicted/unsupported label. Every label has a source-inspected rationale; **human sign-off is pending**, so it is not described as a manually human-reviewed gold dataset. Only actually cited evidence reaches the verifier; unrelated uncited evidence cannot rescue a claim. Verdict schema, truncation, missing/malformed usage and citation bindings fail explicitly.

The runner measures false acceptance, false rejection, full support classification/confusion matrix, additional mean/p95 latency, provider tokens and optional USD estimates using operator-supplied current prices. Failures count as withholding/incorrect classification, not dropped observations. The fixture tests establish metric arithmetic and transport/acceptance behavior only. **Live semantic accuracy, false acceptance/rejection, latency and monetary cost are unmeasured; actual provider calls/cost here were zero.** There is no invented experiment outcome.

Decision: retain the current production answer pipeline. No evidence demonstrates a reliable gain sufficient to introduce selective synchronous verification. Human review/live runs, followed by actual generated claim/citation cases, are safe to defer without blocking the private beta. Exact commands and review rubric are under `benchmarks/semantic_verification/`.

## Remaining work, classified

| Classification | Work |
|---|---|
| **Deployment blocker** | Run final changed-tree backend/native/real-paper checks in a clean Linux runtime; pass the Docker isolation target on actual API/worker kernels. No Linux or final full-suite acceptance was established here. |
| **Deployment blocker** | Select a worker host and verify CPU/memory/PID, native filesystem/network confinement, bounded temp storage and cleanup. Verify Render's **API admission child** independently. Compose policies do not automatically apply to Render or Modal; unsupported restrictions need the prepared operator-controlled Linux Docker alternative. Do not add paid services or weaken limits. |
| **Deployment blocker** | Reconcile current hosted Phase 2/3 migration status with an operator; verify restricted-role TLS and real Auth/owner/private Storage/admin/evaluation acceptance. Any required production migration still needs separate explicit approval. |
| **Recommended before deployment** | Delivered Auth callback/recovery/refresh smoke tests, actual browser progressive figure loading, one hosted concurrent-ingestion/restart and source-inspected grounded-answer smoke run using disposable authorized data. These complete the corresponding hosted acceptance blocker rather than require a new architecture project. |
| **Recommended before deployment** | Verify host DNS deadlines, budget headroom, log retention and stop grace periods; repair/recreate the development venv separately before relying on local full-suite results. Existing lint/bundle warnings can be triaged without unrelated refactoring. |
| **Safe to defer** | Human-reviewed expanded retrieval/claim-support benchmarks, calibration, semantic verification rollout, broad formula/table enhancement and unrelated UI/lint/bundle optimization. Keep one API instance and the existing worker/provider shares. |

## Production configuration and exact next steps

`DEPLOYMENT.md` contains the complete commands and concrete host settings: build `api`, `worker`, `isolation-tests` targets; run the confined Linux tests; run all backend/frontend/integrity checks; run existing `src.cloud.check --live`; reconcile migrations without applying them; perform A/B/admin/Storage/browser smoke tests; configure Vercel root `frontend`, public variables and SPA redirects; configure Render Docker, `$PORT`, one instance and `/api/ready`; start the same PostgreSQL worker with its separate restricted secrets and host limits.

The implementation is prepared for review. Deployment remains conditional on those finite runtime/hosted checks. No additional broad audit or roadmap reimplementation is needed.
