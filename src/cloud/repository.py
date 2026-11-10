"""Owner-scoped PostgreSQL adapters preserve existing route/domain contracts."""
from __future__ import annotations
import asyncio
import csv
import hashlib
import io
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
from src.evaluation import EvaluationStore, EvaluationRun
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
        self._lock=threading.Lock()

    def _load_records_locked(self) -> list[UsageRecord]:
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
        return [EvaluationRun.from_dict({**row,'run_id':str(row['id']),'document_id':str(row['document_id']),
            'timestamp':row['created_at'].isoformat(),'document_filename':row['original_filename'],
            'retrieval_config':row['retrieval_config'].get('description','')}) for row in rows]

    def _save_runs_locked(self,runs: list[EvaluationRun]) -> None:
        run=runs[0]
        data=self.state.snapshot(run.document_id)
        if not data: raise HTTPException(404,'Document unavailable')
        run_id=str(uuid4())
        run.run_id=run_id
        for i,record in enumerate(run.records):
            record.run_id=run_id
            record.record_id=f'{run_id}_p{i+1:02d}'
        payload=run.to_dict()
        payload['retrieval_config']={'description':'jina-embeddings-v5-text-small, 1024-dim, exact section-aware'}
        self.state.db.rpc('save_evaluation',(run.document_id,str(data['revision']['id']),Jsonb(payload)),self.state.user.user_id)

    def update_record_label_direct(self,record_id: str,label: int | None) -> bool:
        return bool(self.state.db.rpc('label_evaluation',(record_id,label),self.state.user.user_id))

    def import_from_csv(self,csv_content: str) -> tuple[int,int]:
        # CSV synchronizes labels on existing owned records only, never imports papers/data.
        if len(csv_content.encode())>1_000_000: raise HTTPException(413,'CSV exceeds 1 MB')
        owned={record.record_id for run in self.get_all_runs() for record in run.records}
        updates: list[tuple[str,int | None]]=[]
        for row in csv.DictReader(io.StringIO(csv_content)):
            if len(updates)>=5000: raise HTTPException(413,'CSV row limit exceeded')
            if row.get('record_id') not in owned: raise HTTPException(400,'CSV contains unknown evaluation records')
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
        self._embedding_service: JinaEmbeddingService | None=None
        self._generation_service: GenerationService | None=None

    def get_embedding_service(self) -> JinaEmbeddingService:
        if self._embedding_service is None:
            self._embedding_service=JinaEmbeddingService(rate_limit_config=self.runtime.query_rate_config,
                                                        rate_limiter=self.runtime.query_limiter)
        return self._embedding_service

    def close(self) -> None:
        for service in (self._embedding_service,self._generation_service):
            client=getattr(service,'_client',None)
            if client is not None: client.close()

    def get_generation_service(self) -> GenerationService:
        if self._generation_service is None: self._generation_service=GenerationService(usage_store=self.usage_store)
        return self._generation_service

    def row(self,document_id: str) -> dict | None:
        uid=uuid_or_none(document_id)
        if not uid: return None
        with self.db.transaction(self.user.user_id) as conn:
            return conn.execute('select * from researchlens.documents where id=%s',(uid,)).fetchone()

    def snapshot(self,document_id: str) -> dict | None:
        uid=uuid_or_none(document_id)
        if not uid: return None
        with self.db.transaction(self.user.user_id) as conn:
            doc=conn.execute('select * from researchlens.documents where id=%s and ingestion_status=\'ready\'',(uid,)).fetchone()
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
            store=CloudVectorStore(self,document_id,str(data['revision']['id']))
            record.parsed_doc=document
            record.chunks,record.vectors,_=decode_index(data['revision'],data['chunks'])
            record.retrieval_service=SemanticRetrievalService(self.get_embedding_service(),vector_store=store)
        self.usage_store.document_id=str(row['id'])
        return record

    def get_task_by_document(self,document_id: str) -> TaskRecord | None:
        row=self.row(document_id)
        if not row: return None
        mapping={'failed':'error','deleting':'error','queued':'processing','pending_upload':'pending'}
        return TaskRecord(str(row['ingestion_task_id']),str(row['id']),row['original_filename'],
            stage=row['progress_stage'],progress=row['progress_value'],stage_name=row['progress_stage_name'],
            status=mapping.get(row['ingestion_status'],row['ingestion_status']),error=row['last_error'],details=row['progress_message'])

    async def subscribe_task_events(self,task_id: str) -> AsyncGenerator[dict[str,Any],None]:
        # Recheck ownership and active profile on every poll. Bounded stream lifetime.
        for _ in range(300):
            with self.db.transaction(self.user.user_id) as conn:
                row=conn.execute('select id from researchlens.documents where ingestion_task_id=%s',(task_id,)).fetchone()
            if not row: return
            task=self.get_task_by_document(str(row['id']))
            if not task: return
            yield task.to_dict()
            if task.status in ('ready','error'): return
            await asyncio.sleep(1)

    def accept_upload(self,filename: str,content: bytes) -> dict:
        sha=hashlib.sha256(content).hexdigest()
        row=self.db.rpc('accept_document',(sha,filename,len(content)),self.user.user_id)
        if row['ingestion_status']=='pending_upload':
            with self.db.transaction(self.user.user_id) as conn:
                current=Database.call(conn,'lock_document_storage',(row['id'],None))
                if current['ingestion_status']=='pending_upload':
                    Storage(self.runtime.settings).put('research-pdfs',row['source_key'],content,'application/pdf')
                    Database.call(conn,'finish_upload',(row['id'],))
            row['ingestion_status']='queued'
        return {'document_id':str(row['id']),'task_id':str(row['ingestion_task_id']),'filename':row['original_filename'],
                'status':'ready' if row['ingestion_status']=='ready' else 'processing','message':'Paper accepted into your private library.'}

    def list_documents(self) -> list[dict]:
        with self.db.transaction(self.user.user_id) as conn:
            return conn.execute(
                'select id,original_filename,ingestion_status,progress_stage,progress_stage_name,progress_value,last_error,created_at '
                'from researchlens.documents order by created_at desc'
            ).fetchall()

    def delete_document(self,document_id: str) -> None:
        if not self.row(document_id): raise HTTPException(404,'Document unavailable')
        self.db.rpc('delete_document',(document_id,),self.user.user_id)

    def retry_document(self,document_id: str) -> None:
        row=self.row(document_id)
        if not row: raise HTTPException(404,'Document unavailable')
        if row['ingestion_status']!='failed': raise HTTPException(409,'Only failed analyses can be retried')
        self.db.rpc('retry_document',(document_id,),self.user.user_id)

    def read_asset(self,document_id: str,element_id: str) -> bytes:
        uid=uuid_or_none(document_id)
        if not uid: raise HTTPException(404,'Document unavailable')
        with self.db.transaction(self.user.user_id) as conn:
            Database.call(conn,'lock_document_storage',(uid,None))
            row=conn.execute('select e.asset_key,e.asset_bucket from researchlens.document_elements e join researchlens.documents d on d.active_revision_id=e.revision_id where d.id=%s and e.element_id=%s',(uid,element_id)).fetchone()
            if not row or not row['asset_key']: raise HTTPException(404,'Image unavailable')
            return Storage(self.runtime.settings).get(row['asset_bucket'],row['asset_key'],self.user.token)

    def read_pdf(self,document_id: str) -> bytes:
        if not self.row(document_id): raise HTTPException(404,'Document unavailable')
        with self.db.transaction(self.user.user_id) as conn:
            row=Database.call(conn,'lock_document_storage',(document_id,None))
            return Storage(self.runtime.settings).get(row['source_bucket'],row['source_key'],self.user.token)
