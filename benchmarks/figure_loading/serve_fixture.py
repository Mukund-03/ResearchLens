"""Loopback-only ASGI fixture using production image admission and real exported PNGs.

Authentication, ownership data and the 150ms Storage delay are explicitly mocked.
Never point a production server at this app.
"""
from __future__ import annotations
import json
import logging
from pathlib import Path
import threading
import time
from types import SimpleNamespace

from fastapi import HTTPException
from src.api.auth import Principal, require_user
from src.api.main import create_app
from src.api.state import get_app_state

logging.getLogger('httpx').setLevel(logging.WARNING)
root = Path(__file__).parent
corpus = json.loads((root/'corpus.json').read_text())
lock = threading.Lock()
stats = {'requests':0,'active':0,'max_active':0,'latencies_ms':[]}


def read_asset(document_id: str, element_id: str, revision_id: str | None = None) -> bytes:
    if document_id != corpus['document_id']:
        raise HTTPException(404,'Document unavailable')
    source = element_id.split('_stress')[0]
    if source not in {e['element_id'] for e in corpus['figures']}:
        raise HTTPException(404,'Image unavailable')
    started = time.perf_counter()
    with lock:
        stats['requests'] += 1; stats['active'] += 1
        stats['max_active'] = max(stats['max_active'], stats['active'])
    try:
        time.sleep(0.15)
        return (root/'assets'/(source+'.png')).read_bytes()
    finally:
        with lock:
            stats['active'] -= 1
            stats['latencies_ms'].append((time.perf_counter()-started)*1000)


user = Principal('11111111-1111-4111-8111-111111111111', 'fixture', {}, {})
app = create_app()
app.dependency_overrides[require_user] = lambda: user
app.dependency_overrides[get_app_state] = lambda: SimpleNamespace(user=user, read_asset=read_asset)


@app.get('/fixture/metrics')
def metrics() -> dict:
    with lock:
        return dict(stats)


@app.post('/fixture/reset')
def reset() -> dict:
    with lock:
        if stats['active']: raise HTTPException(409,'Wait for fixture work')
        stats.update(requests=0,active=0,max_active=0,latencies_ms=[])
    return {'reset':True}


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app,host='127.0.0.1',port=8766,log_level='warning')
