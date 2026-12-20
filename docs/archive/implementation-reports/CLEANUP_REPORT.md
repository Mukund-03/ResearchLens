# Repository cleanup verification — 2026-11-13

> Historical document — preserved as a development record. Its implementation and deployment status reflect the date it was written and must not be treated as the current system specification.

The earliest Python UI and retired embedding integration have been removed from the active ResearchLens application. Jina `jina-embeddings-v5-text-small` at 1024 dimensions is the sole embedding provider. The frontend source and rebuilt production assets contain no retired runtime/provider names or companion links.

The working tree was clean at the initial inspection. This cleanup leaves all work unstaged and performs no commit, push, deployment, database migration, paid API call or hybrid retrieval implementation.

## Deleted project files

| File | Reason |
|---|---|
| `app.py` | Obsolete Python UI entry point; shared processing is in `src/`. |
| `src/ui/__init__.py` | Obsolete UI package. |
| `src/ui/components.py` | Prototype-only rendering, session widgets and UI integration. |
| `src/ui/styles.py` | Prototype-only styling. |
| `frontend/src/pages/WorkspacePlaceholder.tsx` | Unused roadmap/companion-link page; the routed application uses `WorkspacePage`. |

The old app/UI bytecode and 17 stale project module/test bytecode files were also removed. The unused UI package directory is gone. Existing shared source, PDFs, figures, datasets and vector records are retained.

## Modified project files

| Area | Files |
|---|---|
| Backend | `src/embeddings.py`, `src/api/state.py`, `src/api/schemas.py`, `src/api/routers/system.py`, `src/parser.py`, `src/models.py` |
| Frontend | `frontend/index.html`, `frontend/src/api/client.ts`, `frontend/src/components/Navbar.tsx` |
| Tests | `tests/test_api.py`, `tests/test_embeddings.py`, `tests/test_generation.py`, `tests/test_evaluation.py`, `tests/test_retrieval.py`, `tests/test_retrieval_evaluation.py`, `tests/test_storage.py` |
| Research tooling/data | `scratch/run_evaluation_pipeline.py`, `scratch/evaluation_after_chunking_fix.csv` |
| Documentation | `AGENTS.md`, `README.md`, `ARCHITECTURE.md`, `PROJECT.md`, `DECISIONS.md`, `PROGRESS.md`, `PHASE2_REPORT.md`, `SUPABASE_MIGRATION_PLAN.md`, `frontend/README.md` |

There are **27 modified tracked files**, **five deleted tracked files**, and two new Markdown files: `scratch/README.md` and this report. The ignored local `.env` also changed as described below.

## Dependency and configuration cleanup

- Uninstalled the obsolete UI runtime **1.66.0** and retired embedding SDK **0.5.0** from the project virtual environment. Both packages are absent according to import-spec checks. Shared/transitive dependencies remain intact.
- Dependency manifests were already clean. `requirements.txt`, `frontend/package.json` and `frontend/package-lock.json` are unchanged; no dependency was added.
- Removed the retired embedding adapter, SDK/error imports, exclusive oversized-text splitting helper and unused imports.
- Removed the three retired embedding status aliases from the backend schema/response and frontend type. The current generic embedding fields, Jina fields and Groq fields remain; both configured and unconfigured status responses were checked through HTTP.
- Removed the unused provider-selection display branch and obsolete companion links/page. Updated the frontend HTML description to Jina.
- Removed three lines from the ignored root `.env`: the retired key assignment and its two setup comments. Other environment values were preserved and no secret values were printed.
- `.env.example` and `frontend/.env.example` already describe supported configuration; no retired provider variable remains in the active environment/configuration files.
- Removed retired limiter defaults and unused retry options. Generic defaults now match Jina's existing 100 RPM / 100,000 TPM, 30,000 batch tokens, 1,000 inputs and 2,000-token safety margin. Current worker and query allocations are unchanged.
- `Dockerfile`, `compose.yaml`, SQL migrations and other deployment configuration contained no obsolete application/provider integration and are unchanged.

## Documentation and historical data

README and architecture documentation now describe React/FastAPI, Docling, Jina, Groq, Supabase PostgreSQL + pgvector, private Storage, native Auth/RLS and the durable ingestion worker. The frontend README now documents the actual application and its checks. Decision records and the earlier migration proposal explicitly distinguish historical local milestones from current runtime support.

Historical milestones were retained and obsolete launch/provider instructions were removed. The checked-in evaluation CSV keeps **all 20 original rows**, questions, passages, provenance, labels and scores. Its model label is now `retired-baseline`, so it does not claim to measure current Jina retrieval. The scratch evaluation script uses Jina and was not executed.

## Verification results

| Check | Result |
|---|---|
| Full backend `unittest discover tests` | Attempted twice; native dependency crash before tests ran. See limitation below. |
| Core backend tests | **76 passed**: embeddings, vector storage, retrieval, retrieval evaluation, evaluation, models and chunking. |
| Additional backend tests | **42 passed**: generation, cloud settings, cloud checks and cloud database. Provider/database operations were mocked. |
| Current system-status contract | **Two HTTP smoke cases passed**, with configured/missing keys and no secret exposure. |
| `npm --prefix frontend test` | **43 passed**, zero failures. |
| `npm --prefix frontend run lint` | Exit **0**, **30 existing warnings**. |
| Explicit TypeScript `tsc -b` | Exit **0**. |
| `npm --prefix frontend run build` | Exit **0**; existing bundle-size warning. Initial sandbox native-loader restriction was resolved by running the build outside the sandbox. |
| `git diff --check` | Passed. |
| Python syntax | **79 files passed**. |
| Preservation hashes | **171 protected files unchanged**. |
| Jina implementation | Complete client source matches the pre-cleanup source; model, dimensions, endpoint, tasks, normalization, validation, batching and retries are unchanged. |
| Provider construction | Jina is the only concrete embedding implementation; the existing factory logic is unchanged. Missing credentials and mocked upstream failures raise controlled errors. |
| Active reference searches | **Zero** retired runtime/provider identifiers in active source, tests, configuration, environment examples or documentation. |
| Frontend source and production assets | **Zero** retired runtime/provider identifiers or old companion URLs. |

Backend runs set Hugging Face and Transformers offline mode. Jina and Groq requests were mocked. No paid provider calls were made.

The full backend command cannot currently complete because installed **PyTorch 2.14.1** crashes with a Windows native access violation while loading DLLs in `torch/__init__.py::_load_dll_libraries`. The full runner exits with `0xC0000409`. A standalone PyTorch import reproduces this before any ResearchLens module is loaded. Docling/PyTorch dependencies were preserved; this cleanup does **not** claim a passing full backend suite or fresh native-parser/API runtime acceptance on this machine.

The supported React frontend is verified by its tests, TypeScript checks and production build. Backend preservation is supported by the passing isolated tests, status contract checks and source/hash comparisons. Fresh full React/FastAPI runtime confirmation remains limited by the native dependency failure.

## Preserved remaining search matches

The complete working-tree search was also run with hidden/ignored artifacts included. **22 ignored historical files** retain matches:

| Category | Files | Explanation |
|---|---:|---|
| Historical vector records | 8 | Format `1.0`, with one match each in `metadata.model`. The current validated reader requires format `2.0` and current configuration; these records cannot authorize a current Jina index. |
| Local evaluation records | 2 | Historical `runs[].retrieval_config` and `runs[].records[].retrieval_config` values: 48 matches in the main file and six in its backup. Original scores/provenance are preserved. |
| Prior verification logs | 11 | Old test names/import diagnostics. These are historical outputs. |
| Generated pytest node-ID cache | 1 | Fifteen old test identifiers. The supported suite uses `unittest`; the cache is outside active tests/configuration. |

Historical vector records:

```text
.cache/embeddings/IJRTI2304061.pdf_c03575b635b51b4a.json
.cache/embeddings/IRJET-V6I1338.pdf_f7a445f3b90cf71c.json
.cache/embeddings/quantum_paper.pdf_1a0f5c96bc2adfb3.json
.cache/embeddings/ReasearchPaper2doc.pdf_034dc1bfa232be75.json
.cache/embeddings/ReasearchPaper2doc.pdf_3f21174962f00b04.json
.cache/embeddings/ReasearchPaper2doc.pdf_7cd11a524acf9ac9.json
.cache/embeddings/Research_Paper_On_Artificial_Intelligence_And_Its.pdf_0b804a3b64907a4b.json
.cache/embeddings/Two-StageEncryptionforStrengtheningDataSecurity.pdf_a8cfb8ccaa757c56.json
```

Other preserved historical artifacts:

```text
data/evaluation/evaluations.json
data/evaluation/evaluations_backup.json
.cache/phase2-baseline.txt
.cache/phase2-tests.txt
.cache/phase3-baseline.txt
.cache/phase3-completion-backend.txt
.cache/phase3-focused.txt
.cache/phase3-regression.txt
.cache/phase3-resume-baseline.txt
.cache/phase3-tests.txt
.cache/position-fix-backend-tests-escalated.log
.cache/position-fix-backend-tests.log
.cache/supabase-assessment-tests.log
.pytest_cache/v/cache/nodeids
```

The supported cloud application never restores these local research records. Their presence does not supply an embedding client, provider-selection setting or fallback.

Installed third-party source also contains generic upstream SDK examples and unrelated keyword matches. The reviewed files are:

```text
.venv/Lib/site-packages/huggingface_hub/constants.py
.venv/Lib/site-packages/huggingface_hub/fastai_utils.py
.venv/Lib/site-packages/huggingface_hub/hf_api.py
.venv/Lib/site-packages/huggingface_hub/repocard_data.py
.venv/Lib/site-packages/faker/providers/lorem/fr_FR/__init__.py
.venv/Lib/site-packages/faker/providers/job/fr_FR/__init__.py
.venv/Lib/site-packages/faker/providers/job/fr_CH/__init__.py
.venv/Lib/site-packages/pydeck/bindings/map_styles.py
.venv/Lib/site-packages/scipy/spatial/transform/_rigid_transform.py
```

These matches are generic Hugging Face Spaces examples, French travel vocabulary/job titles, a mapping-style URL and a brain-imaging documentation link. Shared upstream packages are retained; the retired embedding SDK and obsolete UI runtime themselves are absent. Installed dependencies, generated artifacts and Git history are excluded from the active-project result; no Git history was rewritten.

## Architecture preservation

Jina `jina-embeddings-v5-text-small` remains the sole embedding provider at **1024 dimensions**. Its request code is identical to the pre-cleanup implementation. The worker retains **75 RPM / 75,000 TPM** and API queries retain **25 RPM / 25,000 TPM**, with their existing batch settings.

The protected-file comparison includes `src/cloud/`, Supabase migrations/email templates, retrieval, generation, chunking, extraction, vector integrity, provider policy, Auth/API execution and deployment/dependency manifests, together with original local research data/vector records. Parser and domain-model executable ASTs are also unchanged. Durable jobs, leases, immutable revisions, ownership/RLS, private Storage, pgvector and Phase 1–3 RAG guardrails were preserved.
