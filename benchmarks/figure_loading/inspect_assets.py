"""Read-only operator inspection and at most three private Storage sample downloads.

This does not impersonate a browser session or exercise production authentication.
No tokens, storage paths or provider bodies are saved in the timing report.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import time

from src.cloud.database import Database
from src.cloud.settings import Settings
from src.cloud.storage import Storage

ROOT = Path(__file__).parent


def main() -> None:
    settings = Settings.from_env()
    snapshot = json.loads(next(Path('benchmarks/hybrid_retrieval_baseline/snapshots').glob('*.json')).read_text())
    owner = str(snapshot['document']['owner_id'])
    db = Database(settings.database_url)
    try:
        with db.transaction(owner) as conn:
            # Every query is read-only and scoped through the existing restricted role/RLS.
            papers = conn.execute("select d.id,d.original_filename,d.active_revision_id,count(*) as figures "
                "from researchlens.documents d join researchlens.document_elements e on e.revision_id=d.active_revision_id "
                "where d.ingestion_status='ready' and d.delete_requested_at is null and e.element_type='picture' "
                "and e.asset_key is not null group by d.id order by count(*) desc").fetchall()
            if not papers: raise RuntimeError('No READY figure corpus available')
            selected = papers[0]
            assets = conn.execute("select element_id,caption,page_no,asset_bucket,asset_key,asset_sha256,asset_size_bytes "
                "from researchlens.document_elements where revision_id=%s and element_type='picture' and asset_key is not null "
                "order by position", (selected['active_revision_id'],)).fetchall()
        metadata = {'document_id': str(selected['id']), 'revision_id': str(selected['active_revision_id']),
                    'filename': selected['original_filename'], 'figures': [
                        {k: a[k] for k in ['element_id','caption','page_no']} for a in assets]}
        (ROOT/'corpus.json').write_text(json.dumps(metadata, indent=2), encoding='utf-8')
        samples = []
        storage = Storage(settings, reuse_connections=True)
        try:
            for i, asset in enumerate(assets[:3]):
                begin = time.perf_counter()
                response = storage.request('GET', 'object/authenticated/'+asset['asset_bucket']+'/'+asset['asset_key'])
                content = response.content
                valid = len(content) == asset['asset_size_bytes'] and hashlib.sha256(content).hexdigest() == asset['asset_sha256']
                samples.append({'status': response.status_code, 'latency_ms': (time.perf_counter()-begin)*1000,
                    'bytes':len(content), 'hash_valid':valid,
                    'headers':{k:response.headers.get(k) for k in ['retry-after','cf-cache-status','cache-control','server-timing']}})
                if valid: (ROOT/f'sample_{i}.png').write_bytes(content)
        finally: storage.close()
        report = {'read_only_operator_access':True, 'authenticated_browser_test':False,
                  'papers':[{k:str(v) for k,v in p.items()} for p in papers], 'storage_samples':samples}
        with (ROOT/'storage_measurements.json').open('x', encoding='utf-8') as f: json.dump(report,f,indent=2)
        print({'papers':len(papers),'largest_figure_count':selected['figures'], 'samples':samples})
    finally: db.pool.close()


if __name__ == '__main__': main()
