"""Honest candidate metrics: missing judgments never become negative ground truth."""
from __future__ import annotations
import math
from typing import Sequence
from src.evaluation import EvaluationRun


def dcg(labels: Sequence[int]) -> float:
    return sum((2 ** label - 1) / math.log2(rank + 2) for rank, label in enumerate(labels))


def evaluation_metrics(runs: Sequence[EvaluationRun]) -> dict:
    records = [record for run in runs for record in run.records]
    valid: list[EvaluationRun] = []
    invalid_runs = 0
    for run in runs:
        if any(type(r.rank) is not int or r.rank <= 0 for r in run.records):
            invalid_runs += 1
            continue
        ordered = sorted(run.records, key=lambda r: r.rank)
        ranks = [r.rank for r in ordered]
        if (not ordered or ranks != list(range(1, len(ordered) + 1)) or
                len({r.chunk_id for r in ordered}) != len(ordered) or
                len({r.record_id for r in ordered}) != len(ordered) or
                any(r.document_id != run.document_id or r.run_id != run.run_id or r.revision_id != run.revision_id for r in ordered)
                or any(r.relevance_label is not None and (type(r.relevance_label) is not int or r.relevance_label not in (0, 1, 2)) for r in ordered)):
            invalid_runs += 1
            continue
        valid.append(run)
    precision, direct, eligible, ndcg = {}, {}, {}, {}
    for k in (1, 3, 5):
        judged = [sorted(run.records, key=lambda r: r.rank)[:k] for run in valid]
        judged = [group for group in judged if all(r.relevance_label is not None for r in group)]
        eligible[str(k)] = len(judged)
        precision[f"P@{k}"] = sum(sum(r.relevance_label >= 1 for r in group)/len(group) for group in judged)/len(judged) if judged else None
        direct[f"P@{k}"] = sum(sum(r.relevance_label == 2 for r in group)/len(group) for group in judged)/len(judged) if judged else None
        # Explicitly candidate-set nDCG; complete corpus qrels required for benchmark nDCG.
        ratios = []
        for group in judged:
            labels = [r.relevance_label for r in group]
            ideal = dcg(sorted(labels, reverse=True))
            if ideal:
                ratios.append(dcg(labels)/ideal)
        ndcg[f"nDCG@{k}"] = sum(ratios)/len(ratios) if ratios else None
    complete = [run for run in valid if all(r.relevance_label is not None for r in run.records)]
    reciprocal = []
    for run in complete:
        reciprocal.append(next((1/r.rank for r in sorted(run.records, key=lambda r: r.rank) if r.relevance_label >= 1), 0))
    labeled = sum(type(r.relevance_label) is int and r.relevance_label in (0, 1, 2) for r in records)
    return {"total_runs": len(runs), "total_records": len(records), "labeled_records": labeled,
            "unlabeled_records": len(records)-labeled,
            "judgment_coverage": labeled/len(records) if records else 0,
            "complete_runs": len(complete), "incomplete_runs": len(valid)-len(complete),
            "invalid_runs": invalid_runs, "eligible_runs_at_k": eligible,
            "precision_at_k": precision, "direct_precision_at_k": direct,
            "mrr": sum(reciprocal)/len(reciprocal) if reciprocal else None,
            "mrr_eligible_runs": len(reciprocal), "ndcg_judged_candidates_at_k": ndcg,
            "recall_at_k": None, "benchmark_ndcg_at_k": None,
            "metric_scope": "macro average over fully judged returned prefixes; recall and corpus nDCG require complete gold qrels",
            "label_breakdown": {"directly_relevant_2": sum(type(r.relevance_label) is int and r.relevance_label == 2 for r in records),
                                "partially_relevant_1": sum(type(r.relevance_label) is int and r.relevance_label == 1 for r in records),
                                "irrelevant_0": sum(type(r.relevance_label) is int and r.relevance_label == 0 for r in records),
                                "unlabeled": len(records)-labeled}}
