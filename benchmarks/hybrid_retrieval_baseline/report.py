"""Write a concise report from stored rankings, without changing earlier runs."""
from __future__ import annotations

from typing import Any
from common import BASE, read_json


def render(dataset: dict[str, Any], manifest: dict[str, Any], metrics: dict[str, Any], execution: dict[str, Any], results: list[dict[str, Any]]) -> str:
    overall = metrics["overall"]
    lines = ["# ResearchLens dense-only retrieval baseline", "",
        f"Evaluation: {execution['started_at']}. Dataset: `{dataset['dataset_version']}` ({len(results)} questions).", "",
        "**All judgments are provisional automated references, not independently human-verified gold.** Questions and labels were fixed before retrieval. This is retrieval-only: no Groq calls or answer-generation evaluation.", "",
        "## Uploaded papers", "", "| Paper | Chunks | Questions |", "|---|---:|---:|"]
    for paper in manifest["documents"]:
        count = sum(q["document_id"] == paper["document_id"] for q in dataset["questions"])
        lines.append(f"| {paper['filename']} | {paper['total_chunks']} | {count} |")
    lines += ["", "All six were READY active revisions when exported. Revision IDs, content/index/manifest/vector hashes, page provenance and the actual stored vectors are frozen in the corpus manifest and snapshots.", "",
        "## Overall provisional metrics", "", "| Metric | Value |", "|---|---:|"]
    for k, v in overall.items():
        if "@" in k:
            lines.append(f"| {k} | {v:.4f} |")
    lines += ["", f"Local production ranking: mean **{overall['ranking_latency_avg_ms']:.3f} ms**, p95 **{overall['ranking_latency_p95_ms']:.3f} ms** (36 sequential observations; warmed real query-embedding cache; includes per-call vector validation and NumPy matrix construction).",
        f"Query embedding: **{execution['embedding_wall_ms']:.1f} ms** total across the batch/cache load; API requests in this run: **{len(execution['provider_requests'])}**. Dividing a batch's duration by 36 is throughput amortization, not single-query provider latency.",
        "The timed ranking excludes database loading, revision validation, HTTP endpoint/auth/admission handling and network embedding latency. These are not end-to-end application response-time measurements.", "",
        "## By category", "", "| Category | N | Recall@5 | Recall@10 | Recall@20 | Hit@5 | MRR@20 | P@5 | nDCG@5 | nDCG@10 | nDCG@20 | Mean ms | p95 ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for category, row in metrics["by_category"].items():
        values = [row[k] for k in ("recall@5", "recall@10", "recall@20", "hit_rate@5", "mrr@20", "precision@5", "ndcg@5", "ndcg@10", "ndcg@20", "ranking_latency_avg_ms", "ranking_latency_p95_ms")]
        lines.append(f"| {category} | {row['questions']} | " + " | ".join(f"{v:.3f}" for v in values) + " |")
    lines += ["", "Category Hit@10/20 and document-level breakdowns are in metrics.json.", "", "## Representative examples", ""]
    lookup = {q["question_id"]: q for q in dataset["questions"]}
    results_by_id = {r["question_id"]: r for r in results}
    selected = sorted(metrics["per_question"], key=lambda x: (-x["mrr@20"], x["question_id"]))[:2]
    selected += sorted(metrics["per_question"], key=lambda x: (x["hit_rate@5"], x["recall@5"], x["mrr@20"], x["question_id"]))[:3]
    for row in selected:
        q, result = lookup[row["question_id"]], results_by_id[row["question_id"]]
        relevant = set(q["relevant_chunk_ids"])
        ranks = [p["rank"] for p in result["ranking"] if relevant.intersection([p["chunk_id"]] + p.get("metadata", {}).get("duplicate_chunk_ids", []))]
        top = result["ranking"][0] if result["ranking"] else None
        lines += [f"- **{q['question_id']}** ({q['category']}): {q['question']}",
            f"  - Labeled evidence ranks: {ranks or 'not in returned top 20'}; Recall@5={row['recall@5']:.3f}; MRR@20={row['mrr@20']:.3f}."]
        if top:
            lines.append(f"  - First result: `{top['chunk_id']}`, raw cosine={top['raw_similarity']:.4f}, adjusted score={top['ranking_score']:.4f}, page {top['page_no']}.")
    misses = [r["question_id"] for r in metrics["per_question"] if r["hit_rate@5"] == 0]
    lines += ["", "## Observed limits and weaknesses", "",
        f"- Queries missing all labeled evidence at K=5: {', '.join(misses) or 'none'}. See full ranked results before judging unlabeled alternatives irrelevant.",
        "- Small corpus (13–91 chunks per paper) makes K=20 comparatively generous; the 13-chunk paper has fewer than 20 distinct available passages. High recall at 20 is not evidence of performance on long papers.",
        "- Seed spans are source-inspected assistant templates, with deterministic supporting-span labels (grade 2) and a few explicitly partial contexts (grade 1). Repeated exact spans inherit grades. Relevant passages elsewhere may remain unjudged.",
        "- Precision and nDCG treat unjudged passages as zero for this provisional computation; they can underestimate true relevance. Recall measures the frozen reference set, not exhaustive gold recall. No scientific claims in the source papers were independently verified.",
        "- Source-derived wording may favor lexical overlap and easier questions. Table/figure questions use extracted tables or textual discussion, not visual understanding. Sensors extraction contains duplicated/noisy text; this is preserved.",
        "- A single sequential timing pass is a lightweight local baseline, not a concurrency or cloud latency benchmark. Runtime limits remain configured; API endpoint admission is outside this isolated operator benchmark.", "",
        "## Usage and overhead", "",
        f"- Provider-reported query tokens in this run: **{execution['provider_reported_total_tokens']}**; conservative preflight estimate: {execution['estimated_query_tokens']} tokens.",
        f"- Jina requests: {len(execution['provider_requests'])}; document embedding requests: 0; Groq requests: 0; production evaluation writes: 0.",
        f"- Retrieval CPU time: {execution['ranking_cpu_seconds']:.4f} s; measured ranking wall time total: {execution['ranking_wall_ms']:.3f} ms. Snapshot load/validation: {execution['snapshot_load_validation_ms']:.1f} ms.",
        f"- Dense float32 array data across all snapshots: {execution['derived_dense_float32_bytes']:,} bytes; query float32 data: {execution['derived_query_float32_bytes']:,} bytes (derived, excludes Python object overhead). Process memory readings: {execution['process_memory_bytes']}.",
        "- Initial corpus export used 50 read-only SQL statements in 8 read-only transactions, one Auth-admin GET, and 14.757 s loading/validation. An earlier discovery probe made one additional Auth-admin GET. Retrieval itself ran against these verified snapshots, with zero per-question SQL calls.",
        "- No subscription or infrastructure was added. Actual billing cannot be inferred from this account's credentials. Incremental Jina cost, if billed, is `reported_tokens / 1,000,000 × account price per million tokens`; cached reruns issue zero provider requests.", "",
        "## Reproduction", "", "From the repository root in PowerShell:", "", "```powershell",
        ".venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/run_baseline.py --mode cached",
        ".venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/run_baseline.py --mode live",
        ".venv/Scripts/python.exe -B -m unittest discover -s benchmarks/hybrid_retrieval_baseline -p test_*.py",
        "```", "",
        "Cached mode reuses the real frozen Jina query vectors and needs no database or provider access. Live mode batches the same questions using the existing Jina model and requires JINA_API_KEY; only query embeddings are regenerated. Each run creates a new timestamped directory. Existing dataset, embeddings and original baseline results are never overwritten.", "",
        "The benchmark imports current production SemanticRetriever.retrieve (default section adjustments and exact-content deduplication), not a rewritten scoring algorithm. Source hashes record drift: a future hybrid runner should consume the same dataset, corpus and query embeddings and write a separate run. It must not edit the baseline run. Metric formulas and all category breakdowns are stored in metrics.json.", ""]
    return "\n".join(lines)


def write_report(path: Any, content: str) -> None:
    path = path.resolve()
    if not path.is_relative_to(BASE):
        raise ValueError("Output outside benchmark")
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(content)
