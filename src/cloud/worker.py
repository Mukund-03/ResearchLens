"""One durable PostgreSQL-claimed ingestion worker. Run independently of FastAPI."""
from __future__ import annotations
import hashlib
import json
import logging
import threading
import time
from importlib.metadata import version
from pathlib import Path
from uuid import uuid4
import httpx
from psycopg.types.json import Jsonb
from src.cloud.codec import decode_chunks,decode_document,digest,float32_vectors,validate_chunk_positions
from src.cloud.database import Database
from src.cloud.isolation import parse_isolated
from src.cloud.settings import ConfigurationError, Settings
from src.cloud.storage import Storage
from src.embeddings import JinaEmbeddingService, RateLimitConfig, RollingWindowRateLimiter
from src.models import ChunkingConfig, TextChunk
from src.storage import LocalVectorStore
from src.validation import validate_chunks
from src.cloud.parser_security import cleanup_staging, staging_directory, read_staged_asset
from src.provider_policy import operation_budget, current_budget
from src.observability import safe_event, configure_logging

logger=logging.getLogger(__name__)

class Worker:
    def __init__(self,settings: Settings) -> None:
        settings.require_worker()
        self.settings=settings
        self.db=Database(settings.worker_database_url,'researchlens_worker',pool_size=2)
        self.storage=Storage(settings)
        rate=RateLimitConfig(requests_per_minute=75,tokens_per_minute=75000,max_batch_tokens=30000,safety_margin_tokens=2000)
        self.embeddings=JinaEmbeddingService(rate_limit_config=rate,rate_limiter=RollingWindowRateLimiter(rate))
        self.stop=threading.Event()

    def progress(self,job: dict,stage: int,value: float,message: str) -> None:
        self.db.rpc('job_progress',(job['id'],job['lease_token'],stage,value,message))

    def ingest(self,job: dict) -> None:
        with operation_budget(self.settings.ingestion_timeout,self.stop):
            self._ingest(job)

    def _ingest(self,job: dict) -> None:
        started=time.monotonic()
        cancelled=threading.Event()
        stage=[1,0.05,'Downloading PDF']
        def heartbeat() -> None:
            next_heartbeat=time.monotonic()+25
            while not cancelled.wait(0.25):
                if self.stop.is_set():cancelled.set();return
                if time.monotonic()<next_heartbeat:continue
                try:self.progress(job,*stage)
                except Exception:cancelled.set()
                next_heartbeat=time.monotonic()+25
        self.progress(job,*stage)
        thread=threading.Thread(target=heartbeat,daemon=True);thread.start()
        try:
            snapshot=self.db.rpc('job_snapshot',(job['id'],job['lease_token']))
            if snapshot is None:
                with staging_directory(self.settings.parser_staging_root) as directory:
                    with self.db.transaction() as conn:
                        Database.call(conn,'lock_document_storage',(job['id'],job['lease_token']))
                        content=self.storage.get(job['source_bucket'],job['source_key'])
                    if len(content)!=job['size_bytes'] or hashlib.sha256(content).hexdigest()!=job['sha256']:
                        raise ValueError('Stored source checksum mismatch')
                    (directory/'source.pdf').write_bytes(content)
                    stage[:]=[2,0.2,'Parsing with Docling']
                    self.progress(job,*stage)
                    payload=parse_isolated(directory,job['original_filename'],self.settings,cancelled)
                    if cancelled.is_set():raise RuntimeError('Job cancelled')
                    validate_chunk_positions(payload['chunks'])
                    revision=str(uuid4())
                    payload['id']=revision
                    payload['runtime_fingerprint']={'docling':version('docling'),'docling-core':version('docling-core'),'pipeline':'researchlens-cloud-v2',
                        'chunk_policy':'phase3-v2','chunking_diagnostics':payload.pop('chunking_diagnostics',{})}
                    payload['chunk_config_hash']=ChunkingConfig().compute_config_hash()
                    payload['index_key']=LocalVectorStore.compute_cache_key(None,payload['content_hash'],payload['chunk_config_hash'],self.embeddings.get_model_name(),1024)
                    for row in payload['chunks']:
                        row['embedding_input_hash']=hashlib.sha256(TextChunk.from_dict(row).get_embedding_text().encode()).hexdigest()
                    for row in payload['elements']:
                        asset=row.pop('asset_file',None)
                        if asset:
                            if asset != row['element_id']+'.png':raise ValueError('Parser asset identity mismatch')
                            image=read_staged_asset(directory,asset,self.settings.max_asset_bytes)
                            row.update(asset_bucket='research-assets',asset_key=f"{job['owner_id']}/{job['id']}/{revision}/{row['element_id']}.png",
                                asset_mime_type='image/png',asset_sha256=hashlib.sha256(image).hexdigest(),asset_size_bytes=len(image))
                    # Verify codec/hash parity before saving anything.
                    decode_document(payload,payload['elements'])
                    stage[:]=[3,0.45,'Persisting document data']
                    self.progress(job,*stage)
                    self.db.rpc('job_parse',(job['id'],job['lease_token'],Jsonb(payload)))
                    # References are durable before uploads: retry can recreate missing assets.
                    for row in payload['elements']:
                        if row.get('asset_key'):
                            with self.db.transaction() as conn:
                                Database.call(conn,'lock_document_storage',(job['id'],job['lease_token']))
                                self.storage.put('research-assets',row['asset_key'],read_staged_asset(directory,row['element_id']+'.png',self.settings.max_asset_bytes),'image/png')
                snapshot=self.db.rpc('job_snapshot',(job['id'],job['lease_token']))
            if snapshot is None:raise ValueError('Missing persisted revision')
            revision=snapshot['revision']
            chunks=decode_chunks(snapshot['chunks'])
            # A failed upload after parse checkpoint must be recovered before indexing.
            self.ensure_assets(job,snapshot,cancelled)
            document=decode_document(revision,snapshot['elements'])
            from src.chunker import chunker_for_revision
            validate_chunks(chunks)
            if [c.to_dict() for c in chunks]!=[c.to_dict() for c in chunker_for_revision(revision).chunk(document)]:
                raise ValueError('Persisted chunk parity mismatch')
            vectors=[]
            rows=snapshot['chunks']
            for start in range(0,len(chunks),50):
                if cancelled.is_set() or self.stop.is_set():raise RuntimeError('Job cancelled')
                selected=[(i,chunks[i]) for i in range(start,min(start+50,len(chunks))) if rows[i]['embedding'] is None]
                stage[:]=[4,0.65+0.3*start/len(chunks),'Generating Jina embeddings'];self.progress(job,*stage)
                if selected:
                    with operation_budget(90,cancelled):
                        batch=float32_vectors(self.embeddings.embed_documents([c.get_embedding_text() for _,c in selected]))
                    payload=[{'chunk_id':c.chunk_id,'vector':json.dumps(vector,allow_nan=False)} for (_,c),vector in zip(selected,batch)]
                    if len(batch)!=len(selected):raise ValueError('Embedding batch count mismatch')
                    self.db.rpc('job_vectors',(job['id'],job['lease_token'],str(revision['id']),Jsonb(payload)))
                # Reload validates checkpoint mappings and pgvector round trips.
            snapshot=self.db.rpc('job_snapshot',(job['id'],job['lease_token']))
            vectors=float32_vectors([json.loads(c['embedding']) for c in snapshot['chunks']])
            if cancelled.is_set() or self.stop.is_set():raise RuntimeError('Job cancelled')
            if current_budget.get() is not None:current_budget.get().remaining()
            self.db.rpc('job_publish',(job['id'],job['lease_token'],str(revision['id']),digest([c.to_dict() for c in chunks]),digest(vectors)))
            safe_event(logger,'ingestion_finished',job_id=str(job.get('ingestion_task_id',job['id'])),document_id=str(job['id']),stage=5,outcome='ready',duration=time.monotonic()-started)
        except Exception as error:
            safe_event(logger,'ingestion_failed',level=logging.ERROR,job_id=str(job.get('ingestion_task_id',job['id'])),document_id=str(job['id']),stage=stage[0],
                       code=getattr(error,'code','ingestion_validation_failed'),error_type=type(error).__name__,duration=time.monotonic()-started)
            try:self.db.rpc('job_fail',(job['id'],job['lease_token']))
            except Exception:safe_event(logger,'job_checkpoint_failed',level=logging.ERROR,document_id=str(job['id']),code='lease_or_database_unavailable')
        finally:
            cancelled.set();thread.join(timeout=30)

    def ensure_assets(self,job: dict,snapshot: dict,cancelled: threading.Event) -> None:
        missing=[]
        for row in snapshot['elements']:
            if not row.get('asset_key'):continue
            try:
                with self.db.transaction() as conn:
                    Database.call(conn,'lock_document_storage',(job['id'],job['lease_token']))
                    content=self.storage.get(row['asset_bucket'],row['asset_key'])
                if hashlib.sha256(content).hexdigest()!=row['asset_sha256']:missing.append(row)
            except Exception:missing.append(row)
        if not missing:return
        # Reparse only when durable referenced assets are absent; embeddings remain reusable.
        with staging_directory(self.settings.parser_staging_root) as directory:
            with self.db.transaction() as conn:
                Database.call(conn,'lock_document_storage',(job['id'],job['lease_token']))
                content=self.storage.get(job['source_bucket'],job['source_key'])
            (directory/'source.pdf').write_bytes(content)
            if len(content)!=job['size_bytes'] or hashlib.sha256(content).hexdigest()!=job['sha256']:
                raise ValueError('Stored source checksum mismatch')
            parsed=parse_isolated(directory,job['original_filename'],self.settings,cancelled)
            if parsed['content_hash']!=snapshot['revision']['content_hash']:raise ValueError('Reparsed content differs; cannot resume')
            for row in missing:
                image=read_staged_asset(directory,row['element_id']+'.png',self.settings.max_asset_bytes)
                if hashlib.sha256(image).hexdigest()!=row['asset_sha256']:raise ValueError('Reparsed asset differs; cannot resume')
                with self.db.transaction() as conn:
                    Database.call(conn,'lock_document_storage',(job['id'],job['lease_token']))
                    self.storage.put(row['asset_bucket'],row['asset_key'],image,'image/png')

    def cleanup(self) -> None:
        candidates=self.db.rpc('cleanup_candidates')
        for doc in candidates['documents']:
            with self.db.transaction() as conn:
                Database.call(conn,'lock_cleanup_document',(doc['id'],))
                prefix=f"{doc['owner_id']}/{doc['id']}"
                self.storage.delete_prefix('research-assets',prefix)
                self.storage.delete_prefix('research-pdfs',prefix)
                Database.call(conn,'cleanup_document',(doc['id'],))
        for account in candidates['accounts']:
            self.storage.delete_prefix('profile-avatars',str(account['user_id']))
            self.db.rpc('cleanup_account',(account['user_id'],))
            key=self.settings.secret_key
            headers={'apikey':key}
            if key.startswith('eyJ'):headers['Authorization']='Bearer '+key
            with httpx.Client(timeout=20,follow_redirects=False) as client:
                result=client.delete(self.settings.supabase_url+'/auth/v1/admin/users/'+str(account['user_id']),headers=headers)
            if result.status_code not in (200,204,404):raise RuntimeError('Native Auth deletion failed; marker retained for retry')
        self.db.rpc('retention_cleanup')

    def sweep_orphaned_avatars(self) -> None:
        """Maintenance sweep for orphaned avatar objects left by crashed uploads; execute only when explicitly scheduled."""
        for candidate in self.db.rpc('avatar_cleanup_candidates'):
            if candidate.get('deleting'):
                continue
            with self.db.transaction() as conn:
                profile = Database.call(conn, 'lock_avatar_cleanup', (candidate['user_id'],))
                objects = self.storage.list_objects('profile-avatars', str(candidate['user_id']))
                self.storage.remove('profile-avatars', [key for key in objects if key != profile.get('avatar_path')])

    def run(self) -> None:
        cleanup_staging(self.settings.parser_staging_root)
        while not self.stop.is_set():
            try:
                try:self.cleanup()
                except Exception:safe_event(logger,'cleanup_pending',level=logging.ERROR,code='cleanup_failed')
                job=self.db.rpc('claim_job')
                if job:self.ingest(job)
                else:self.stop.wait(5)
            except Exception:
                safe_event(logger,'worker_cycle_failed',level=logging.ERROR,code='database_or_worker_unavailable');self.stop.wait(10)
        self.db.close()
        if getattr(self.embeddings,'_client',None) is not None:self.embeddings._client.close()

def main() -> None:
    import signal
    logging.basicConfig(level=logging.INFO)
    configure_logging()
    try:
        worker=Worker(Settings.from_env())
    except ConfigurationError as exc:
        raise SystemExit(str(exc)) from None
    for name in ('SIGINT','SIGTERM'):
        signal.signal(getattr(signal,name),lambda *_:worker.stop.set())
    worker.run()

if __name__=='__main__':main()
