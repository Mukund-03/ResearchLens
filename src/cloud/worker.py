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
from src.cloud.codec import content_hash_policy,decode_chunks,decode_document,digest,float32_vectors,validate_chunk_positions
from src.cloud.database import Database, DatabaseFailure, database_error_metadata
from src.cloud.isolation import parse_isolated
from src.cloud.settings import ConfigurationError, Settings
from src.cloud.storage import Storage
from src.embeddings import JinaEmbeddingService, RateLimitConfig, RollingWindowRateLimiter
from src.models import ChunkingConfig, TextChunk
from src.storage import LocalVectorStore
from src.validation import validate_chunks
from src.cloud.parser_security import cleanup_staging, staging_directory, read_staged_asset
from src.provider_policy import operation_budget, current_budget
from src.observability import safe_event, configure_logging, ingestion_checkpoint_context, ingestion_error_message, exception_operation

logger=logging.getLogger(__name__)

class VectorCheckpointError(ValueError):
    code = 'database_checkpoint_mismatch'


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
        stage=[1,0.05,'Loading ingestion checkpoint']
        operation='database.job_progress'
        snapshot=None
        revision_id=None
        checkpoint='none'
        def heartbeat() -> None:
            next_heartbeat=time.monotonic()+25
            while not cancelled.wait(0.25):
                if self.stop.is_set():cancelled.set();return
                if time.monotonic()<next_heartbeat:continue
                try:self.progress(job,*stage)
                except Exception:cancelled.set()
                next_heartbeat=time.monotonic()+25
        thread=threading.Thread(target=heartbeat,daemon=True)
        try:
            self.progress(job,*stage)
            thread.start()
            operation='database.job_snapshot'
            snapshot=self.db.rpc('job_snapshot',(job['id'],job['lease_token']))
            if snapshot is None:
                operation='parser.create_staging_directory'
                with staging_directory(self.settings.parser_staging_root) as directory:
                    operation='database.job_progress'
                    stage[:]=[1,0.05,'Downloading PDF'];self.progress(job,*stage)
                    operation='storage.download_source'
                    with self.db.transaction() as conn:
                        Database.call(conn,'lock_document_storage',(job['id'],job['lease_token']))
                        content=self.storage.get(job['source_bucket'],job['source_key'])
                    if len(content)!=job['size_bytes'] or hashlib.sha256(content).hexdigest()!=job['sha256']:
                        raise ValueError('Stored source checksum mismatch')
                    (directory/'source.pdf').write_bytes(content)
                    operation='database.job_progress'
                    stage[:]=[2,0.2,'Parsing with Docling']
                    self.progress(job,*stage)
                    operation='parser.parse_isolated'
                    payload=parse_isolated(directory,job['original_filename'],self.settings,cancelled)
                    if cancelled.is_set():raise RuntimeError('Job cancelled')
                    operation='validate_parser_chunk_positions'
                    validate_chunk_positions(payload['chunks'])
                    revision=str(uuid4())
                    revision_id=revision
                    payload['id']=revision
                    payload['runtime_fingerprint']={'docling':version('docling'),'docling-core':version('docling-core'),'pipeline':'researchlens-cloud-v2',
                        'chunk_policy':'phase3-v2','content_hash_policy':payload.pop('content_hash_policy','legacy-v1'),
                        'chunking_diagnostics':payload.pop('chunking_diagnostics',{})}
                    payload['chunk_config_hash']=ChunkingConfig().compute_config_hash()
                    payload['index_key']=LocalVectorStore.compute_cache_key(None,payload['content_hash'],payload['chunk_config_hash'],self.embeddings.get_model_name(),1024)
                    for row in payload['chunks']:
                        row['embedding_input_hash']=hashlib.sha256(TextChunk.from_dict(row).get_embedding_text().encode()).hexdigest()
                    operation='prepare_asset_references'
                    for row in payload['elements']:
                        asset=row.pop('asset_file',None)
                        if asset:
                            if asset != row['element_id']+'.png':raise ValueError('Parser asset identity mismatch')
                            image=read_staged_asset(directory,asset,self.settings.max_asset_bytes)
                            row.update(asset_bucket='research-assets',asset_key=f"{job['owner_id']}/{job['id']}/{revision}/{row['element_id']}.png",
                                asset_mime_type='image/png',asset_sha256=hashlib.sha256(image).hexdigest(),asset_size_bytes=len(image))
                    # Verify codec/hash parity before saving anything.
                    operation='validate_parsed_document'
                    decode_document(payload,payload['elements'])
                    operation='database.job_progress'
                    stage[:]=[3,0.45,'Persisting document data']
                    self.progress(job,*stage)
                    operation='database.job_parse'
                    self.db.rpc('job_parse',(job['id'],job['lease_token'],Jsonb(payload)))
                    checkpoint='created'
                    # References are durable before uploads: retry can recreate missing assets.
                    operation='storage.upload_assets'
                    for row in payload['elements']:
                        if row.get('asset_key'):
                            with self.db.transaction() as conn:
                                Database.call(conn,'lock_document_storage',(job['id'],job['lease_token']))
                                self.storage.put('research-assets',row['asset_key'],read_staged_asset(directory,row['element_id']+'.png',self.settings.max_asset_bytes),'image/png')
                operation='database.job_snapshot'
                snapshot=self.db.rpc('job_snapshot',(job['id'],job['lease_token']))
            else:
                checkpoint='existing'
            if snapshot is None:raise ValueError('Missing persisted revision')
            revision=snapshot['revision']
            revision_id=str(revision['id'])
            # Recovery is persistence stage 3; it does not download/reparse the PDF
            # when its checkpoint and referenced assets are intact.
            operation='database.job_progress'
            stage[:]=[3,0.45,'Recovering persisted document data' if checkpoint=='existing' else 'Validating persisted document data']
            self.progress(job,*stage)
            safe_event(logger,'ingestion_checkpoint_loaded',job_id=str(job.get('ingestion_task_id',job['id'])),document_id=str(job['id']),
                       revision_id=revision_id,stage=stage[0],stage_name=stage[2],checkpoint=checkpoint,
                       retry_count=max(0,job.get('attempt_count',1)-1),**ingestion_checkpoint_context(snapshot))
            operation='decode_checkpoint_chunks'
            chunks=decode_chunks(snapshot['chunks'])
            # A failed upload after parse checkpoint must be recovered before indexing.
            operation='verify_or_recover_assets'
            self.ensure_assets(job,snapshot,cancelled)
            operation='decode_checkpoint_document'
            document=decode_document(revision,snapshot['elements'])
            from src.chunker import chunker_for_revision
            operation='validate_checkpoint_chunks'
            validate_chunks(chunks)
            operation='validate_checkpoint_chunk_parity'
            if [c.to_dict() for c in chunks]!=[c.to_dict() for c in chunker_for_revision(revision).chunk(document)]:
                raise ValueError('Persisted chunk parity mismatch')
            vectors=[]
            rows=snapshot['chunks']
            for start in range(0,len(chunks),50):
                if cancelled.is_set() or self.stop.is_set():raise RuntimeError('Job cancelled')
                selected=[(i,chunks[i]) for i in range(start,min(start+50,len(chunks))) if rows[i]['embedding'] is None]
                operation='database.job_progress'
                stage[:]=[4,0.65+0.3*start/len(chunks),'Generating Jina embeddings'];self.progress(job,*stage)
                if selected:
                    operation='jina.embed_documents'
                    with operation_budget(90,cancelled):
                        embedded=self.embeddings.embed_documents([c.get_embedding_text() for _,c in selected])
                        operation='validate_embedding_batch'
                        batch=float32_vectors(embedded)
                    payload=[{'chunk_id':c.chunk_id,'vector':json.dumps(vector,allow_nan=False)} for (_,c),vector in zip(selected,batch)]
                    if len(batch)!=len(selected):raise ValueError('Embedding batch count mismatch')
                    operation='database.job_vectors'
                    self.persist_vectors(job,snapshot,payload,cancelled)
                # Reload validates checkpoint mappings and pgvector round trips.
            operation='database.job_snapshot'
            snapshot=self.db.rpc('job_snapshot',(job['id'],job['lease_token']))
            operation='validate_checkpoint_vectors'
            vectors=float32_vectors([json.loads(c['embedding']) for c in snapshot['chunks']])
            if cancelled.is_set() or self.stop.is_set():raise RuntimeError('Job cancelled')
            if current_budget.get() is not None:current_budget.get().remaining()
            operation='database.job_progress'
            stage[:]=[5,0.98,'Publishing validated revision'];self.progress(job,*stage)
            operation='database.job_publish'
            self.db.rpc('job_publish',(job['id'],job['lease_token'],str(revision['id']),digest([c.to_dict() for c in chunks]),digest(vectors)))
            safe_event(logger,'ingestion_finished',job_id=str(job.get('ingestion_task_id',job['id'])),document_id=str(job['id']),revision_id=revision_id,
                       stage=5,stage_name='Ready',outcome='ready',checkpoint=checkpoint,count=len(chunks),duration=time.monotonic()-started)
        except Exception as error:
            safe_event(logger,'ingestion_failed',level=logging.ERROR,job_id=str(job.get('ingestion_task_id',job['id'])),document_id=str(job['id']),stage=stage[0],
                       revision_id=revision_id,stage_name=stage[2],operation=getattr(error,'database_operation',operation),source_operation=exception_operation(error),
                       code=getattr(error,'code','ingestion_validation_failed'),error_type=type(error).__name__,error_message=ingestion_error_message(error),
                       retry_count=max(0,job.get('attempt_count',1)-1),checkpoint=checkpoint,
                       duration=time.monotonic()-started,**ingestion_checkpoint_context(snapshot),**database_error_metadata(error))
            try:self.db.rpc('job_fail',(job['id'],job['lease_token']))
            except Exception:safe_event(logger,'job_checkpoint_failed',level=logging.ERROR,document_id=str(job['id']),code='lease_or_database_unavailable')
        finally:
            cancelled.set()
            if thread.ident is not None:thread.join(timeout=30)

    def persist_vectors(self,job: dict,snapshot: dict,payload: list[dict],cancelled: threading.Event) -> None:
        """Keep one validated Jina batch alive through at most two database retries.

        job_snapshot and job_vectors both assert the current lease under SQL locks.
        Every retry reconciles committed vectors first, including lost commit ACKs.
        Asset checks belong to this ingestion attempt; unchanged checkpoint metadata
        permits retrying persistence without repeating Storage reads.
        """
        def manifest(checkpoint: dict) -> str:
            return digest({'revision':checkpoint['revision'],'elements':checkpoint['elements'],
                           'chunks':[{k:v for k,v in row.items() if k!='embedding'} for row in checkpoint['chunks']]})

        revision_id=str(snapshot['revision']['id'])
        expected_manifest=manifest(snapshot)
        expected_vectors={item['chunk_id']:json.loads(item['vector']) for item in payload}
        if len(expected_vectors)!=len(payload):raise VectorCheckpointError('Duplicate vector batch identifiers')
        for row in snapshot['chunks']:
            if row['chunk_id'] in expected_vectors:
                chunk=TextChunk.from_dict({**row,'document_id':row['domain_document_id']})
                if hashlib.sha256(chunk.get_embedding_text().encode()).hexdigest()!=row['embedding_input_hash']:
                    raise VectorCheckpointError('Embedding input mismatch')
        pending=payload
        reconcile=False
        def reconcile_checkpoint() -> list[dict]:
            recovered=self.db.rpc('job_snapshot',(job['id'],job['lease_token']))
            budget.remaining()
            if (recovered is None or str(recovered['revision']['id'])!=revision_id
                or recovered['revision']['state']!='building' or manifest(recovered)!=expected_manifest):
                raise VectorCheckpointError('Vector retry checkpoint changed')
            rows={row['chunk_id']:row for row in recovered['chunks']}
            missing=[]
            for item in payload:
                stored=rows[item['chunk_id']]['embedding']
                if stored is None:
                    missing.append(item)
                else:
                    value=json.loads(stored) if isinstance(stored,str) else stored
                    if float32_vectors([value])[0]!=expected_vectors[item['chunk_id']]:
                        raise VectorCheckpointError('Persisted vector differs from generated batch')
            return missing

        with operation_budget(90,cancelled) as budget:
            for attempt in range(3):
                if self.stop.is_set() or cancelled.is_set():raise RuntimeError('Job cancelled')
                budget.remaining()
                try:
                    if reconcile:
                        # A failed reconciliation consumes the same bounded retry
                        # allowance; never write using a stale/unverified snapshot.
                        pending=reconcile_checkpoint()
                        if not pending:return
                    if self.stop.is_set() or cancelled.is_set():raise RuntimeError('Job cancelled')
                    budget.remaining()
                    self.db.rpc('job_vectors',(job['id'],job['lease_token'],revision_id,Jsonb(pending)))
                    budget.remaining()
                    return
                except DatabaseFailure as error:
                    if not error.retryable:raise
                    if attempt==2:
                        # One final read can resolve a lost commit ACK without a
                        # fourth write or an unnecessary durable-job restart.
                        if error.phase=='commit':
                            if self.stop.is_set() or cancelled.is_set():raise RuntimeError('Job cancelled')
                            budget.remaining()
                            if not reconcile_checkpoint():return
                        raise
                    reconcile=True
                    safe_event(logger,'vector_persistence_retry',level=logging.WARNING,
                               document_id=str(job['id']),revision_id=revision_id,
                               operation=getattr(error,'database_operation','database.job_vectors'),
                               code=error.code,persistence_retry_count=attempt+1,count=len(pending),
                               **database_error_metadata(error))
                    budget.sleep(0.5*2**attempt)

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
            reparsed=decode_document(parsed,parsed['elements'])
            if reparsed.compute_content_hash(policy=content_hash_policy(snapshot['revision']))!=snapshot['revision']['content_hash']:
                raise ValueError('Reparsed content differs; cannot resume')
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
        try:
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
        finally:
            self.db.close()
            self.storage.close()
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
