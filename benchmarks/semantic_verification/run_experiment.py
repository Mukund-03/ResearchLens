"""Offline G22/G23 runner: --live is explicit; never changes answers or hosted data."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.generation import GenerationService
from src.semantic_verification import experiment_metrics, validate_case, verify_claim


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', type=Path, default=Path(__file__).with_name('dataset.json'))
    parser.add_argument('--live', action='store_true')
    parser.add_argument('--input-price-per-million', type=float)
    parser.add_argument('--output-price-per-million', type=float)
    args = parser.parse_args()
    logging.disable(logging.CRITICAL)
    raw = args.dataset.read_bytes()
    dataset = json.loads(raw)
    cases = dataset['cases']
    if not 1 <= len(cases) <= 40 or len({c['id'] for c in cases}) != len(cases):
        raise ValueError('Invalid dataset cardinality or IDs')
    for case in cases:
        validate_case(case)
    if not args.live:
        print(json.dumps({'status': 'validated_only', 'cases': len(cases), 'human_review': dataset['human_review'],
                          'provider_calls': 0, 'dataset_sha256': hashlib.sha256(raw).hexdigest()}, indent=2))
        return
    service = GenerationService(temperature=0, operation_timeout=60, max_retries=1)
    directory = Path(__file__).with_name('runs') / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    directory.mkdir(parents=True, exist_ok=False)
    results = []
    try:
        for case in cases:
            started = time.perf_counter()
            try:
                result = verify_claim(case, service)
            except Exception as error:
                result = {'code': getattr(error, 'code', 'verification_failed'), 'latency_ms': round((time.perf_counter() - started) * 1000, 3)}
            result['id'] = case['id']
            results.append(result)
            # Bound this offline experiment to six sequential calls/minute.
            if case is not cases[-1]:
                time.sleep(max(0, 10 - (time.perf_counter() - started)))
        metrics = experiment_metrics(cases, results, args.input_price_per_million, args.output_price_per_million)
        report = {'model': service.model, 'dataset_sha256': hashlib.sha256(raw).hexdigest(),
                  'human_review': dataset['human_review'], 'results': results, 'metrics': metrics,
                  'decision': 'offline_only; no synchronous integration authorized by this small experiment'}
        (directory / 'results.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
        print(json.dumps({'result': str(directory / 'results.json'), 'metrics': metrics}, indent=2))
    finally:
        if service._client is not None:
            service._client.close()


if __name__ == '__main__':
    main()
