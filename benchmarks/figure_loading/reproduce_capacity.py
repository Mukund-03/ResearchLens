"""Offline HTTP admission reproduction; no real authentication or Storage calls."""
from __future__ import annotations
import argparse
import asyncio
import json
from pathlib import Path
import threading
import time
from types import SimpleNamespace

import httpx
from src.api.auth import Principal, require_user
from src.api.main import create_app
from src.api.state import get_app_state


async def run(count: int, concurrency: int) -> dict:
    active = maximum = 0
    lock = threading.Lock()

    def read_asset(document_id: str, element_id: str) -> bytes:
        nonlocal active, maximum
        with lock:
            active += 1
            maximum = max(maximum, active)
        time.sleep(0.15)  # Controlled upstream delay, not a Supabase measurement.
        with lock:
            active -= 1
        return b'image-fixture'

    user = Principal('11111111-1111-4111-8111-111111111111', 'fixture', {}, {})
    app = create_app()
    app.dependency_overrides[require_user] = lambda: user
    app.dependency_overrides[get_app_state] = lambda: SimpleNamespace(user=user, read_asset=read_asset)
    gate = asyncio.Semaphore(concurrency)
    started = time.perf_counter()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://fixture') as client:
        async def request(i: int) -> dict:
            async with gate:
                begin = time.perf_counter()
                r = await client.get(f'/api/documents/paper/figures/elem_{i}/image')
                return {'status': r.status_code, 'retry_after': r.headers.get('retry-after'),
                        'detail': r.json() if r.status_code != 200 else None,
                        'latency_ms': (time.perf_counter()-begin)*1000}
        results = await asyncio.gather(*(request(i) for i in range(count)))
    return {'fixture': True, 'requests': count, 'client_concurrency': concurrency,
            'max_backend_image_work': maximum, 'elapsed_ms': (time.perf_counter()-started)*1000,
            'responses': results, 'status_counts': {str(s): sum(r['status']==s for r in results) for s in sorted({r['status'] for r in results})}}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', required=True)
    parser.add_argument('--count', type=int, default=100)
    parser.add_argument('--concurrency', type=int, default=100)
    args = parser.parse_args()
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    result = asyncio.run(run(args.count, args.concurrency))
    with output.open('x', encoding='utf-8') as stream:
        json.dump(result, stream, indent=2)
    print({k:v for k,v in result.items() if k!='responses'})
