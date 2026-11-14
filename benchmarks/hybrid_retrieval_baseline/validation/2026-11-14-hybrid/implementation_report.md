# Hybrid retrieval implementation and validation

Completed: 2026-11-14T09:39:11.816139+00:00.

Production search, grounded synthesis, multipart question processing, shared service single/batch calls and draft evaluation now use the same HybridRetriever. SemanticRetriever remains the dense-only primitive. The dense scorer was exposed for validated query-vector scoring without changing the cosine formula, vector checks, section adjustments or ordinary dense ranking. The frozen dense rerun reproduces the original identities and scores.

BM25 is independent Python code with a request-local inverted index, k1=1.2, b=0.75 and positive-smoothed IDF. N/df/avgdl refer only to chunks in the selected validated revision. Lexical lengths use technical_nfkc_casefold_v1, not approximate token_count. NFKC/casefold/dash normalization preserves whole technical identifiers, digits and Greek characters; there is no stemming or stop-word removal. Repeated query terms contribute once. The index is built once per request/batch and reused across explicit question parts.

RRF uses one-based ranks with default k=20, internally configurable to 10/20/60. Dense and BM25 contribute up to 40 candidates each; their union is bounded at 80, identified by (revision_id, chunk_id). Exact-content deduplication follows fusion. Conflicting identity, text, provenance, metadata or cosine abort. Final API K remains 1?20. Dense section adjustments are applied only before dense ranking, never again after fusion.

Every candidate retains its real raw cosine, dense adjusted score, BM25 score and RRF score separately. Ranking scores are not calibrated confidence. The original positive-raw-cosine and quarantine synthesis gate, evidence validation and citation/provenance checks remain in place. No ingestion, parsing, chunking, embedding provider, database schema/migrations, authentication/RLS, storage configuration or deployment changes were made.

Only BM25OperationalError with a bounded category or sparse-stage MemoryError permits dense fallback. A sparse failure switches the entire multipart batch to original dense-only results. Authentication, revision/chunk integrity, dense embedding/scoring failure and deadline exhaustion abort. Transport/CPU work respects the existing parent operation budget, and sparse loops check deadlines. No exception bodies, document text, credentials or storage paths are copied into diagnostics.

Diagnostics report mode, tokenizer/parameters/RRF k, dense/sparse/union/final counts, build/scoring/dense/fusion time, degraded state and safe category. Search exposes retrieval_diagnostics; synthesis carries evidence_diagnostics.retrieval through prompt budgeting; draft retrieval returns per-query diagnostics. Multipart aggregate build time is counted once; dense per-part timing amortizes shared batch preparation. The frontend validates diagnostics and explicitly displays semantic-only fallback, alongside existing partial/insufficient evidence notices. Historical list-only adapters retain compatibility.

## Benchmark comparison

All 36 questions, labels, six revisions, 307 chunks, and actual cached Jina query vectors are unchanged. Labels remain provisional and automatically generated, not independently human-verified. All original benchmark file hashes and the final comparison hashes/source fingerprints passed verification. No provider or production database calls were made.

| Retriever | Recall@5 | Recall@10 | Recall@20 | MRR@20 | Precision@5 | nDCG@5 | nDCG@10 | nDCG@20 | Mean ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| original_dense | 0.9861 | 0.9861 | 1.0000 | 0.8528 | 0.2167 | 0.8830 | 0.8830 | 0.8851 | 4.9413 | 8.8089 |
| dense | 0.9861 | 0.9861 | 1.0000 | 0.8528 | 0.2167 | 0.8830 | 0.8830 | 0.8851 | 6.6715 | 12.2506 |
| bm25 | 0.9861 | 1.0000 | 1.0000 | 0.9190 | 0.2167 | 0.9337 | 0.9364 | 0.9364 | 6.1340 | 14.4752 |
| hybrid_k10 | 0.9861 | 1.0000 | 1.0000 | 0.9352 | 0.2167 | 0.9469 | 0.9493 | 0.9493 | 13.5229 | 27.2829 |
| hybrid_k20 | 0.9861 | 1.0000 | 1.0000 | 0.9398 | 0.2167 | 0.9505 | 0.9529 | 0.9529 | 14.3777 | 30.5127 |
| hybrid_k60 | 0.9861 | 1.0000 | 1.0000 | 0.9398 | 0.2167 | 0.9505 | 0.9529 | 0.9529 | 13.5753 | 27.7311 |

Hit Rate@5/10/20 is 1.0 for every approach. Default k=20 improves nDCG@5 for Q04, Q08, Q12, Q16, Q18, Q20, Q22 and Q34; none decline. RRF k=20 and k=60 tie on aggregate quality here. Recall@5 and Precision@5 do not improve. Incomplete labels and the small, source-derived corpus limit the conclusion to this provisional ranking evaluation.

| Stage, default k=20 | Mean ms | p95 ms |
|---|---:|---:|
| bm25_build_ms | 6.616 | 15.195 |
| bm25_scoring_ms | 0.151 | 0.287 |
| fusion_ms | 0.283 | 0.438 |

Latency is a sequential local pass, including request-local sparse-index build and normal ranking validation. It excludes database, API/auth and embedding-network latency. BM25-only excludes an untimed dense pass used solely to annotate its artifacts with actual cosine. The measured hybrid overhead against the same-run dense control is about 7.71 ms on average. Quality and latency at the 5,000-chunk limit were not benchmarked.

## Validation

- Focused BM25/RRF/integration: 28 tests passed.
- Full backend: 422 tests run, 1 skipped, final status OK.
- Frozen benchmark correctness/integrity: 7 tests passed.
- Frontend: 45 tests passed; TypeScript/Vite build passed with a bundle-size advisory.
- Initial sandboxed backend run hit Windows temporary-directory access restrictions; approved unsandboxed validation completed. One historical adapter compatibility failure found in the broader run was corrected without changing existing test assertions.
- Final diff check passed; protected pipeline/provider/database/authentication files and all original baseline artifacts are unchanged. No commit, push or deployment.

## Rerun

```powershell
.venv/Scripts/python.exe -B -m unittest tests.test_bm25 tests.test_hybrid_retrieval
.venv/Scripts/python.exe -B -m unittest discover tests
.venv/Scripts/python.exe -B -m unittest discover -s benchmarks/hybrid_retrieval_baseline -p test_*.py
npm --prefix frontend test
npm --prefix frontend run build
.venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/compare_retrievers.py
```

Each comparison creates a new immutable timestamped comparisons directory. Original input/results are verified before/after; generated labels, embeddings and baseline results are never replaced. Full ranked results, all metrics, stage timings, source/config fingerprints and artifact manifests are in the final comparison directory.

## Files changed

- ARCHITECTURE.md
- frontend/src/api/client.ts
- frontend/src/api/responseValidation.ts
- frontend/src/components/workspace/AnswerOutcomeNotice.tsx
- frontend/src/components/workspace/AskAnswerView.tsx
- frontend/tests/guardrails.test.mjs
- src/api/routers/evaluation.py
- src/api/routers/retrieval.py
- src/api/schemas.py
- src/evidence.py
- src/models.py
- src/retrieval.py

## Files created

- benchmarks/hybrid_retrieval_baseline/HYBRID_COMPARISON.md
- benchmarks/hybrid_retrieval_baseline/compare_retrievers.py
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/artifact_manifest.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/bm25_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/bm25_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/comparison.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/dense_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/dense_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/execution.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/hybrid_k10_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/hybrid_k10_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/hybrid_k20_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/hybrid_k20_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/hybrid_k60_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/hybrid_k60_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T092313.810695Z/report.md
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/artifact_manifest.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/bm25_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/bm25_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/comparison.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/dense_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/dense_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/execution.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/hybrid_k10_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/hybrid_k10_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/hybrid_k20_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/hybrid_k20_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/hybrid_k60_metrics.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/hybrid_k60_ranked_results.json
- benchmarks/hybrid_retrieval_baseline/comparisons/2026-11-14T093328.441228Z/report.md
- benchmarks/hybrid_retrieval_baseline/validation/2026-11-14-hybrid/backend_tests.txt
- benchmarks/hybrid_retrieval_baseline/validation/2026-11-14-hybrid/backend_tests_final.txt
- benchmarks/hybrid_retrieval_baseline/validation/2026-11-14-hybrid/backend_tests_unsandboxed.txt
- src/bm25.py
- src/hybrid_retrieval.py
- tests/test_bm25.py
- tests/test_hybrid_retrieval.py
- benchmarks/hybrid_retrieval_baseline/validation/2026-11-14-hybrid/verification.json
- benchmarks/hybrid_retrieval_baseline/validation/2026-11-14-hybrid/implementation_report.md
