# Hybrid comparison extension

The original dataset, snapshots, query vectors, baseline runs, README and file inventory remain unchanged. This extension uses the shared production BM25/hybrid components and the original metrics without relabeling anything.

From the repository root:

```powershell
.venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/compare_retrievers.py
.venv/Scripts/python.exe -B -m unittest discover -s benchmarks/hybrid_retrieval_baseline -p test_*.py
```

Each invocation creates a new timestamped directory in `comparisons/`, with five full ranked-result files, five metric files, execution metadata, a combined comparison, report and artifact hashes. It checks all original benchmark file hashes before and after execution and verifies that current dense-only retrieval reproduces the original ranked identities and raw/adjusted scores. Query vectors are the actual original Jina responses; zero Jina, Groq or database calls are made.

Controls: dense-only; BM25-only; hybrid with RRF k=10, 20, 60. All use the same 36 questions, six revisions, 307 chunks, relevance labels and K=5/10/20 prefixes. Relevance remains **provisional and automatically generated**, with unjudged passages scored zero under the original metric definitions.

BM25 uses k1=1.2, b=0.75, positive-smoothed IDF and `technical_nfkc_casefold_v1`. Repeated query terms contribute once; lengths use lexical tokens. Dense retains the existing section adjustments; fusion never repeats those adjustments. Dense/sparse candidate caps are 40/40 and the union cap is 80. Final results retain exact-content deduplication. The shared production component keeps every candidate's real cosine, so sparse-only candidates remain subject to the positive-cosine/quarantine synthesis gate.

Latency includes the per-request BM25 build, scoring, fusion and normal ranking validation, with no database or embedding-network time. BM25-only is a lexical control; a separate untimed dense annotation pass retains raw cosine in its artifacts. It is not a production synthesis mode. Timings are one sequential local pass, not a concurrency or cloud benchmark. Diagnostics include BM25 build/scoring and fusion timing; multipart production requests build once across their parts.

The complete results and per-category/per-question differences are in each comparison report. Inspect unjudged alternatives before interpreting a changed rank as an actual evidence-quality regression. High recall on this small dataset does not establish robustness on long papers or independently verified judgments.
