"""Provisional retrieval-only metrics; no production evaluation records or gold claims."""
from __future__ import annotations

import math
from collections import defaultdict
from statistics import mean
from typing import Any

KS = (5, 10, 20)
DEFINITIONS = {
    "recall@K": "Unique labeled-relevant evidence groups retrieved in first K / all labeled-relevant groups. Reference recall, not exhaustive gold recall.",
    "hit_rate@K": "1 if any labeled-relevant group is in first K; otherwise 0.",
    "mrr@20": "Reciprocal rank of first labeled-relevant group in returned top 20; 0 on miss (truncated MRR).",
    "precision@5": "Labeled-relevant ranked items in first 5 / 5; short results count empty slots as 0; unjudged scored 0 provisionally.",
    "ndcg@K": "DCG=sum((2^grade-1)/log2(rank+1)); divide by ideal graded-group DCG@K; unjudged scored 0 provisionally.",
    "aggregation": "Unweighted macro-average across questions; relevance threshold grade>=1; duplicate equivalent evidence credited once.",
    "p95": "Linear interpolation at position 0.95*(N-1) in sorted latency observations (milliseconds).",
}


def percentile(values: list[float], fraction: float) -> float:
    if not values:
        raise ValueError("No observations")
    values = sorted(values)
    index = fraction * (len(values) - 1)
    low, high = math.floor(index), math.ceil(index)
    return values[low] + (values[high] - values[low]) * (index - low)


def per_question(question: dict[str, Any], ranking: list[dict[str, Any]]) -> dict[str, float]:
    if len({p["chunk_id"] for p in ranking}) != len(ranking):
        raise ValueError("Duplicate ranked chunk")
    groups = question["relevance_groups"]
    if not groups or any(g["grade"] not in (1, 2) for g in groups):
        raise ValueError("Missing/invalid relevance groups")
    lookup = {c: (g["group_id"], g["grade"]) for g in groups for c in g["chunk_ids"]}
    seen = set()
    grades = []
    for passage in ranking:
        identities = [passage["chunk_id"]] + passage.get("metadata", {}).get("duplicate_chunk_ids", [])
        matches = {lookup[c] for c in identities if c in lookup}
        if len(matches) > 1:
            raise ValueError("Conflicting duplicate relevance group")
        if matches:
            group_id, grade = next(iter(matches))
            grades.append(grade if group_id not in seen else 0)
            seen.add(group_id)
        else:
            grades.append(0)
    ideal = sorted((g["grade"] for g in groups), reverse=True)
    metrics = {}
    for k in KS:
        hits = sum(g > 0 for g in grades[:k])
        metrics[f"recall@{k}"] = hits / len(groups)
        metrics[f"hit_rate@{k}"] = float(hits > 0)
        dcg = sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(grades[:k]))
        idcg = sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(ideal[:k]))
        metrics[f"ndcg@{k}"] = dcg / idcg
    metrics["precision@5"] = sum(g > 0 for g in grades[:5]) / 5
    metrics["mrr@20"] = next((1 / (i+1) for i, g in enumerate(grades[:20]) if g > 0), 0.0)
    return metrics


def aggregate(dataset: dict[str, Any], results: list[dict[str, Any]]) -> dict[str, Any]:
    queries = {q["question_id"]: q for q in dataset["questions"]}
    if len(results) != len(queries) or {r["question_id"] for r in results} != set(queries):
        raise ValueError("Incomplete/duplicate results")
    scored = []
    for result in results:
        q = queries[result["question_id"]]
        scored.append({"question_id": q["question_id"], "category": q["category"],
            "document_id": q["document_id"], "ranking_latency_ms": result["ranking_latency_ms"],
            **per_question(q, result["ranking"])})
    def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
        metric_names = [key for key in rows[0] if "@" in key]
        latencies = [r["ranking_latency_ms"] for r in rows]
        return {"questions": len(rows), **{key: mean(r[key] for r in rows) for key in metric_names},
            "ranking_latency_avg_ms": mean(latencies), "ranking_latency_p95_ms": percentile(latencies, .95)}
    categories = defaultdict(list)
    papers = defaultdict(list)
    for row in scored:
        categories[row["category"]].append(row)
        papers[row["document_id"]].append(row)
    return {"label_status": dataset["label_status"], "metric_definitions": DEFINITIONS,
        "overall": summary(scored), "by_category": {k: summary(v) for k, v in categories.items()},
        "by_document": {k: summary(v) for k, v in papers.items()}, "per_question": scored}
