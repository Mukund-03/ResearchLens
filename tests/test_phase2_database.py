"""Real SQL races/RLS in a disposable loopback PostgreSQL cluster.

This host has PostgreSQL but no pgvector extension. ONLY the vector type/norm
are substituted with text/constant norm in the isolated fixture. All repository
lifecycle, locking, quota, RLS and Storage-policy functions run as shipped.
Vector integrity is tested separately by the production codecs. This fixture
does not verify pgvector or hosted Supabase configuration, and never connects
to DATABASE_URL/WORKER_DATABASE_URL from the user's environment.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import copy
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import MagicMock,patch
from uuid import uuid4

from fastapi import HTTPException
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from src.api.auth import Principal
from src.cloud.database import Database
from src.cloud.isolation import ParserFailure
from src.cloud.repository import CloudState
from src.cloud.worker import Worker
from tests.test_cloud_persistence import fixture
from tests.test_phase2 import settings,pdf_bytes


USERS=[str(uuid4()) for _ in range(6)]
MIGRATIONS=Path(__file__).resolve().parents[1]/'supabase'/'migrations'


@unittest.skipUnless(shutil.which('initdb') and shutil.which('pg_ctl'),'Disposable PostgreSQL binaries are unavailable')
class TestPhase2SQL(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp=TemporaryDirectory(prefix='researchlens-phase2-sql-')
        cls.root=Path(cls.temp.name).resolve()
        cls.cluster=cls.root/'cluster'
        cls.flags={'creationflags':subprocess.CREATE_NO_WINDOW} if os.name=='nt' else {}
        subprocess.run([shutil.which('initdb'),'-D',str(cls.cluster),'-A','trust','-U','postgres','--no-locale','-E','UTF8'],
                       check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,**cls.flags)
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0));cls.port=sock.getsockname()[1]
        (cls.cluster/'postgresql.conf').write_text(f"listen_addresses='127.0.0.1'\nport={cls.port}\nshared_buffers='16MB'\nmax_connections=24\nfsync=off\n",encoding='utf-8')
        subprocess.run([shutil.which('pg_ctl'),'-D',str(cls.cluster),'-l',str(cls.root/'postgres.log'),'-w','start'],
                       check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=30,**cls.flags)
        cls.dsn=f'host=127.0.0.1 port={cls.port} dbname=postgres user=postgres connect_timeout=3'
        try:
            with psycopg.connect(cls.dsn,autocommit=True) as conn:
                conn.execute('''create role anon; create role authenticated;
                    create schema auth; create schema storage; create schema extensions;
                    create table auth.users(id uuid primary key,raw_user_meta_data jsonb default '{}');
                    create function auth.uid() returns uuid language sql stable as $$
                      select (nullif(current_setting('request.jwt.claims',true),'')::jsonb->>'sub')::uuid $$;
                    create table storage.buckets(id text primary key,name text,public boolean,file_size_limit bigint,allowed_mime_types text[]);
                    create table storage.objects(id uuid primary key,bucket_id text,name text);
                    alter table storage.objects enable row level security;
                    grant usage on schema storage,auth to authenticated,researchlens_api;
                '''.replace(',researchlens_api',''))
                conn.execute('create function extensions.vector_norm(text) returns float language sql immutable as $$ select 1::float $$')
                for path in sorted(MIGRATIONS.glob('*.sql')):
                    sql=path.read_text(encoding='utf-8-sig')
                    sql=sql.replace('create extension if not exists vector with schema extensions;','')
                    sql=sql.replace('embedding extensions.vector(1024)','embedding text')
                    sql=sql.replace('::extensions.vector(1024)','::text')
                    conn.execute(sql)
                conn.execute('grant usage on schema auth to researchlens_api,researchlens_worker; grant execute on function auth.uid() to researchlens_api,researchlens_worker,authenticated')
                conn.execute('grant select on storage.objects to authenticated')
            cls.api=Database(cls.dsn.replace('user=postgres','user=researchlens_api'))
            cls.worker=Database(cls.dsn.replace('user=postgres','user=researchlens_worker'),'researchlens_worker',2)
        except BaseException:
            cls.stop_cluster()
            raise

    @classmethod
    def stop_cluster(cls) -> None:
        subprocess.run([shutil.which('pg_ctl'),'-D',str(cls.cluster),'-m','fast','-w','stop'],
                       check=True,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,**cls.flags)
        # TemporaryDirectory owns only this verified fixture root.
        if not cls.cluster.is_relative_to(cls.root):raise RuntimeError('Unsafe fixture cleanup')
        cls.temp.cleanup()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.api.close();cls.worker.close();cls.stop_cluster()

    def setUp(self) -> None:
        with psycopg.connect(self.dsn,autocommit=True) as conn:
            conn.execute('truncate auth.users cascade; truncate storage.objects')
            for user in USERS:conn.execute('insert into auth.users(id) values(%s)',(user,))
            conn.execute("update researchlens.profiles set role='ADMIN' where user_id=%s",(USERS[-1],))

    def sql(self,query: str,args: tuple = ()) -> list[dict]:
        with psycopg.connect(self.dsn,autocommit=True,row_factory=dict_row) as conn:
            cursor=conn.execute(query,args)
            return cursor.fetchall() if cursor.description else []

    def accept(self,user: str = USERS[0],content: bytes = b'fixture') -> dict:
        return self.api.rpc('accept_document',(hashlib.sha256(content).hexdigest(),'paper.pdf',len(content)),user)

    def upload(self,user: str = USERS[0],content: bytes = b'fixture') -> dict:
        document=self.accept(user,content)
        self.api.rpc('finish_upload',(document['id'],),user)
        return document

    def checkpoint(self,job: dict) -> tuple[str,dict]:
        _,data=fixture();payload=copy.deepcopy(data['revision'])
        payload['id']=str(uuid4());payload['elements']=data['elements'];payload['chunks']=data['chunks']
        payload['runtime_fingerprint']={'fixture':'lifecycle-only'}
        self.worker.rpc('job_parse',(job['id'],job['lease_token'],Jsonb(payload)))
        return payload['id'],data

    def ready(self,user: str = USERS[0]) -> tuple[dict,str]:
        doc=self.upload(user)
        job=self.worker.rpc('claim_job')
        revision,data=self.checkpoint(job)
        vectors=[{'chunk_id':row['chunk_id'],'vector':row['embedding']} for row in data['chunks']]
        self.worker.rpc('job_vectors',(job['id'],job['lease_token'],revision,Jsonb(vectors)))
        self.worker.rpc('job_publish',(job['id'],job['lease_token'],revision,'a'*64,'b'*64))
        return doc,revision

    def test_simultaneous_duplicate_uploads_reuse_one_document_task_and_storage_write(self) -> None:
        runtime=MagicMock();runtime.db=self.api;runtime.settings=settings()
        user=Principal(USERS[0],'fixture',{}, {'role':'USER'})
        states=[CloudState(runtime,user),CloudState(runtime,user)]
        barrier=threading.Barrier(2)
        storage=MagicMock()
        def submit(state):barrier.wait();return state.accept_upload('paper.pdf',b'fixture')
        with patch('src.cloud.repository.Storage',return_value=storage),ThreadPoolExecutor(2) as pool:
            results=list(pool.map(submit,states))
        self.assertEqual(results[0]['document_id'],results[1]['document_id'])
        self.assertEqual(results[0]['task_id'],results[1]['task_id'])
        storage.put.assert_called_once()
        self.assertEqual(self.sql('select count(*) as n from researchlens.documents')[0]['n'],1)
        self.assertEqual(self.sql("select count(*) as n from researchlens.documents where ingestion_status='queued'")[0]['n'],1)
        with patch('src.cloud.repository.Storage',return_value=storage):
            again=states[0].accept_upload('different.pdf',b'fixture')
        self.assertEqual(again['task_id'],results[0]['task_id']);storage.put.assert_called_once()

    def test_repeated_upload_after_success_does_not_requeue(self) -> None:
        document,_=self.ready()
        result=self.accept()
        self.assertEqual(result['id'],document['id']);self.assertEqual(result['ingestion_status'],'ready')
        self.assertIsNone(self.worker.rpc('claim_job'))

    def test_atomic_user_and_global_pending_caps_under_concurrent_uploads(self) -> None:
        def admit(pair):
            user,index=pair
            try:return self.accept(user,str(index).encode())
            except HTTPException as error:return error.status_code
        with ThreadPoolExecutor(3) as pool:results=list(pool.map(admit,[(USERS[0],i) for i in range(3)]))
        self.assertEqual(sum(isinstance(result,dict) for result in results),2);self.assertIn(429,results)
        self.setUp()
        with ThreadPoolExecutor(4) as pool:results=list(pool.map(admit,[(USERS[i//2],i) for i in range(10)]))
        self.assertEqual(sum(isinstance(result,dict) for result in results),8)
        self.assertEqual(self.sql('select count(*) as n from researchlens.documents')[0]['n'],8)

    def test_registration_constraint_failure_is_atomic_without_storage_write(self) -> None:
        with self.assertRaises(psycopg.Error):self.api.rpc('accept_document',('a'*64,'x'*181,1),USERS[0])
        self.assertEqual(self.sql('select count(*) as n from researchlens.documents')[0]['n'],0)
        self.assertEqual(len(self.accept()['id']),36)

    def test_upload_storage_or_finish_failure_has_durable_cleanup_and_no_active_job(self) -> None:
        for fail_finish in (False,True):
            self.setUp()
            runtime=MagicMock();runtime.db=self.api;runtime.settings=settings()
            state=CloudState(runtime,Principal(USERS[0],'fixture',{}, {'role':'USER'}))
            storage=MagicMock()
            if not fail_finish:storage.put.side_effect=HTTPException(503,'Storage unavailable')
            original=Database.call
            def call(connection,name,args=()):
                if fail_finish and name=='finish_upload':raise psycopg.OperationalError('fixture transaction failed')
                return original(connection,name,args)
            with patch('src.cloud.repository.Storage',return_value=storage),patch.object(Database,'call',side_effect=call):
                with self.assertRaises(Exception):state.accept_upload('paper.pdf',b'fixture')
            row=self.sql('select ingestion_status,source_uploaded_at,delete_requested_at from researchlens.documents')[0]
            self.assertEqual(row['ingestion_status'],'deleting');self.assertIsNone(row['source_uploaded_at'])
            self.assertIsNotNone(row['delete_requested_at']);self.assertIsNone(self.worker.rpc('claim_job'))
            self.assertEqual(len(self.worker.rpc('cleanup_candidates')['documents']),1)

    def test_failure_tombstone_cannot_remove_a_concurrent_success(self) -> None:
        document=self.upload()
        self.api.rpc('fail_upload',(document['id'],),USERS[0])
        self.assertEqual(self.sql('select ingestion_status from researchlens.documents')[0]['ingestion_status'],'queued')

    def test_two_workers_lease_expiration_and_stale_completion_are_fenced(self) -> None:
        doc=self.upload();barrier=threading.Barrier(2)
        def claim(_):barrier.wait();return self.worker.rpc('claim_job')
        with ThreadPoolExecutor(2) as pool:claimed=list(pool.map(claim,range(2)))
        self.assertEqual(sum(job is not None for job in claimed),1)
        old=next(job for job in claimed if job)
        revision,_=self.checkpoint(old)
        self.sql("update researchlens.documents set lease_expires_at=now()-interval '1 second' where id=%s",(doc['id'],))
        new=self.worker.rpc('claim_job');self.assertNotEqual(new['lease_token'],old['lease_token'])
        for name,args in (('job_progress',(old['id'],old['lease_token'],2,.2,'Parsing')),
                          ('job_publish',(old['id'],old['lease_token'],revision,'a'*64,'b'*64)),
                          ('job_fail',(old['id'],old['lease_token']))):
            with self.assertRaises(psycopg.Error):self.worker.rpc(name,args)
        row=self.sql('select lease_token,ingestion_status from researchlens.documents')[0]
        self.assertEqual(str(row['lease_token']),new['lease_token']);self.assertEqual(row['ingestion_status'],'processing')
        self.assertEqual(self.worker.rpc('job_snapshot',(new['id'],new['lease_token']))['revision']['id'],revision)

    def test_retry_after_partial_checkpoint_does_not_duplicate_revision_chunks_or_vectors(self) -> None:
        self.upload();job=self.worker.rpc('claim_job');revision,data=self.checkpoint(job)
        vector={'chunk_id':data['chunks'][0]['chunk_id'],'vector':data['chunks'][0]['embedding']}
        self.worker.rpc('job_vectors',(job['id'],job['lease_token'],revision,Jsonb([vector])))
        self.worker.rpc('job_fail',(job['id'],job['lease_token']))
        self.sql('update researchlens.documents set next_retry_at=now()')
        resumed=self.worker.rpc('claim_job');snapshot=self.worker.rpc('job_snapshot',(resumed['id'],resumed['lease_token']))
        self.assertEqual(snapshot['revision']['id'],revision)
        self.assertEqual(len(snapshot['chunks']),len(data['chunks']))
        self.assertEqual(sum(row['embedding'] is not None for row in snapshot['chunks']),1)
        with self.assertRaises(psycopg.Error):self.worker.rpc('job_vectors',(resumed['id'],resumed['lease_token'],revision,Jsonb([vector])))
        self.assertEqual(self.sql('select count(*) as n from researchlens.document_revisions')[0]['n'],1)

    def test_retry_caps_and_explicit_transitions_are_atomic(self) -> None:
        one=self.upload(content=b'one');two=self.upload(content=b'two')
        self.sql("update researchlens.documents set ingestion_status='failed'")
        self.upload(content=b'three')
        self.api.rpc('retry_document',(one['id'],),USERS[0])
        with self.assertRaises(HTTPException) as error:self.api.rpc('retry_document',(two['id'],),USERS[0])
        self.assertEqual(error.exception.status_code,429)
        with self.assertRaises(HTTPException) as error:self.api.rpc('retry_document',(one['id'],),USERS[0])
        self.assertEqual(error.exception.status_code,409)
        job=self.worker.rpc('claim_job')
        self.worker.rpc('job_progress',(job['id'],job['lease_token'],3,.4,'Persisting'))
        with self.assertRaises(HTTPException):self.worker.rpc('job_progress',(job['id'],job['lease_token'],2,.3,'Parsing'))

    def test_parser_crash_final_attempt_never_publishes_ready_and_cleans_temp(self) -> None:
        content=pdf_bytes();self.upload(content=content)
        self.sql('update researchlens.documents set attempt_count=2')
        job=self.worker.rpc('claim_job')
        with TemporaryDirectory() as root:
            worker=Worker.__new__(Worker);worker.settings=settings(parser_staging_root=root)
            worker.db=self.worker;worker.storage=MagicMock();worker.storage.get.return_value=content
            worker.embeddings=MagicMock();worker.stop=threading.Event()
            with patch('src.cloud.worker.parse_isolated',side_effect=ParserFailure('parser_abnormal_exit')):
                worker.ingest(job)
            self.assertEqual(list(Path(root).iterdir()),[])
        row=self.sql('select ingestion_status,active_revision_id from researchlens.documents')[0]
        self.assertEqual(row['ingestion_status'],'failed');self.assertIsNone(row['active_revision_id'])
        self.assertEqual(self.sql('select count(*) as n from researchlens.document_revisions')[0]['n'],0)

    def test_real_owner_rls_api_asset_pdf_evaluation_and_admin_boundaries(self) -> None:
        doc,revision=self.ready()
        self.api.rpc('save_evaluation',(doc['id'],revision,Jsonb(self.evaluation_payload(doc,revision))),USERS[0])
        for user in (USERS[1],USERS[-1]):
            runtime=MagicMock();runtime.db=self.api;runtime.settings=settings()
            state=CloudState(runtime,Principal(user,'fixture',{}, {'role':'ADMIN' if user==USERS[-1] else 'USER'}))
            self.assertIsNone(state.row(doc['id']));self.assertIsNone(state.snapshot(doc['id']))
            with patch('src.cloud.repository.Storage') as storage:
                for call in (lambda:state.read_pdf(doc['id']),lambda:state.read_asset(doc['id'],'p1')):
                    with self.assertRaises(HTTPException) as error:call()
                    self.assertEqual(error.exception.status_code,404)
                storage.assert_not_called()
            self.assertEqual(state.eval_store.get_all_runs(),[])
            with self.api.transaction(user) as connection:
                self.assertEqual(connection.execute('select * from researchlens.document_chunks').fetchall(),[])
        with self.api.transaction(USERS[0]) as connection:
            self.assertEqual(len(connection.execute('select * from researchlens.evaluation_runs').fetchall()),1)
        self.api.rpc('record_usage',(doc['id'],Jsonb({'id':str(uuid4()),'timestamp':'2026-11-12T00:00:00Z','model':'openai/gpt-oss-20b',
                      'prompt_tokens':1,'completion_tokens':1,'total_tokens':2,'cached_tokens':0,'latency_ms':1,'success':True,'cost_estimate_usd':0})),USERS[0])
        for user,count in ((USERS[0],0),(USERS[-1],1)):
            with self.api.transaction(user) as connection:self.assertEqual(len(connection.execute('select * from researchlens.llm_usage_records').fetchall()),count)

    def test_private_storage_policy_executes_owner_current_reference_checks(self) -> None:
        document,_=self.ready()
        self.sql('insert into storage.objects values(%s,%s,%s)',(str(uuid4()),'research-pdfs',document['source_key']))
        buckets=self.sql('select public,file_size_limit from storage.buckets')
        self.assertTrue(all(row['public'] is False for row in buckets))
        for user,count in ((USERS[0],1),(USERS[1],0),(USERS[-1],0)):
            with psycopg.connect(self.dsn,row_factory=dict_row) as conn:
                conn.execute('set local role authenticated')
                conn.execute("select set_config('request.jwt.claims',%s,true)",(json.dumps({'sub':user}),))
                self.assertEqual(len(conn.execute('select * from storage.objects').fetchall()),count)
                with self.assertRaises(psycopg.Error):conn.execute('insert into storage.objects values(gen_random_uuid(),%s,%s)',('research-pdfs','foreign'))

    def evaluation_payload(self, document: dict, revision: str) -> dict:
        row=self.sql('select * from researchlens.document_chunks where revision_id=%s order by position limit 1',(revision,))[0]
        run=str(uuid4())
        return {'run_id':run,'query_text':'private question','query_signature':run,'query_intent':'general',
                'origin':'manual','retrieval_config':{},'records':[{'run_id':run,'record_id':run+'_p01',
                'document_id':str(document['id']),'revision_id':str(revision),'chunk_id':row['chunk_id'],
                'passage_text':row['text'],'section_heading':row['section_heading'] or '',
                'page_numbers':', '.join(str(p) for p in row['page_numbers']),'rank':1,'relevance_label':None}]}

    def test_phase3_evaluation_reference_label_and_duplicate_boundaries(self) -> None:
        doc,revision=self.ready()
        payload=self.evaluation_payload(doc,revision)
        self.api.rpc('save_evaluation',(doc['id'],revision,Jsonb(payload)),USERS[0])
        for field,value in [('chunk_id','foreign'),('document_id',USERS[1]),('revision_id',USERS[1]),
                            ('passage_text','tampered'),('page_numbers','99'),('rank',2),
                            ('rank',None),('rank','1'),('record_id',''),
                            ('relevance_label',3),('relevance_label','2'),('expected_chunk_id','foreign')]:
            invalid=self.evaluation_payload(doc,revision);invalid['records'][0][field]=value
            with self.subTest(field=field),self.assertRaises(psycopg.Error):
                self.api.rpc('save_evaluation',(doc['id'],revision,Jsonb(invalid)),USERS[0])
        duplicate=self.evaluation_payload(doc,revision);duplicate['records']*=2
        with self.assertRaises(psycopg.Error):self.api.rpc('save_evaluation',(doc['id'],revision,Jsonb(duplicate)),USERS[0])
        with self.assertRaises(HTTPException) as denied:self.api.rpc('save_evaluation',(doc['id'],revision,Jsonb(payload)),USERS[1])
        self.assertEqual(denied.exception.status_code,404)
        self.assertEqual(self.sql('select count(*) as n from researchlens.evaluation_runs')[0]['n'],1)


if __name__=='__main__':unittest.main()
