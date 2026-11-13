"""Offline, human-judged retrieval benchmark. Reads saved results; calls no providers."""
from __future__ import annotations
import argparse
import json
import math
from pathlib import Path
from src.evaluation_metrics import dcg


def evaluate_benchmark(data: dict, k: int = 5) -> dict:
    """Versioned qrels and saved ranked results, suitable for comparable selection runs."""
    if data.get('schema_version') != 1 or data.get('judgment_source') != 'human' or not 1 <= k <= 20:
        raise ValueError('Benchmark requires versioned human judgments')
    cases = data.get('cases')
    if not isinstance(cases, list) or not 1 <= len(cases) <= 1000:
        raise ValueError('Invalid benchmark case count')
    rows = []
    seen = set()
    for case in cases:
        identity = (case['document_id'], case['revision_id'], case['question'])
        if identity in seen or not all(identity) or not case.get('content_hash') or not case.get('index_key'):
            raise ValueError('Missing/duplicate benchmark document revision binding')
        seen.add(identity)
        corpus = case['chunk_ids']
        qrels = case['qrels']
        results = case['results'][:k]
        if len(corpus) != len(set(corpus)) or len(corpus) > 5000 or set(qrels) - set(corpus):
            raise ValueError('Invalid gold chunk references')
        if any(type(label) is not int or label not in (0, 1, 2) for label in qrels.values()):
            raise ValueError('Invalid gold judgment')
        if any(r['chunk_id'] not in corpus or type(r['raw_similarity']) not in (int, float) or not math.isfinite(r['raw_similarity']) or not -1 <= r['raw_similarity'] <= 1 for r in case['results']):
            raise ValueError('Invalid saved retrieval result')
        if len({r['chunk_id'] for r in case['results']}) != len(case['results']):
            raise ValueError('Duplicate ranked benchmark identity')
        complete = case.get('gold_complete') is True and set(qrels) == set(corpus)
        if case.get('gold_complete') is True and not complete:
            raise ValueError('Complete gold declaration lacks corpus judgments')
        judged = all(r['chunk_id'] in qrels for r in results)
        labels = [qrels[r['chunk_id']] for r in results] if judged else []
        relevant = {cid for cid, label in qrels.items() if label >= 1}
        direct = {cid for cid, label in qrels.items() if label == 2}
        chosen = {r['chunk_id'] for r in results}
        ideal = dcg(sorted(qrels.values(), reverse=True)[:k]) if complete else 0
        answerable = case.get('answerable')
        if answerable is not None and type(answerable) is not bool:
            raise ValueError('Answerability must be a human boolean judgment or null')
        outcome = case.get('outcome')
        if outcome is not None and outcome not in ('answered', 'partial', 'insufficient_evidence', 'provider_failed'):
            raise ValueError('Invalid benchmark outcome')
        parts = case.get('part_qrels', {})
        if len(parts) > 4 or any(not isinstance(ids, list) or not ids or set(ids) - direct for ids in parts.values()):
            raise ValueError('Invalid direct-evidence question part references')
        rows.append({
            'case_id': case.get('case_id'), 'judgment_coverage': sum(r['chunk_id'] in qrels for r in results)/len(results) if results else 1,
            'precision_at_k': sum(label >= 1 for label in labels)/len(results) if judged and results else None,
            'direct_precision_at_k': sum(label == 2 for label in labels)/len(results) if judged and results else None,
            'mrr_at_k': next((1/(i+1) for i, label in enumerate(labels) if label >= 1), 0) if judged else None,
            'recall_at_k': len(chosen & relevant)/len(relevant) if complete and relevant else None,
            'ndcg_at_k': dcg(labels)/ideal if judged and complete and ideal else None,
            'direct_evidence_found': bool(chosen & direct) if complete else None,
            'multipart_coverage': sum(bool(chosen & set(ids)) for ids in parts.values())/len(parts) if parts else None,
            'false_refusal': outcome == 'insufficient_evidence' if answerable is True and outcome not in (None, 'provider_failed') else None,
            'false_acceptance': outcome in ('answered', 'partial') if answerable is False and outcome not in (None, 'provider_failed') else None,
            'context_budget_exhausted': case.get('context_budget_exhausted'),
            'diversity_ratio': len({r.get('content_hash', r['chunk_id']) for r in results})/len(results) if results else None,
        })
    numeric = ['precision_at_k', 'direct_precision_at_k', 'mrr_at_k', 'recall_at_k', 'ndcg_at_k',
               'multipart_coverage', 'false_refusal', 'false_acceptance', 'diversity_ratio']
    return {'case_count': len(rows), 'k': k, 'metrics': {
        name: {'mean': sum(r[name] for r in rows if r[name] is not None)/sum(r[name] is not None for r in rows)
               if any(r[name] is not None for r in rows) else None,
               'eligible_cases': sum(r[name] is not None for r in rows)} for name in numeric}, 'cases': rows}


def threshold_diagnostics(data: dict, thresholds: list[float]) -> list[dict]:
    """Offline analyst-supplied operating points; never configure runtime from test scores."""
    evaluate_benchmark(data)
    if len(thresholds) > 50 or any(not math.isfinite(t) or not -1 <= t <= 1 for t in thresholds):
        raise ValueError('Invalid calibration candidates')
    cases = [c for c in data['cases'] if type(c.get('answerable')) is bool]
    return [{'threshold': threshold, 'cases': len(cases),
             'false_refusals': sum(c['answerable'] and max((r['raw_similarity'] for r in c['results']), default=-1) < threshold for c in cases),
             'false_acceptances': sum(not c['answerable'] and max((r['raw_similarity'] for r in c['results']), default=-1) >= threshold for c in cases)} for threshold in thresholds]


def compare_benchmarks(baseline: dict, candidate: dict, k: int = 5) -> dict:
    """Paired measurements only on the same questions, index and gold judgments."""
    before, after = evaluate_benchmark(baseline, k), evaluate_benchmark(candidate, k)
    def bindings(data: dict) -> list:
        return [(c['document_id'], c['revision_id'], c['content_hash'], c['index_key'], c['question'],
                 c['chunk_ids'], c['qrels'], c.get('gold_complete'), c.get('answerable'), c.get('part_qrels')) for c in data['cases']]
    if bindings(baseline) != bindings(candidate):
        raise ValueError('Benchmark comparisons require identical corpus, revision, questions and judgments')
    deltas = {}
    for metric in before['metrics']:
        pairs = [(a[metric], b[metric]) for a, b in zip(before['cases'], after['cases']) if a[metric] is not None and b[metric] is not None]
        deltas[metric] = {'mean_change': sum(b-a for a, b in pairs)/len(pairs) if pairs else None, 'paired_cases': len(pairs)}
    return {'baseline': before, 'candidate': after, 'paired_change': deltas}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('dataset', type=Path)
    parser.add_argument('--k', type=int, default=5)
    parser.add_argument('--baseline', type=Path)
    args = parser.parse_args()
    if args.dataset.stat().st_size > 5_000_000:
        raise ValueError('Benchmark file exceeds 5 MB')
    data = json.loads(args.dataset.read_text(encoding='utf-8'))
    if args.baseline:
        if args.baseline.stat().st_size > 5_000_000:
            raise ValueError('Baseline file exceeds 5 MB')
        result = compare_benchmarks(json.loads(args.baseline.read_text(encoding='utf-8')), data, args.k)
    else:
        result = evaluate_benchmark(data, args.k)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
