# Isolated dense-only retrieval baseline

Completed on 2026-11-14 using **36 questions, six existing READY active papers, and 307 real stored chunks/vectors**. The original live run is identified by `baseline.json`; its report is [here](runs/2026-11-14T082933.994835+0000_dense_live/report.md).

This directory is standalone benchmark tooling. It does not change production retrieval, API, ingestion, authentication, evaluation records, schemas, dependencies, or configuration. No Groq/LLM answer generation is invoked.

## Run from the repository root

PowerShell, with the existing virtual environment:

```powershell
.venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/run_baseline.py --mode cached
.venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/run_baseline.py --mode live
.venv/Scripts/python.exe -B -m unittest discover -s benchmarks/hybrid_retrieval_baseline -p test_*.py
```

- `cached`: uses the actual frozen Jina query responses in `query_embeddings.json`; needs no database access or API credential and issues no provider calls. It invokes the unchanged production `SemanticRetriever.retrieve`, with its existing Jina service cache primed with those validated vectors. It is not synthetic or mock retrieval.
- `live`: batches the exact frozen questions with Jina `jina-embeddings-v5-text-small`, 1024 dimensions, `retrieval.query`, normalized=true. Reads existing `JINA_API_KEY` from environment or `.env` without changing either. Subject to existing query-side transport, timeout, retry, and rate limits. Stored document embeddings are never regenerated. Live responses are saved per run; the first cache is never replaced.
- Every invocation creates an exclusive timestamped directory under `runs/`, containing raw rankings, metrics, timing/provider metadata and report. Existing outputs and `baseline.json` cannot be overwritten through these utilities.
- Use `-B` to keep Python bytecode outside the work tree. No dependency installation is needed.

The initial live batch succeeded, then a benchmark-only document-ID field mismatch stopped ranking. The saved real responses were reused to complete that same isolated run with `--mode live --resume-run 2026-11-14T082933.994835+0000_dense_live`. Exactly one Jina request was made. Resume is allowed only for an incomplete run containing solely `query_embeddings.json`; it refuses completed runs.

## Frozen input and label generation

`corpus_manifest.json` identifies all documents, active revisions at export, content/index/chunk-manifest/vector checksums, revision chunking configuration and snapshot checksums. `snapshots/` preserves actual extracted elements, chunks, provenance, and pgvector values.

`question_specs.json` contains source-inspected assistant question templates, supporting chunk positions, exact anchor spans, categories and selected partial contexts. The assistant read the extracted content to compose these questions; no provider generated questions or labels. `generate_dataset.py` deterministically binds them to the validated snapshots, verifies evidence spans, and creates `dataset.json`. Grade 2 means a source-inspected supporting span; grade 1 means explicitly selected partial context. Exact repeated spans inherit grades. These labels were frozen before retrieval; **human_verified=false, gold_complete=false**. Unlisted chunks are unjudged, not independently judged irrelevant.

Six questions per paper. Categories: exact terminology 6; acronyms 7; conceptual 7; paraphrased 6; multiple terms 6; table/figure 4. Visual questions use extracted tables and textual figure discussion, with no assumptions about pixels or unextracted values.

Initial generation commands were:

```powershell
.venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/export_corpus.py
.venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/generate_dataset.py
```

Do not rerun these against the frozen dataset: exclusive creation deliberately refuses replacement. The tests regenerate questions and labels **in memory** to verify deterministic parity. A new corpus/dataset needs an explicitly separate benchmark version.

The exporter uses operator-authorized existing server credentials for an Auth-admin GET to discover confirmed account IDs, then the existing restricted `researchlens_api` database login for owner-scoped, transaction-local claims and **read-only** SQL. RLS remains enabled; privilege and read-only state checks are mandatory. It does not create user sessions or alter authentication. This is an operator export across two existing accounts, not a client search across users. Every retrieval invocation is bound to one validated document and revision. This directory contains private paper text, provenance, storage identifiers, and embeddings; keep it local unless publication is explicitly authorized.

## Metrics and timing

`metrics.py` defines Recall@5/10/20, Hit Rate@5/10/20, MRR@20, fixed-budget Precision@5, and graded nDCG@5/10/20. Aggregation is the unweighted macro-average across questions. Per-category, per-document and per-question values are included. Exact-content aliases are credited once, consistent with production deduplication. Relevant means grade>=1; unjudged ranks are provisionally scored zero. MRR is truncated to the returned top 20.

Recall measures the frozen **reference** set, not all passages that could answer a question. Precision and nDCG can underestimate true relevance because alternative answers remain unjudged. The high hit rate on this small, source-derived dataset is not proof that dense retrieval has no weaknesses or that hybrid retrieval cannot help.

Ranking latency is one sequential pass through production retrieval with warmed real query embeddings, including normal vector checks and NumPy construction. Embedding batch timing, snapshot load/validation and local process memory are recorded separately. API/auth/admission/database network timing is excluded from ranking; it is not an end-to-end application or cloud performance test.

## Future comparison

Use this exact `dataset.json`, frozen revisions/snapshots, `query_embeddings.json`, metric definitions, and K cutoffs for dense/BM25/hybrid comparisons. Save each alternative to its own new run directory. `baseline.json` points permanently to the original run. `artifact_manifest.json` hashes its outputs; tests verify their integrity. Existing production files are imported and their hashes, Git commit and installed versions are recorded in `execution.json`; inspect drift before interpreting a new run as identical dense behavior. Nothing imports the production human-gold benchmark or writes provisional labels to production evaluation tables.

No subscriptions or dependencies were added. Original usage: **one Jina request / 36 queries / 716 reported tokens**, 871 preflight estimated tokens, zero passage-embedding/Groq calls. Incremental billing depends on the account plan; cost formula is `716 / 1,000,000 * price_per_million_tokens`. Cached runs incur zero provider usage. Export used 50 read-only SQL statements, 8 read-only transactions and one Auth-admin GET; an earlier discovery probe used one additional Auth-admin GET.
