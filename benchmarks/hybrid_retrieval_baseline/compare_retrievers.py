"""Frozen-corpus comparison: dense, BM25, and hybrid RRF k=10/20/60; zero API calls."""
from __future__ import annotations

from dataclasses import replace
import hashlib
import json
import time
from typing import Any

from common import BASE, ROOT, file_hash, read_json, utc_now, write_new
from metrics import aggregate, percentile
from report import write_report
from run_baseline import validate_bindings
from src.bm25 import BM25Index, TOKENIZER_VERSION
from src.embeddings import JinaEmbeddingService
from src.evidence import diverse_passages
from src.hybrid_retrieval import HybridConfig, HybridRetriever
from src.retrieval import RankingConfig, SemanticRetriever


def check_original_baseline() -> dict[str, Any]:
    baseline = read_json(BASE / "baseline.json")
    run = BASE / baseline["run_directory"]
    if file_hash(run / "artifact_manifest.json") != baseline["artifact_manifest_sha256"]:
        raise ValueError("Original baseline manifest changed")
    for name, digest in read_json(run / "artifact_manifest.json")["files"].items():
        if file_hash(run / name) != digest:
            raise ValueError("Original baseline artifact changed")
    for record in read_json(BASE / "files_created.json")["files"]:
        if record["sha256"] is not None and file_hash(BASE / record["path"]) != record["sha256"]:
            raise ValueError("An original benchmark input or artifact changed")
    return baseline


def render_comparison(all_metrics: dict[str, Any], timings: dict[str, Any], execution: dict[str, Any]) -> str:
    keys = ["recall@5", "recall@10", "recall@20", "hit_rate@5", "hit_rate@10", "hit_rate@20",
            "mrr@20", "precision@5", "ndcg@5", "ndcg@10", "ndcg@20",
            "ranking_latency_avg_ms", "ranking_latency_p95_ms"]
    labels = ["R@5", "R@10", "R@20", "Hit@5", "Hit@10", "Hit@20", "MRR@20", "P@5",
              "nDCG@5", "nDCG@10", "nDCG@20", "Mean ms", "p95 ms"]
    lines = ["# Frozen hybrid retrieval comparison", "", f"Run: {execution['started_at']}; dataset `{execution['dataset_version']}`.", "",
        "36 unchanged questions; six unchanged revisions; 307 real stored chunks and real frozen Jina query vectors. **All labels remain provisional and automatically generated, not independently human-verified.** No labels or questions were changed. No API calls or database writes occurred.", "",
        "| Retriever | " + " | ".join(labels) + " |", "|---|" + "---:|" * len(keys)]
    for name, metrics in all_metrics.items():
        row = metrics["overall"]
        lines.append(f"| {name} | " + " | ".join(f"{row[k]:.4f}" for k in keys) + " |")
    lines += ["", "Original dense baseline is included verbatim. The dense rerun must reproduce its ranked passages, scores and metrics; timing can vary. New ranking latency includes corpus-index build for each BM25/hybrid request, normal validations, ranking, fusion and final deduplication, but excludes embedding-network, database/auth/endpoint time.", "",
        "## Sparse and fusion stage timing", "", "| Retriever | BM25 build mean/p95 ms | BM25 scoring mean/p95 ms | Fusion mean/p95 ms |", "|---|---:|---:|---:|"]
    for name, values in timings.items():
        formatted = [f"{values[key]['mean']:.3f} / {values[key]['p95']:.3f}" for key in ("bm25_build_ms", "bm25_scoring_ms", "fusion_ms")]
        lines.append(f"| {name} | " + " | ".join(formatted) + " |")
    lines += ["", "## Category comparison at the top five", "", "| Category | Retriever | Recall@5 | MRR@20 | nDCG@5 |", "|---|---|---:|---:|---:|"]
    for category in all_metrics["dense"]["by_category"]:
        for name in ("dense", "bm25", "hybrid_k10", "hybrid_k20", "hybrid_k60"):
            row = all_metrics[name]["by_category"][category]
            lines.append(f"| {category} | {name} | {row['recall@5']:.4f} | {row['mrr@20']:.4f} | {row['ndcg@5']:.4f} |")
    base = all_metrics["dense"]["per_question"]
    hybrid = all_metrics["hybrid_k20"]["per_question"]
    better = [a["question_id"] for a, b in zip(base, hybrid) if b["ndcg@5"] > a["ndcg@5"] + 1e-12]
    worse = [a["question_id"] for a, b in zip(base, hybrid) if b["ndcg@5"] < a["ndcg@5"] - 1e-12]
    lines += ["", "## Observed ranking changes", "", f"Default k=20 nDCG@5 improved for: {', '.join(better) or 'none'}. It declined for: {', '.join(worse) or 'none'}.",
        "Inspect each affected question's dense and hybrid ranked_results JSON alongside its frozen evidence before judging unlisted passages irrelevant. Source-derived questions, incomplete labels, duplicate/noisy extraction and a small corpus limit conclusions. BM25 uses conservative whole-token matching with no stemming or stop-word removal, so function words can affect sparse ranks and paraphrases can miss lexical variants. RRF combines ordinal ranks, discards score gaps and can reorder strong dense matches. These are plausible causes of regressions, not independently established causal findings.", "",
        "## Execution and reproducibility", "",
        "BM25-only is a lexical retrieval control: its latency excludes a separate untimed dense annotation pass used solely to retain the actual raw cosine on its ranked artifacts. This control is not used for production synthesis. Each question builds one request-local index; multipart production retrieval reuses one index across its parts. Hybrid calls the shared production rank_queries component and includes all its work in latency.",
        f"Tokenizer: `{TOKENIZER_VERSION}`; k1=1.2, b=0.75; dense/sparse limits=40/40; union<=80; final K=20. Existing section adjustments remain inside the dense branch. Cached query embeddings are the actual `{execution['embedding_model']}` 1024-dimensional retrieval.query responses, never synthetic vectors.",
        "All per-question rankings retain chunk/revision IDs, text/provenance, raw cosine, dense adjusted score, BM25 score, RRF score where applicable, diagnostics and timings. Metric definitions and category/document breakdowns are in the metrics files. Existing baseline hashes were checked before and after execution.", "", "```powershell",
        ".venv/Scripts/python.exe -B benchmarks/hybrid_retrieval_baseline/compare_retrievers.py", "```", "",
        "Every execution creates a new comparisons directory and refuses to overwrite files. Zero Jina/Groq/database calls are required. This lightweight sequential run is not a concurrency or cloud latency benchmark.", ""]
    return "\n".join(lines)


def main() -> None:
    started_at = utc_now()
    baseline = check_original_baseline()
    dataset = read_json(BASE / "dataset.json")
    manifest = read_json(BASE / "corpus_manifest.json")
    corpus = validate_bindings(dataset, manifest)
    queries = dataset["questions"]
    payload = read_json(BASE / "query_embeddings.json")
    original_execution = read_json(BASE / baseline["run_directory"] / "execution.json")
    if file_hash(BASE / "query_embeddings.json") != original_execution["query_embedding_sha256"] or payload["dataset_sha256"] != file_hash(BASE / "dataset.json"):
        raise ValueError("Frozen query embeddings changed")
    vectors = {}
    for q, entry in zip(queries, payload["entries"]):
        if entry["question_id"] != q["question_id"] or entry["query_sha256"] != hashlib.sha256(q["question"].encode()).hexdigest():
            raise ValueError("Query embedding binding mismatch")
        vectors[q["question_id"]] = entry["vector"]
    service = JinaEmbeddingService()
    service._query_cache.update({q["question"]: vectors[q["question_id"]] for q in queries})
    dense = SemanticRetriever(service)
    # Untimed dense annotation for lexical-only artifacts: use the exact existing cosine scorer.
    annotations = {}
    for document_id, (paper, _, chunks, document_vectors) in corpus.items():
        subset = [q for q in queries if q["document_id"] == document_id]
        ranked = dense.rank_vectors([q["question"] for q in subset], [vectors[q["question_id"]] for q in subset],
            chunks, document_vectors, len(chunks), paper["filename"], deduplicate=False)
        annotations.update({q["question_id"]: {p.chunk_id: p for p in r} for q, r in zip(subset, ranked)})
    destination = BASE / "comparisons" / started_at.replace("+00:00", "Z").replace(":", "")
    destination.mkdir(parents=True, exist_ok=False)
    all_metrics = {"original_dense": read_json(BASE / baseline["run_directory"] / "metrics.json")}
    stage_timings = {}
    dense_results = []
    for name in ("dense", "bm25", "hybrid_k10", "hybrid_k20", "hybrid_k60"):
        results = []
        for q in queries:
            paper, _, chunks, document_vectors = corpus[q["document_id"]]
            diagnostics = {"bm25_build_ms": 0.0, "bm25_scoring_ms": 0.0, "fusion_ms": 0.0}
            start = time.perf_counter()
            if name == "dense":
                passages = dense.retrieve(q["question"], chunks, document_vectors, 20, paper["filename"])
            elif name == "bm25":
                build_start = time.perf_counter()
                index = BM25Index((c.text for c in chunks))
                diagnostics["bm25_build_ms"] = (time.perf_counter() - build_start) * 1000
                score_start = time.perf_counter()
                hits = index.search(q["question"], 40)
                diagnostics["bm25_scoring_ms"] = (time.perf_counter() - score_start) * 1000
                passages = diverse_passages([replace(annotations[q["question_id"]][chunks[h.position].chunk_id],
                    revision_id=q["revision_id"], dense_ranking_score=annotations[q["question_id"]][chunks[h.position].chunk_id].ranking_score,
                    similarity_score=h.score, ranking_score=h.score, bm25_score=h.score) for h in hits], 20)
            else:
                config = HybridConfig(rrf_k=int(name.removeprefix("hybrid_k")))
                retriever = HybridRetriever(service, config=config, revision_id=q["revision_id"])
                result = retriever.rank_queries([q["question"]], [vectors[q["question_id"]]], chunks,
                    document_vectors, 20, paper["filename"])[0]
                passages, diagnostics = result.passages, result.diagnostics
                if diagnostics["degraded"]:
                    raise RuntimeError("Comparison must not silently substitute dense fallback")
            elapsed = (time.perf_counter() - start) * 1000
            results.append({"question_id": q["question_id"], "question": q["question"], "category": q["category"],
                "document_id": q["document_id"], "revision_id": q["revision_id"], "index_key": q["index_key"],
                "ranking_latency_ms": elapsed, "diagnostics": diagnostics,
                "ranking": [dict(p.to_dict(), rank=i, provisional_relevance=q["relevance_labels"].get(p.chunk_id, 0)) for i, p in enumerate(passages, 1)]})
        metrics = aggregate(dataset, results)
        all_metrics[name] = metrics
        stage_timings[name] = {key: {"mean": sum(r["diagnostics"][key] for r in results) / len(results),
            "p95": percentile([r["diagnostics"][key] for r in results], .95)}
            for key in ("bm25_build_ms", "bm25_scoring_ms", "fusion_ms")}
        write_new(destination / (name + "_ranked_results.json"), results)
        write_new(destination / (name + "_metrics.json"), metrics)
        if name == "dense":
            dense_results = results
        print(json.dumps({"retriever": name, "overall": metrics["overall"], "stages": stage_timings[name]}), flush=True)
    original_results = read_json(BASE / baseline["run_directory"] / "ranked_results.json")
    for current, original in zip(dense_results, original_results):
        if current["question_id"] != original["question_id"] or [p["chunk_id"] for p in current["ranking"]] != [p["chunk_id"] for p in original["ranking"]]:
            raise ValueError("Dense ranked identities changed")
        if any(a["raw_similarity"] != b["raw_similarity"] or a["ranking_score"] != b["ranking_score"] for a, b in zip(current["ranking"], original["ranking"])):
            raise ValueError("Dense scores changed")
    check_original_baseline()
    execution = {"started_at": started_at, "finished_at": utc_now(), "dataset_version": dataset["dataset_version"],
        "dataset_sha256": file_hash(BASE / "dataset.json"), "corpus_manifest_sha256": file_hash(BASE / "corpus_manifest.json"),
        "query_embeddings_sha256": file_hash(BASE / "query_embeddings.json"), "embedding_model": payload["model"],
        "query_embedding_origin": payload["origin"], "query_task": payload["task"], "dimensions": payload["dimensions"],
        "tokenizer_version": TOKENIZER_VERSION, "bm25_k1": 1.2, "bm25_b": .75, "rrf_k_values": [10, 20, 60],
        "candidate_limits": {"dense": 40, "bm25": 40, "union": 80, "final": 20}, "section_ranking": vars(RankingConfig()),
        "document_revisions": [{key: p[key] for key in ("document_id", "revision_id", "index_key", "chunk_manifest_hash", "vector_checksum")} for p in manifest["documents"]],
        "jina_calls": 0, "groq_calls": 0, "database_calls": 0, "production_writes": 0,
        "original_baseline_unchanged": True, "dense_rankings_and_scores_reproduced": True,
        "timing": "Sequential one-pass in-memory requests, excluding DB/endpoint/embedding; BM25-only dense annotation untimed",
        "source_sha256": {p: file_hash(ROOT / p) for p in ("src/bm25.py", "src/hybrid_retrieval.py", "src/retrieval.py", "src/evidence.py", "src/models.py")},
        "runner_sha256": file_hash(BASE / "compare_retrievers.py")}
    write_new(destination / "execution.json", execution)
    write_new(destination / "comparison.json", {"metrics": all_metrics, "stage_timings": stage_timings})
    write_report(destination / "report.md", render_comparison(all_metrics, stage_timings, execution))
    write_new(destination / "artifact_manifest.json", {"files": {p.name: file_hash(p) for p in destination.iterdir() if p.is_file()}})
    print(json.dumps({"comparison_directory": destination.relative_to(BASE).as_posix(), "original_baseline_unchanged": True}))


if __name__ == "__main__":
    main()
