"""Run unchanged production dense retrieval using real Jina/stored document vectors."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from dataclasses import asdict
from importlib.metadata import version
from pathlib import Path
from typing import Any
from common import BASE, ROOT, file_hash, load_validated_snapshot, read_json, utc_now, write_new
from metrics import aggregate
from report import render, write_report
import httpx
from dotenv import load_dotenv
from src.embeddings import JinaEmbeddingService, RateLimitConfig, RollingWindowRateLimiter
from src.provider_policy import BudgetTransport, transport_timeout
from src.retrieval import RankingConfig, SemanticRetriever
from src.validation import validate_vectors


def memory_bytes() -> dict[str, int] | None:
    """Windows process working-set measurement, no optional dependencies."""
    if os.name != "nt":
        return None
    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong)] + [(n, ctypes.c_size_t) for n in ("PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters), ctypes.c_ulong]
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
        return None
    return {"working_set": counters.WorkingSetSize, "peak_working_set": counters.PeakWorkingSetSize}


def validate_bindings(dataset: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    if file_hash(BASE / "corpus_manifest.json") != dataset["corpus_manifest_sha256"] or file_hash(BASE / "question_specs.json") != dataset["specs_sha256"]:
        raise ValueError("Frozen dataset bindings changed")
    corpus = {}
    for paper in manifest["documents"]:
        path = BASE / paper["snapshot"]
        if file_hash(path) != paper["snapshot_sha256"]:
            raise ValueError("Snapshot checksum changed")
        document, chunks, vectors = load_validated_snapshot(path)
        raw = read_json(path)
        if raw["document"]["active_revision_id"] != paper["revision_id"] or raw["document"]["ingestion_status"] != "ready" or raw["revision"]["state"] != "ready" or raw["document"]["delete_requested_at"] is not None:
            raise ValueError("Snapshot was not an active READY document")
        if raw["revision"]["embedding_model"] != JinaEmbeddingService.DEFAULT_MODEL or raw["revision"]["embedding_dimensions"] != 1024:
            raise ValueError("Embedding configuration mismatch")
        corpus[paper["document_id"]] = (paper, document, chunks, vectors)
    for q in dataset["questions"]:
        paper, _, chunks, _ = corpus[q["document_id"]]
        for key in ("revision_id", "index_key", "chunk_manifest_hash", "vector_checksum", "snapshot_sha256"):
            if q[key] != paper[key]:
                raise ValueError("Question revision/index binding mismatch")
        chunk_lookup = {c.chunk_id: c for c in chunks}
        if not set(q["relevant_chunk_ids"]).issubset(chunk_lookup):
            raise ValueError("Unknown relevance identity")
        for evidence in q["evidence"]:
            chunk = chunk_lookup[evidence["chunk_id"]]
            if chunk.text[evidence["start_char"]:evidence["end_char"]] != evidence["passage"]:
                raise ValueError("Evidence span changed")
    return corpus


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("live", "cached"), default="cached")
    parser.add_argument("--resume-run", help="Resume an incomplete live run containing only saved real query embeddings")
    args = parser.parse_args()
    started_at = utc_now()
    run_id = args.resume_run or started_at.replace("+00:00", "Z").replace(":", "") + "_dense_" + args.mode
    run_dir = BASE / "runs" / run_id
    if args.resume_run:
        if args.mode != "live" or run_dir.resolve().parent != (BASE / "runs").resolve() or not run_dir.is_dir() or {p.name for p in run_dir.iterdir()} != {"query_embeddings.json"}:
            raise ValueError("Only an incomplete isolated live run may be resumed")
    else:
        run_dir.mkdir(parents=True, exist_ok=False)
    load_dotenv(ROOT / ".env", override=False, encoding="utf-8-sig")
    dataset = read_json(BASE / "dataset.json")
    manifest = read_json(BASE / "corpus_manifest.json")
    dataset_hash = file_hash(BASE / "dataset.json")
    start = time.perf_counter()
    corpus = validate_bindings(dataset, manifest)
    snapshot_ms = (time.perf_counter() - start) * 1000
    query_texts = [q["question"] for q in dataset["questions"]]
    rate = RateLimitConfig(requests_per_minute=25, tokens_per_minute=25000,
        max_batch_tokens=20000, max_batch_inputs=50, safety_margin_tokens=1000)
    requests: list[dict[str, Any]] = []
    def request_hook(request: httpx.Request) -> None:
        payload = json.loads(request.content)
        request.extensions["benchmark_index"] = len(requests)
        request.extensions["benchmark_started"] = time.perf_counter()
        requests.append({"provider": "Jina", "endpoint": "https://api.jina.ai/v1/embeddings",
            "sent_at": utc_now(), "input_count": len(payload["input"]), "task": payload["task"],
            "model": payload["model"], "dimensions": payload["dimensions"], "normalized": payload["normalized"],
            "status_code": None, "usage": None, "latency_ms": None})
    def response_hook(response: httpx.Response) -> None:
        response.read()
        record = requests[response.request.extensions["benchmark_index"]]
        record["status_code"] = response.status_code
        record["latency_ms"] = (time.perf_counter() - response.request.extensions["benchmark_started"]) * 1000
        try:
            record["usage"] = response.json().get("usage")
        except (ValueError, AttributeError):
            pass
    # Use the same transport, timeouts, retry and query rate limits as production.
    with httpx.Client(timeout=transport_timeout(15), transport=BudgetTransport(response_limit=64_000_000),
            follow_redirects=False, trust_env=False, headers={"Accept-Encoding": "identity"},
            event_hooks={"request": [request_hook], "response": [response_hook]}) as client:
        service = JinaEmbeddingService(http_client=client, rate_limit_config=rate,
            rate_limiter=RollingWindowRateLimiter(rate))
        cache_path = BASE / "query_embeddings.json"
        embed_started = time.perf_counter()
        if args.mode == "live" and not args.resume_run:
            if not os.environ.get("JINA_API_KEY"):
                raise ValueError("JINA_API_KEY unavailable")
            try:
                query_vectors = service.embed_queries(query_texts)
            except Exception as error:
                write_new(run_dir / "failure.json", {"timestamp": utc_now(), "error_type": type(error).__name__,
                    "error_code": getattr(error, "code", None), "provider_requests": requests})
                raise
            embedding_ms = (time.perf_counter() - embed_started) * 1000
            payload = {"schema_version": 1, "created_at": utc_now(), "dataset_sha256": dataset_hash,
                "model": service.get_model_name(), "dimensions": service.get_output_dimension(),
                "normalized": True, "task": "retrieval.query", "origin": "actual_Jina_API_response",
                "embedding_wall_ms": embedding_ms, "provider_requests": requests,
                "entries": [{"question_id": q["question_id"], "query_sha256": hashlib.sha256(q["question"].encode()).hexdigest(),
                             "vector": vector} for q, vector in zip(dataset["questions"], query_vectors)]}
            write_new(run_dir / "query_embeddings.json", payload)
            if not cache_path.exists():
                write_new(cache_path, payload)
        else:
            payload = read_json(run_dir / "query_embeddings.json" if args.resume_run else cache_path)
            if payload["dataset_sha256"] != dataset_hash or payload["model"] != service.get_model_name() or payload["dimensions"] != 1024 or payload["task"] != "retrieval.query" or payload["normalized"] is not True or payload["origin"] != "actual_Jina_API_response":
                raise ValueError("Frozen real query embeddings do not match dataset/model")
            if len(payload["entries"]) != len(dataset["questions"]):
                raise ValueError("Query cache count mismatch")
            for q, entry in zip(dataset["questions"], payload["entries"]):
                if entry["question_id"] != q["question_id"] or entry["query_sha256"] != hashlib.sha256(q["question"].encode()).hexdigest():
                    raise ValueError("Frozen query binding mismatch")
            query_vectors = [e["vector"] for e in payload["entries"]]
            embedding_ms = payload["embedding_wall_ms"] if args.resume_run else (time.perf_counter() - embed_started) * 1000
            if args.resume_run:
                requests = payload["provider_requests"]
        validate_vectors(query_vectors, len(query_texts), 1024)
        # Populate the service's existing cache with validated real vectors; no scoring is replaced.
        service._query_cache.update(dict(zip(query_texts, query_vectors)))
        memory_before = memory_bytes()
        retriever = SemanticRetriever(service)
        results = []
        cpu_start = time.process_time()
        for q in dataset["questions"]:
            paper, document, chunks, vectors = corpus[q["document_id"]]
            t = time.perf_counter()
            passages = retriever.retrieve(q["question"], chunks, vectors, top_k=20,
                source_identifier=paper["filename"])
            elapsed = (time.perf_counter() - t) * 1000
            ranking = []
            valid_ids = {c.chunk_id for c in chunks}
            for rank, passage in enumerate(passages, 1):
                if passage.document_id != chunks[0].document_id or passage.chunk_id not in valid_ids:
                    raise ValueError("Retrieval escaped document binding")
                data = passage.to_dict()
                identities = [passage.chunk_id] + passage.metadata.get("duplicate_chunk_ids", [])
                data.update(rank=rank, provisional_relevance=max((q["relevance_labels"].get(c, 0) for c in identities), default=0),
                    judgment_status="provisional" if any(c in q["relevance_labels"] for c in identities) else "unjudged_scored_zero")
                ranking.append(data)
            results.append({"question_id": q["question_id"], "question": q["question"], "category": q["category"],
                "document_id": q["document_id"], "revision_id": q["revision_id"], "index_key": q["index_key"],
                "relevant_chunk_ids": q["relevant_chunk_ids"], "ranking_latency_ms": elapsed,
                "returned_count": len(ranking), "ranking": ranking})
            print(json.dumps({"question": q["question_id"], "returned": len(ranking), "ranking_ms": round(elapsed, 3)}), flush=True)
        ranking_cpu = time.process_time() - cpu_start
        memory_after = memory_bytes()
    provider_tokens = sum((r["usage"] or {}).get("total_tokens", 0) for r in requests)
    sources = ("src/retrieval.py", "src/evidence.py", "src/embeddings.py", "src/validation.py", "src/cloud/codec.py", "src/chunker.py", "src/cloud/runtime.py")
    git_head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    execution = {"schema_version": 1, "started_at": started_at, "finished_at": utc_now(), "run_id": run_id,
        "mode": args.mode, "retriever": "src.retrieval.SemanticRetriever.retrieve", "top_k": 20,
        "resumed_saved_live_embeddings": bool(args.resume_run),
        "provider_requests_this_invocation": 0 if args.resume_run or args.mode == "cached" else len(requests),
        "metric_cutoffs": [5, 10, 20], "section_ranking": asdict(RankingConfig()),
        "deduplication": "unchanged src.evidence.diverse_passages; exact content/heading identity",
        "query_limits": asdict(rate), "embedding_model": service.get_model_name(), "dimensions": 1024,
        "query_task": "retrieval.query", "normalized": True, "batch_count": len(requests),
        "provider_requests": requests, "provider_reported_total_tokens": provider_tokens if requests else 0,
        "estimated_query_tokens": service.count_tokens(query_texts), "embedding_wall_ms": embedding_ms,
        "snapshot_load_validation_ms": snapshot_ms, "ranking_cpu_seconds": ranking_cpu,
        "ranking_wall_ms": sum(r["ranking_latency_ms"] for r in results),
        "timing_settings": "Sequential single pass; warm real query cache; per-call production validations; no endpoint/DB/embedding timing inside ranking",
        "document_embedding_calls": 0, "groq_calls": 0, "per_question_sql_calls": 0, "production_writes": 0,
        "derived_dense_float32_bytes": sum(len(c[3]) * 1024 * 4 for c in corpus.values()),
        "derived_query_float32_bytes": len(query_vectors) * 1024 * 4,
        "process_memory_bytes": {"before_ranking": memory_before, "after_ranking": memory_after},
        "dataset_version": dataset["dataset_version"], "dataset_sha256": dataset_hash,
        "corpus_manifest_sha256": file_hash(BASE / "corpus_manifest.json"),
        "query_embedding_sha256": file_hash(run_dir / "query_embeddings.json" if args.mode == "live" else cache_path),
        "git_head": git_head, "source_sha256": {s: file_hash(ROOT / s) for s in sources},
        "environment": {"python": sys.version, "platform": platform.platform(),
            "packages": {p: version(p) for p in ("numpy", "httpx", "psycopg", "docling", "docling-core")}}}
    metrics = aggregate(dataset, results)
    write_new(run_dir / "ranked_results.json", results)
    write_new(run_dir / "execution.json", execution)
    write_new(run_dir / "metrics.json", metrics)
    write_report(run_dir / "report.md", render(dataset, manifest, metrics, execution, results))
    write_new(run_dir / "artifact_manifest.json", {"run_id": run_id,
        "files": {p.name: file_hash(p) for p in run_dir.iterdir() if p.is_file()}})
    if not (BASE / "baseline.json").exists():
        if args.mode != "live":
            raise ValueError("Original baseline must use a live real Jina batch")
        write_new(BASE / "baseline.json", {"run_directory": run_dir.relative_to(BASE).as_posix(),
            "dataset_sha256": dataset_hash, "artifact_manifest_sha256": file_hash(run_dir / "artifact_manifest.json"),
            "label_status": dataset["label_status"], "created_at": utc_now()})
    print(json.dumps({"run": run_dir.relative_to(BASE).as_posix(), "overall": metrics["overall"],
        "Jina_requests": len(requests), "provider_tokens": provider_tokens}), flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"failed": type(error).__name__, "code": getattr(error, "code", None)}))
        raise SystemExit(1) from None
