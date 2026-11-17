"""Owner-scoped PostgreSQL adapters preserve existing route/domain contracts."""
from __future__ import annotations
import asyncio
import csv
import hashlib
import io
import re
import threading
from datetime import datetime, timezone
from typing import Any, AsyncGenerator
from uuid import UUID, uuid4
from fastapi import HTTPException
from psycopg.types.json import Jsonb
from src.api.auth import Principal
from src.api.state import DocumentRecord, TaskRecord
from src.cloud.codec import decode_document, decode_index
from src.cloud.database import Database
from src.cloud.runtime import Runtime
from src.cloud.storage import Storage
from src.embeddings import JinaEmbeddingService, RateLimitConfig
from src.evaluation import EvaluationStore, EvaluationRun, EvaluationRecord, parse_relevance_label, validated_csv_rows, validate_csv_reference
from src.generation import GenerationService
from src.parser import DoclingParser
from src.retrieval import SemanticRetrievalService
from src.storage import LocalVectorStore
from src.usage import UsageRecord, UsageStore


def uuid_or_none(value: str) -> str | None:
    try: return str(UUID(value))
    except (ValueError, TypeError): return None


class CloudVectorStore:
    compute_cache_key = LocalVectorStore.compute_cache_key
    def __init__(self, state: CloudState, document_id: str, revision_id: str) -> None:
        self.state, self.document_id, self.revision_id = state,document_id,revision_id

    def load(self, doc_id: str, cache_key: str) -> tuple | None:
        data = self.state.snapshot(self.document_id)
        if not data or str(data['revision']['id']) != self.revision_id or data['revision']['index_key'] != cache_key:
            return None
        if doc_id not in (self.document_id,data['revision']['parse_metadata']['filename']):
            return None
        return decode_index(data['revision'], data['chunks'])

    def has_cache(self, doc_id: str, cache_key: str) -> bool:
        return self.load(doc_id,cache_key) is not None


class CloudUsageStore(UsageStore):
    def __init__(self, state: CloudState) -> None:
        self.state=state
        self.document_id: str | None = None
        self._lock=threading.RLock()
        self._appending=False

    def record_success(self, *args: Any, **kwargs: Any) -> UsageRecord:
        with self._lock:
            self._appending=True
            try:return super().record_success(*args,**kwargs)
            finally:self._appending=False

    def record_failure(self, *args: Any, **kwargs: Any) -> UsageRecord:
        with self._lock:
            self._appending=True
            try:return super().record_failure(*args,**kwargs)
            finally:self._appending=False

    def _load_records_locked(self) -> list[UsageRecord]:
        if self._appending:return []  # Fixed-purpose append, not a store reload.
        with self.state.db.transaction(self.state.user.user_id) as conn:
            rows=conn.execute('select * from researchlens.llm_usage_records order by timestamp,id').fetchall()
        return [UsageRecord.from_dict({**r,'id':str(r['id']),'timestamp':r['timestamp'].isoformat(),
                'cost_estimate_usd':float(r['cost_estimate_usd']) if r['cost_estimate_usd'] is not None else None}) for r in rows]

    def _save_records_locked(self, records: list[UsageRecord]) -> None:
        # Called by existing record_success/failure only; never rewrite global history.
        record=records[-1]
        record.id=str(uuid4())
        self.state.db.rpc('record_usage', (self.document_id,Jsonb(record.to_dict())), self.state.user.user_id)


class CloudEvaluationStore(EvaluationStore):
    def __init__(self,state: CloudState) -> None:
        self.state=state
        self._lock=threading.RLock()

    def _load_runs_locked(self) -> list[EvaluationRun]:
        with self.state.db.transaction(self.state.user.user_id) as conn:
            rows=conn.execute('select e.*,d.original_filename from researchlens.evaluation_runs e join researchlens.documents d on d.id=e.document_id order by e.created_at desc,e.id').fetchall()
        runs = [EvaluationRun.from_dict({**row,'run_id':str(row['id']),'document_id':str(row['document_id']),
            'timestamp':row['created_at'].isoformat(),'document_filename':row['original_filename'],
            'retrieval_config':row['retrieval_config'].get('description','')}) for row in rows]
        for run in runs:
            run.expected_chunk_id = run.records[0].expected_chunk_id if run.records else None
            for record in run.records:
                record.revision_id = run.revision_id
        return runs

    def compute_signature(self, document_id: str, query_text: str, chunk_ids: list[str]) -> str:
        data = self.state.snapshot(document_id)
        if not data:
            raise ValueError('Evaluation document unavailable')
        base = super().compute_signature(document_id, query_text, chunk_ids)
        return hashlib.sha256((base + str(data['revision']['id'])).encode()).hexdigest()

    def _save_runs_locked(self,runs: list[EvaluationRun]) -> None:
        run=runs[0]
        data=self.state.snapshot(run.document_id)
        if not data: raise HTTPException(404,'Document unavailable')
        chunks = {row['chunk_id']: row for row in data['chunks']}
        if run.expected_chunk_id and run.expected_chunk_id not in chunks:
            raise ValueError('Expected chunk is outside the evaluation revision')
        for record in run.records:
            row = chunks.get(record.chunk_id)
            if (row is None or record.document_id != run.document_id or record.passage_text != row['text']
                    or record.section_heading != (row.get('section_heading') or '')
                    or record.page_numbers != ', '.join(str(p) for p in (row.get('page_numbers') or [row.get('page_no')]))):
                raise ValueError('Evaluation evidence is outside the current document revision')
        run_id=str(uuid4())
        run.run_id=run_id
        run.revision_id = str(data['revision']['id'])
        for i,record in enumerate(run.records):
            record.run_id=run_id
            record.record_id=f'{run_id}_p{i+1:02d}'
            record.revision_id = run.revision_id
        payload=run.to_dict()
        payload['retrieval_config']={'description':'jina-embeddings-v5-text-small, 1024-dim, exact section-aware'}
        saved = self.state.db.rpc('save_evaluation',(run.document_id,str(data['revision']['id']),Jsonb(payload)),self.state.user.user_id)
        if saved and saved.get('id'):
            run.run_id = str(saved['id'])
            run.records = [EvaluationRecord.from_dict(row) for row in saved['records']]

    def update_record_label_direct(self,record_id: str,label: int | None) -> bool:
        label = parse_relevance_label(label)
        return bool(self.state.db.rpc('label_evaluation',(record_id,label),self.state.user.user_id))

    def import_from_csv(self,csv_content: str) -> tuple[int,int]:
        # CSV synchronizes labels on existing owned records only, never imports papers/data.
        if len(csv_content.encode())>1_000_000: raise HTTPException(413,'CSV exceeds 1 MB')
        owned={record.record_id: record for run in self.get_all_runs() for record in run.records}
        updates: list[tuple[str,int | None]]=[]
        for row in validated_csv_rows(csv_content):
            if len(updates)>=5000: raise HTTPException(413,'CSV row limit exceeded')
            if row.get('record_id') not in owned: raise HTTPException(400,'CSV contains unknown evaluation records')
            validate_csv_reference(row, owned[row['record_id']])
            value=(row.get('relevance_label') or '').strip()
            if value not in ('','0','1','2'): raise HTTPException(400,'Invalid relevance label')
            updates.append((row['record_id'],int(value) if value else None))
        with self.state.db.transaction(self.state.user.user_id) as conn:
            for key,label in updates:
                if not Database.call(conn,'label_evaluation',(key,label)): raise HTTPException(409,'Evaluation changed during import')
        return len(updates),0


class CloudState:
    def __init__(self,runtime: Runtime,user: Principal) -> None:
        self.runtime,self.db,self.user=runtime,runtime.db,user
        self.parser=DoclingParser(do_ocr=False,generate_page_images=True,do_table_structure=True)
        self.usage_store=CloudUsageStore(self)
        self.eval_store=CloudEvaluationStore(self)
        self._work_lock=threading.Lock()
        self._work_count=0
        self._closing=False
        self._embedding_service: JinaEmbeddingService | None=None
        self._generation_service: GenerationService | None=None

    def get_embedding_service(self) -> JinaEmbeddingService:
        if self._embedding_service is None:
            self._embedding_service=JinaEmbeddingService(rate_limit_config=self.runtime.query_rate_config,
                                                        rate_limiter=self.runtime.query_limiter)
        return self._embedding_service

    def begin_work(self) -> None:
        with self._work_lock:
            self._work_count+=1

    def end_work(self) -> None:
        with self._work_lock:
            self._work_count-=1
            if self._closing and self._work_count==0:
                self._close_clients()

    def _close_clients(self) -> None:
        for service in (self._embedding_service,self._generation_service):
            client=getattr(service,'_client',None)
            if client is not None: client.close()

    def close(self) -> None:
        with self._work_lock:
            self._closing=True
            if self._work_count==0:
                self._close_clients()

    def get_generation_service(self) -> GenerationService:
        if self._generation_service is None: self._generation_service=GenerationService(usage_store=self.usage_store)
        return self._generation_service

    def row(self,document_id: str, include_deleting: bool = False) -> dict | None:
        uid=uuid_or_none(document_id)
        if not uid: return None
        with self.db.transaction(self.user.user_id) as conn:
            row = conn.execute('select * from researchlens.documents where id=%s',(uid,)).fetchone()
            if not row: return None
            if not include_deleting and (row.get('delete_requested_at') is not None or row.get('ingestion_status') == 'deleting'):
                return None
            return row

    def snapshot(self,document_id: str) -> dict | None:
        uid=uuid_or_none(document_id)
        if not uid or not self.row(document_id): return None
        with self.db.transaction(self.user.user_id) as conn:
            doc=conn.execute('select * from researchlens.documents where id=%s and ingestion_status=\'ready\' and delete_requested_at is null',(uid,)).fetchone()
            if not doc or not doc['active_revision_id']: return None
            rev=conn.execute('select * from researchlens.document_revisions where id=%s and document_id=%s',(doc['active_revision_id'],uid)).fetchone()
            if not rev: return None
            elements=conn.execute('select * from researchlens.document_elements where revision_id=%s order by position',(rev['id'],)).fetchall()
            chunks=conn.execute('select *,embedding::text as embedding from researchlens.document_chunks where revision_id=%s order by position',(rev['id'],)).fetchall()
        return {'document':doc,'revision':rev,'elements':elements,'chunks':chunks}

    def get_document(self,document_id: str) -> DocumentRecord | None:
        row=self.row(document_id)
        if not row: return None
        data=self.snapshot(document_id)
        record=DocumentRecord(str(row['id']),row['original_filename'],b'',row['created_at'].isoformat())
        if data:
            document=decode_document(data['revision'],data['elements'])
            record.active_revision_id=str(data['revision']['id'])
            store=CloudVectorStore(self,document_id,str(data['revision']['id']))
            record.parsed_doc=document
            record.chunks,record.vectors,_=decode_index(data['revision'],data['chunks'])
            from src.chunker import chunker_for_revision
            record.retrieval_service=SemanticRetrievalService(self.get_embedding_service(),vector_store=store,
                chunker=chunker_for_revision(data['revision']))
        self.usage_store.document_id=str(row['id'])
        return record

    def get_task_by_document(self,document_id: str) -> TaskRecord | None:
        row=self.row(document_id, include_deleting=True)
        if not row: return None
        mapping={'failed':'error','deleting':'error','queued':'processing','pending_upload':'pending'}
        return TaskRecord(str(row['ingestion_task_id']),str(row['id']),row['original_filename'],
            stage=row['progress_stage'],progress=row['progress_value'],stage_name=row['progress_stage_name'],
            status=mapping.get(row['ingestion_status'],row['ingestion_status']),error=row['last_error'],details=row['progress_message'])

    async def subscribe_task_events(self,task_id: str) -> AsyncGenerator[dict[str,Any],None]:
        from src.api.execution import run_work
        def poll() -> TaskRecord | None:
            with self.db.transaction(self.user.user_id) as conn:
                row=conn.execute('select id from researchlens.documents where ingestion_task_id=%s',(task_id,)).fetchone()
            return self.get_task_by_document(str(row['id'])) if row else None
        for _ in range(300):
            task=await run_work('status',self.user.user_id,poll,self,timeout=20)
            if not task: return
            yield task.to_dict()
            if task.status in ('ready','error'): return
            await asyncio.sleep(1)

    def accept_upload(self,filename: str,content: bytes) -> dict:
        sha=hashlib.sha256(content).hexdigest()
        row=self.db.rpc('accept_document',(sha,filename,len(content)),self.user.user_id)
        if row['ingestion_status'] in ('failed','deleting'):
            raise HTTPException(409,'Existing analysis failed or is deleting. Use the library retry action.')
        if row['ingestion_status']=='pending_upload':
            try:
                with self.db.transaction(self.user.user_id) as conn:
                    current=Database.call(conn,'lock_document_storage',(row['id'],None))
                    if current['ingestion_status']=='pending_upload':
                        Storage(self.runtime.settings).put('research-pdfs',row['source_key'],content,'application/pdf')
                        Database.call(conn,'finish_upload',(row['id'],))
                    elif current['ingestion_status'] not in ('queued','processing','ready'):
                        raise HTTPException(409,'Document admission changed. Retry shortly.')
                    row['ingestion_status']=current['ingestion_status'] if current['ingestion_status']!='pending_upload' else 'queued'
            except Exception:
                # Conditional tombstone is race-safe: a concurrent successful
                # upload/queued job cannot be removed. The worker owns cleanup.
                try:self.db.rpc('fail_upload',(row['id'],),self.user.user_id)
                except Exception:
                    from src.observability import safe_event
                    import logging
                    safe_event(logging.getLogger(__name__),'upload_cleanup_pending',document_id=str(row['id']),code='cleanup_checkpoint_failed')
                raise
        return {'document_id':str(row['id']),'task_id':str(row['ingestion_task_id']),'filename':row['original_filename'],
                'status':'ready' if row['ingestion_status']=='ready' else 'processing','message':'Paper accepted into your private library.'}

    def list_documents(self) -> list[dict]:
        with self.db.transaction(self.user.user_id) as conn:
            return conn.execute(
                'select id,original_filename,ingestion_status,progress_stage,progress_stage_name,progress_value,last_error,created_at '
                'from researchlens.documents where delete_requested_at is null and ingestion_status!=\'deleting\' order by created_at desc'
            ).fetchall()

    def delete_document(self,document_id: str) -> None:
        row=self.row(document_id, include_deleting=True)
        if not row: raise HTTPException(404,'Document unavailable')
        if row.get('delete_requested_at') is not None or row.get('ingestion_status') == 'deleting':
            return  # Idempotent: already marked for deletion
        self.db.rpc('delete_document',(document_id,),self.user.user_id)

    def retry_document(self,document_id: str) -> None:
        row=self.row(document_id)
        if not row: raise HTTPException(404,'Document unavailable')
        if row['ingestion_status']!='failed': raise HTTPException(409,'Only failed analyses can be retried')
        self.db.rpc('retry_document',(document_id,),self.user.user_id)

    def read_asset(self,document_id: str,element_id: str,revision_id: str | None = None) -> bytes:
        uid=uuid_or_none(document_id)
        if not uid or not self.row(document_id): raise HTTPException(404,'Document unavailable')
        with self.db.transaction(self.user.user_id) as conn:
            Database.call(conn,'lock_document_storage',(uid,None))
            row=conn.execute('select e.revision_id,e.asset_key,e.asset_bucket,e.asset_sha256,e.asset_size_bytes,e.asset_mime_type '
                'from researchlens.document_elements e join researchlens.documents d on d.active_revision_id=e.revision_id '
                'where d.id=%s and e.element_id=%s and e.element_type=\'picture\' '
                'and d.delete_requested_at is null and d.ingestion_status=\'ready\'',(uid,element_id)).fetchone()
            if not row or not row['asset_key']: raise HTTPException(404,'Image unavailable')
            if revision_id is not None and str(row['revision_id']) != revision_id:
                raise HTTPException(409, 'Image revision changed. Reopen the document.')
            expected_key = f"{self.user.user_id}/{uid}/{row['revision_id']}/{element_id}.png"
            if row['asset_bucket'] != 'research-assets' or row['asset_key'] != expected_key or row['asset_mime_type'] != 'image/png':
                raise HTTPException(503, 'Image metadata unavailable')
            if (type(row['asset_size_bytes']) is not int or not 0 < row['asset_size_bytes'] <= self.runtime.settings.max_asset_bytes
                    or not isinstance(row['asset_sha256'], str) or not re.fullmatch(r'[0-9a-f]{64}', row['asset_sha256'])):
                raise HTTPException(503, 'Image metadata unavailable')
            key = (self.user.user_id,uid,str(row['revision_id']),element_id,row['asset_sha256'])
            # The ownership/deletion lock is retained even on cache hits.
            cached = self.runtime.figure_cache.get(key)
            if cached is not None:
                if len(cached) != row['asset_size_bytes']:
                    raise HTTPException(503, 'Image integrity validation failed')
                return cached
            content = self.runtime.figure_storage.get(row['asset_bucket'],row['asset_key'],self.user.token)
            if len(content) != row['asset_size_bytes'] or hashlib.sha256(content).hexdigest() != row['asset_sha256']:
                raise HTTPException(503, 'Image integrity validation failed')
            self.runtime.figure_cache.put(key, content)
            return content

    def read_pdf(self,document_id: str) -> bytes:
        if not self.row(document_id): raise HTTPException(404,'Document unavailable')
        with self.db.transaction(self.user.user_id) as conn:
            row=Database.call(conn,'lock_document_storage',(document_id,None))
            content=Storage(self.runtime.settings).get(row['source_bucket'],row['source_key'],self.user.token)
            if len(content) != row['size_bytes'] or hashlib.sha256(content).hexdigest() != row['sha256']:
                raise HTTPException(503, 'Source PDF integrity validation failed')
            return content
