# ResearchLens RAG Guardrails Phase 3 — 2026-11-13

> Historical document — preserved as a development record. Its implementation and deployment status reflect the date it was written and must not be treated as the current system specification.

Completed the remaining repository implementation and verification for G08, G09, G14–G19, G28 and G29. This audit uses the task-supplied requirements and current working tree. Existing uncommitted changes were preserved. Structural protections are implemented; calibrated evidence sufficiency and held-out retrieval-quality acceptance remain unestablished.

## Audit

| Guardrail | Current implementation and assessment |
|---|---|
| G08 — Suppression and coverage | [chunker.py](../../../src/chunker.py) preserves ambiguous repeated body text, definitions, formulas and captions. Parser-classified margins and narrow publisher signatures have recorded exclusion reasons. Eligible-element/character coverage and high-suppression diagnostics are retained; empty evidence cannot be indexed. |
| G09 — Split context | Integer configuration and emitted character budgets are enforced. Split Markdown tables repeat headers/captions/units with row ranges and all source pages. Text pieces retain normalized source ranges and bounded qualifying context with its own source range. Unsafe oversized formulas/tables fail indexing. |
| G14 — Sufficiency | [evidence.py](../../../src/evidence.py) rejects invalid scores and withholds empty, quarantined or nonpositive-raw-similarity evidence before Groq. Available safe passages remain diagnostic evidence. Positive similarity remains **uncalibrated**, with support explicitly `not_judged`; section-adjusted scores are not confidence. |
| G15 — Diversity | [retrieval.py](../../../src/retrieval.py) refills ranked results after exact ID/content deduplication. Representative provenance, duplicate chunk IDs and multipart associations are retained. Scientific differences in numbers, units, conditions and qualifications survive. Held-out benefit remains unmeasured. |
| G16 — Multipart coverage | Explicit numbered/bulleted lists and top-level separated questions receive fresh batched Jina retrieval, bounded to four parts and one total evidence budget. Formulas and quoted questions stay intact. Missing/budget-excluded parts are recorded and partial answers carry an explicit notice. Free-form decomposition remains conservative. |
| G17 — Conflicts | Narrow identical-condition/unit/text templates flag differing measurements. Competing passages form one context-budget unit. Answered/partial outputs must cite each retained competing passage; total refusals retain diagnostics without that claim-citation requirement. These checks do not determine scientific contradiction or semantic support. |
| G18 — Prompt boundary | Server-created JSON records contain immutable evidence/citation IDs and escaped document fields. Current-index evidence validation and system/user separation remain enforced; quarantine annotations are respected. Serialization tests establish structure, not measured injection resistance. |
| G19 — Budgets | Complete serialized system/user content uses a conservative UTF-8-byte token upper bound, message reserve and explicit output allowance. Whole passages or competing groups are removed while preserving part coverage where possible. Context exhaustion is identified in answer text and UI; evidence is never sliced to fit. |
| G28 — Evaluation | [evaluation_metrics.py](../../../src/evaluation_metrics.py) excludes malformed runs, ranks, labels and revision bindings. Precision/direct precision use fully judged returned prefixes; MRR requires complete runs. Coverage and eligible counts are reported. Candidate-set nDCG is distinguished from corpus metrics. [benchmark.py](../../../src/benchmark.py) validates versioned human qrels and paired saved-result comparisons; it calls no providers. |
| G29 — Import/export | [downloads.py](../../../src/downloads.py) bounds/sanitizes basenames and emits encoded download headers. CSV imports enforce 1 MB, 5,000 rows, 32,000 characters/field, UTF-8, valid labels and existing record references. Label synchronization is atomic. Default spreadsheet-safe export and explicit canonical export preserve separate sink/round-trip semantics. |

Legacy ready revisions and building checkpoints retain their original chunk policy through `chunker_for_revision()`. The checkpoint regression verifies reuse of valid vectors without reparsing or re-embedding them. G08/G09 improvements apply to the new policy; historical indexes are not rewritten.

## Changes finalized in this continuation

- Classified refusals before conflict enforcement and rejected inconsistent frontend outcome/insufficiency flags. Partial refusals still undergo conflict-citation checks.
- Validated chunk/context budget types, reserved the local-context separator, enforced emitted size, and recorded neighboring source spans.
- Protected formula delimiters and quoted questions during multipart parsing; added explicit bullet-list handling.
- Budgeted competing measurements together and replaced misleading missing-information wording with an explicit context-budget explanation.
- Rejected missing/fractional/coerced evaluation ranks, invalid metric labels/revision bindings and unknown label-only CSV records. Strengthened the prepared SQL function's rank, label and identity contract.
- Added focused regressions while preserving the existing legacy-worker checkpoint test.

The forward-only [Phase 3 migration](../../../supabase/migrations/20261112180000_researchlens_phase3_evaluation_integrity.sql) was tested in a disposable local database and **not applied to production**. Ownership, quotas and historical records remain intact.

## Verification

| Check | Final result |
|---|---|
| `.venv/Scripts/python.exe -B -m unittest discover tests` | **378 run: 377 passed, one Linux-only skip; zero failures/errors**, 56.647 seconds |
| Included Phase 3 / PostgreSQL coverage | **48 Phase 3 regressions; 13 disposable PostgreSQL tests** |
| `npm --prefix frontend test` | **43 passed**, zero failures/skips |
| `npm --prefix frontend run lint` | Exit 0; **30 existing warnings**, zero errors |
| TypeScript app and node configs, `--noEmit --incremental false` | Both passed |
| `npm --prefix frontend run build` | Passed; existing bundle-size warning remains |
| Python AST syntax validation | **75 files passed**; no additional Python linter dependency introduced |
| `git diff --check` | Passed |

Backend execution used `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` and an isolated `PYTHONPYCACHEPREFIX`. Real offline Docling conversion and Windows parser tests passed. PostgreSQL fixtures run only on disposable loopback storage; the unavailable pgvector type/norm are substituted, so this does not establish hosted pgvector acceptance. Initial sandbox restrictions on subprocesses/temp fixtures were resolved with authorized test execution.

Backend and lint logs are in `.cache/phase3-completion-backend.txt` and `.cache/phase3-completion-lint.txt`.

## Limitations and scope

- No human-labeled held-out retrieval baseline or measured false-refusal/answerability operating point was established. No similarity threshold was invented or calibrated. Runtime sufficiency remains explicitly uncalibrated.
- Multipart support and free-text refusal classification remain heuristic. Conflict detection is deliberately narrow; citation presence and escaped JSON do not prove claim support or injection resistance. G22/G23 and semantic verification remain outside this work.
- Table row ranges are logical ranges with element/page provenance, not exact per-row bounding boxes. Conservative context estimates can withhold usable evidence; unsupported structures fail closed.
- Production migration/hosted Supabase and pgvector acceptance, Linux isolation and the previously recorded Phase 1/2 hosting prerequisites remain unverified here.

Docling, Jina, Groq, Supabase and pgvector were preserved. No providers, application databases or dependencies were added. No paid provider calls, Phase 4/5 work, commit, push or deployment occurred.
