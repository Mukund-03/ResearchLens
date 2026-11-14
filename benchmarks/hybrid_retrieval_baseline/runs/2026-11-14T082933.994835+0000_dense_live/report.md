# ResearchLens dense-only retrieval baseline

Evaluation: 2026-11-14T08:31:25.646850+00:00. Dataset: `researchlens-dense-v1` (36 questions).

**All judgments are provisional automated references, not independently human-verified gold.** Questions and labels were fixed before retrieval. This is retrieval-only: no Groq calls or answer-generation evaluation.

## Uploaded papers

| Paper | Chunks | Questions |
|---|---:|---:|
| Mental_Health_and_Well-Being_in_the_Modern_Era_A_C.pdf | 74 | 6 |
| sensors-23-03919.pdf | 91 | 6 |
| Cybersecurity_With_Machine_Learning_Implementing_AI_Algorithms_for_Intrusion_Prevention_Advanced_Data.pdf | 23 | 6 |
| algoTRIC_ Symmetric and Asymmetric Encryption Algorithms for Cryp.pdf | 67 | 6 |
| Research_Paper_On_Artificial_Intelligence_And_Its.pdf | 39 | 6 |
| IRJET-V6I1338.pdf | 13 | 6 |

All six were READY active revisions when exported. Revision IDs, content/index/manifest/vector hashes, page provenance and the actual stored vectors are frozen in the corpus manifest and snapshots.

## Overall provisional metrics

| Metric | Value |
|---|---:|
| recall@5 | 0.9861 |
| hit_rate@5 | 1.0000 |
| ndcg@5 | 0.8830 |
| recall@10 | 0.9861 |
| hit_rate@10 | 1.0000 |
| ndcg@10 | 0.8830 |
| recall@20 | 1.0000 |
| hit_rate@20 | 1.0000 |
| ndcg@20 | 0.8851 |
| precision@5 | 0.2167 |
| mrr@20 | 0.8528 |

Local production ranking: mean **4.941 ms**, p95 **8.809 ms** (36 sequential observations; warmed real query-embedding cache; includes per-call vector validation and NumPy matrix construction).
Query embedding: **1435.3 ms** total across the batch/cache load; API requests in this run: **1**. Dividing a batch's duration by 36 is throughput amortization, not single-query provider latency.
The timed ranking excludes database loading, revision validation, HTTP endpoint/auth/admission handling and network embedding latency. These are not end-to-end application response-time measurements.

## By category

| Category | N | Recall@5 | Recall@10 | Recall@20 | Hit@5 | MRR@20 | P@5 | nDCG@5 | nDCG@10 | nDCG@20 | Mean ms | p95 ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| exact_terminology | 6 | 0.917 | 0.917 | 1.000 | 1.000 | 0.917 | 0.200 | 0.910 | 0.910 | 0.922 | 5.400 | 9.129 |
| acronym | 7 | 1.000 | 1.000 | 1.000 | 1.000 | 0.814 | 0.200 | 0.860 | 0.860 | 0.860 | 4.627 | 8.088 |
| conceptual | 7 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.229 | 1.000 | 1.000 | 1.000 | 4.356 | 8.210 |
| paraphrased | 6 | 1.000 | 1.000 | 1.000 | 1.000 | 0.500 | 0.200 | 0.627 | 0.627 | 0.627 | 4.805 | 8.084 |
| multiple_terms | 6 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.200 | 1.000 | 1.000 | 1.000 | 4.561 | 7.152 |
| table_figure | 4 | 1.000 | 1.000 | 1.000 | 1.000 | 0.875 | 0.300 | 0.888 | 0.888 | 0.888 | 6.604 | 8.923 |

Category Hit@10/20 and document-level breakdowns are in metrics.json.

## Representative examples

- **Q01** (exact_terminology): How do benzodiazepines act on GABA receptors, and which non-pharmacological approaches does the review mention?
  - Labeled evidence ranks: [1]; Recall@5=1.000; MRR@20=1.000.
  - First result: `Mental_Health_and_Well-Being_in_the_Modern_Era_A_C.pdf_chunk_0022`, raw cosine=0.6660, adjusted score=0.6660, page 5.
- **Q02** (acronym): What are EAPs, and how do they help employees manage mental health concerns?
  - Labeled evidence ranks: [1]; Recall@5=1.000; MRR@20=1.000.
  - First result: `Mental_Health_and_Well-Being_in_the_Modern_Era_A_C.pdf_chunk_0050`, raw cosine=0.5464, adjusted score=0.5464, page 10.
- **Q07** (exact_terminology): What is the DS18B20 sensor used for, and what does its Arduino connection require?
  - Labeled evidence ranks: [1, 12]; Recall@5=0.500; MRR@20=1.000.
  - First result: `sensors-23-03919.pdf_chunk_0039`, raw cosine=0.6842, adjusted score=0.6842, page 10.
- **Q20** (acronym): What do SE and AE mean, and what speed and security trade-off does the abstract report?
  - Labeled evidence ranks: [5]; Recall@5=1.000; MRR@20=0.200.
  - First result: `algoTRIC__Symmetric_and_Asymmetric_Encryption_Algorithms_for_Cryp.pdf_chunk_0027`, raw cosine=0.6547, adjusted score=0.6547, page 6.
- **Q10** (paraphrased): Once the board is powered and the probes are in water, what remaining tasks does the phone application handle?
  - Labeled evidence ranks: [3]; Recall@5=1.000; MRR@20=0.333.
  - First result: `sensors-23-03919.pdf_chunk_0059`, raw cosine=0.5814, adjusted score=0.5814, page 14.

## Observed limits and weaknesses

- Queries missing all labeled evidence at K=5: none. See full ranked results before judging unlabeled alternatives irrelevant.
- Small corpus (13–91 chunks per paper) makes K=20 comparatively generous; the 13-chunk paper has fewer than 20 distinct available passages. High recall at 20 is not evidence of performance on long papers.
- Seed spans are source-inspected assistant templates, with deterministic supporting-span labels (grade 2) and a few explicitly partial contexts (grade 1). Repeated exact spans inherit grades. Relevant passages elsewhere may remain unjudged.
- Precision and nDCG treat unjudged passages as zero for this provisional computation; they can underestimate true relevance. Recall measures the frozen reference set, not exhaustive gold recall. No scientific claims in the source papers were independently verified.
- Source-derived wording may favor lexical overlap and easier questions. Table/figure questions use extracted tables or textual discussion, not visual understanding. Sensors extraction contains duplicated/noisy text; this is preserved.
- A single sequential timing pass is a lightweight local baseline, not a concurrency or cloud latency benchmark. Runtime limits remain configured; API endpoint admission is outside this isolated operator benchmark.

## Usage and overhead

- Provider-reported query tokens in this run: **716**; conservative preflight estimate: 871 tokens.
- Jina requests: 1; document embedding requests: 0; Groq requests: 0; production evaluation writes: 0.
- Retrieval CPU time: 0.1875 s; measured ranking wall time total: 177.887 ms. Snapshot load/validation: 367.1 ms.
- Dense float32 array data across all snapshots: 1,257,472 bytes; query float32 data: 147,456 bytes (derived, excludes Python object overhead). Process memory readings: {'before_ranking': {'working_set': 121982976, 'peak_working_set': 124477440}, 'after_ranking': {'working_set': 124076032, 'peak_working_set': 124477440}}.
- Initial corpus export used 50 read-only SQL statements in 8 read-only transactions, one Auth-admin GET, and 14.757 s loading/validation. An earlier discovery probe made one additional Auth-admin GET. Retrieval itself ran against these verified snapshots, with zero per-question SQL calls.
- No subscription or infrastructure was added. Actual billing cannot be inferred from this account's credentials. Incremental Jina cost, if billed, is `reported_tokens / 1,000,000 × account price per million tokens`; cached reruns issue zero provider requests.

## Reproduction

From the repository root in PowerShell:

```powershell
.venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/run_baseline.py --mode cached
.venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/run_baseline.py --mode live
.venv/Scripts/python.exe -B -m unittest discover -s benchmarks/hybrid_retrieval_baseline -p test_*.py
```

Cached mode reuses the real frozen Jina query vectors and needs no database or provider access. Live mode batches the same questions using the existing Jina model and requires JINA_API_KEY; only query embeddings are regenerated. Each run creates a new timestamped directory. Existing dataset, embeddings and original baseline results are never overwritten.

The benchmark imports current production SemanticRetriever.retrieve (default section adjustments and exact-content deduplication), not a rewritten scoring algorithm. Source hashes record drift: a future hybrid runner should consume the same dataset, corpus and query embeddings and write a separate run. It must not edit the baseline run. Metric formulas and all category breakdowns are stored in metrics.json.
