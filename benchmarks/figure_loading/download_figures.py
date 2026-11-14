"""Download the inspected READY revision's figure corpus, read-only, for local UI validation."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import time
from src.cloud.database import Database
from src.cloud.settings import Settings
from src.cloud.storage import Storage


def main() -> None:
    root = Path(__file__).parent
    corpus = json.loads((root/'corpus.json').read_text())
    snapshot = json.loads(next(Path('benchmarks/hybrid_retrieval_baseline/snapshots').glob('*.json')).read_text())
    settings = Settings.from_env()
    db = Database(settings.database_url)
    try:
        with db.transaction(str(snapshot['document']['owner_id'])) as conn:
            rows = conn.execute("select e.element_id,e.asset_key,e.asset_size_bytes,e.asset_sha256 "
                "from researchlens.document_elements e join researchlens.documents d on d.active_revision_id=e.revision_id "
                "where d.id=%s and d.active_revision_id=%s and d.ingestion_status='ready' and d.delete_requested_at is null "
                "and e.element_type='picture' and e.asset_key is not null order by e.position",
                (corpus['document_id'],corpus['revision_id'])).fetchall()
        folder = root/'assets'; folder.mkdir(exist_ok=True)
        samples = []
        storage = Storage(settings, reuse_connections=True)
        try:
            for row in rows:
                target = folder/(row['element_id']+'.png')
                if target.exists(): continue
                started = time.perf_counter()
                data = storage.get('research-assets',row['asset_key'])
                if len(data)!=row['asset_size_bytes'] or hashlib.sha256(data).hexdigest()!=row['asset_sha256']:
                    raise RuntimeError('Image integrity check failed')
                with target.open('xb') as f: f.write(data)
                samples.append({'element_id':row['element_id'],'latency_ms':(time.perf_counter()-started)*1000,'bytes':len(data),'status':200})
        finally: storage.close()
        with (root/'corpus_download_measurements.json').open('x',encoding='utf-8') as f: json.dump(samples,f,indent=2)
        print({'figures':len(samples),'bytes':sum(s['bytes'] for s in samples),
               'average_storage_ms':sum(s['latency_ms'] for s in samples)/len(samples) if samples else None})
    finally: db.pool.close()


if __name__ == '__main__': main()
