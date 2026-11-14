# Frozen hybrid retrieval comparison

Run: 2026-11-14T09:23:13.810695+00:00; dataset `researchlens-dense-v1`.

36 unchanged questions; six unchanged revisions; 307 real stored chunks and real frozen Jina query vectors. **All labels remain provisional and automatically generated, not independently human-verified.** No labels or questions were changed. No API calls or database writes occurred.

| Retriever | R@5 | R@10 | R@20 | Hit@5 | Hit@10 | Hit@20 | MRR@20 | P@5 | nDCG@5 | nDCG@10 | nDCG@20 | Mean ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| original_dense | 0.9861 | 0.9861 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.8528 | 0.2167 | 0.8830 | 0.8830 | 0.8851 | 4.9413 | 8.8089 |
| dense | 0.9861 | 0.9861 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.8528 | 0.2167 | 0.8830 | 0.8830 | 0.8851 | 7.2584 | 14.0531 |
| bm25 | 0.9861 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9190 | 0.2167 | 0.9337 | 0.9364 | 0.9364 | 5.9589 | 13.8845 |
| hybrid_k10 | 0.9861 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9352 | 0.2167 | 0.9469 | 0.9493 | 0.9493 | 13.5043 | 27.5075 |
| hybrid_k20 | 0.9861 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9398 | 0.2167 | 0.9505 | 0.9529 | 0.9529 | 14.9908 | 28.6862 |
| hybrid_k60 | 0.9861 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 1.0000 | 0.9398 | 0.2167 | 0.9505 | 0.9529 | 0.9529 | 13.9407 | 29.0306 |

Original dense baseline is included verbatim. The dense rerun must reproduce its ranked passages, scores and metrics; timing can vary. New ranking latency includes corpus-index build for each BM25/hybrid request, normal validations, ranking, fusion and final deduplication, but excludes embedding-network, database/auth/endpoint time.

## Sparse and fusion stage timing

| Retriever | BM25 build mean/p95 ms | BM25 scoring mean/p95 ms | Fusion mean/p95 ms |
|---|---:|---:|---:|
| dense | 0.000 / 0.000 | 0.000 / 0.000 | 0.000 / 0.000 |
| bm25 | 5.669 / 13.438 | 0.133 / 0.234 | 0.000 / 0.000 |
| hybrid_k10 | 5.782 / 13.807 | 0.144 / 0.246 | 0.241 / 0.342 |
| hybrid_k20 | 6.970 / 14.040 | 0.154 / 0.268 | 0.254 / 0.468 |
| hybrid_k60 | 5.977 / 14.630 | 0.154 / 0.260 | 0.251 / 0.374 |

## Category comparison at the top five

| Category | Retriever | Recall@5 | MRR@20 | nDCG@5 |
|---|---|---:|---:|---:|
| exact_terminology | dense | 0.9167 | 0.9167 | 0.9095 |
| exact_terminology | bm25 | 0.9167 | 1.0000 | 0.9710 |
| exact_terminology | hybrid_k10 | 0.9167 | 0.9167 | 0.9095 |
| exact_terminology | hybrid_k20 | 0.9167 | 0.9167 | 0.9095 |
| exact_terminology | hybrid_k60 | 0.9167 | 0.9167 | 0.9095 |
| acronym | dense | 1.0000 | 0.8143 | 0.8597 |
| acronym | bm25 | 1.0000 | 1.0000 | 1.0000 |
| acronym | hybrid_k10 | 1.0000 | 0.9286 | 0.9473 |
| acronym | hybrid_k20 | 1.0000 | 0.9286 | 0.9473 |
| acronym | hybrid_k60 | 1.0000 | 0.9286 | 0.9473 |
| conceptual | dense | 1.0000 | 1.0000 | 1.0000 |
| conceptual | bm25 | 1.0000 | 0.8333 | 0.8707 |
| conceptual | hybrid_k10 | 1.0000 | 1.0000 | 1.0000 |
| conceptual | hybrid_k20 | 1.0000 | 1.0000 | 1.0000 |
| conceptual | hybrid_k60 | 1.0000 | 1.0000 | 1.0000 |
| paraphrased | dense | 1.0000 | 0.5000 | 0.6270 |
| paraphrased | bm25 | 1.0000 | 0.7083 | 0.7821 |
| paraphrased | hybrid_k10 | 1.0000 | 0.7778 | 0.8333 |
| paraphrased | hybrid_k20 | 1.0000 | 0.8056 | 0.8552 |
| paraphrased | hybrid_k60 | 1.0000 | 0.8056 | 0.8552 |
| multiple_terms | dense | 1.0000 | 1.0000 | 1.0000 |
| multiple_terms | bm25 | 1.0000 | 1.0000 | 1.0000 |
| multiple_terms | hybrid_k10 | 1.0000 | 1.0000 | 1.0000 |
| multiple_terms | hybrid_k20 | 1.0000 | 1.0000 | 1.0000 |
| multiple_terms | hybrid_k60 | 1.0000 | 1.0000 | 1.0000 |
| table_figure | dense | 1.0000 | 0.8750 | 0.8877 |
| table_figure | bm25 | 1.0000 | 1.0000 | 1.0000 |
| table_figure | hybrid_k10 | 1.0000 | 1.0000 | 1.0000 |
| table_figure | hybrid_k20 | 1.0000 | 1.0000 | 1.0000 |
| table_figure | hybrid_k60 | 1.0000 | 1.0000 | 1.0000 |

## Observed ranking changes

Default k=20 nDCG@5 improved for: Q04, Q08, Q12, Q16, Q18, Q20, Q22, Q34. It declined for: none.
Inspect each affected question's dense and hybrid ranked_results JSON alongside its frozen evidence before judging unlisted passages irrelevant. Source-derived questions, incomplete labels, duplicate/noisy extraction and a small corpus limit conclusions. BM25 uses conservative whole-token matching with no stemming or stop-word removal, so function words can affect sparse ranks and paraphrases can miss lexical variants. RRF combines ordinal ranks, discards score gaps and can reorder strong dense matches. These are plausible causes of regressions, not independently established causal findings.

## Execution and reproducibility

BM25-only is a lexical retrieval control: its latency excludes a separate untimed dense annotation pass used solely to retain the actual raw cosine on its ranked artifacts. This control is not used for production synthesis. Each question builds one request-local index; multipart production retrieval reuses one index across its parts. Hybrid calls the shared production rank_queries component and includes all its work in latency.
Tokenizer: `technical_nfkc_casefold_v1`; k1=1.2, b=0.75; dense/sparse limits=40/40; union<=80; final K=20. Existing section adjustments remain inside the dense branch. Cached query embeddings are the actual `jina-embeddings-v5-text-small` 1024-dimensional retrieval.query responses, never synthetic vectors.
All per-question rankings retain chunk/revision IDs, text/provenance, raw cosine, dense adjusted score, BM25 score, RRF score where applicable, diagnostics and timings. Metric definitions and category/document breakdowns are in the metrics files. Existing baseline hashes were checked before and after execution.

```powershell
.venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/compare_retrievers.py
```

Every execution creates a new comparisons directory and refuses to overwrite files. Zero Jina/Groq/database calls are required. This lightweight sequential run is not a concurrency or cloud latency benchmark.
