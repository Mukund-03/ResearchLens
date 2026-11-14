"""Persisted domain round trips, retrieval parity, ownership and recovery tests."""
from __future__ import annotations
import copy
import hashlib
import io
import json
import threading
import unittest
from datetime import datetime, timezone
from tempfile import TemporaryDirectory
from unittest.mock import MagicMock,patch
from uuid import uuid4
import pandas as pd
from PIL import Image
from fastapi import HTTPException
from fastapi.testclient import TestClient
from src.api.auth import Principal
from src.api.main import create_app
from src.chunker import LayoutAwareChunker
from src.cloud.codec import decode_chunks,decode_document,decode_index,digest,encode_chunks,encode_element,float32_vectors,validate_chunk_positions
from src.cloud.repository import CloudState,CloudVectorStore,CloudEvaluationStore
from src.cloud.settings import Settings
from src.cloud.storage import normalize_avatar
from src.cloud.worker import Worker
from src.models import DocumentMetadata,DocumentElement,ElementType,ParsedDocument,PageInfo,ProvenanceInfo,BoundingBox,ChunkingConfig
from src.retrieval import SemanticRetriever
from src.storage import LocalVectorStore

UID='12345678-1234-1234-1234-123456789abc'
DOC='22345678-1234-1234-1234-123456789abc'
REV='32345678-1234-1234-1234-123456789abc'

def fixture() -> tuple[ParsedDocument,dict]:
    doc=ParsedDocument(DocumentMetadata('paper.pdf',100,num_pages=2),pages={1:PageInfo(1),2:PageInfo(2)},full_markdown='Research results')
    for i,text in enumerate(['Introduction','Methods','Results']):
        doc.elements.append(DocumentElement('e'+str(i),ElementType.SECTION_HEADER,'section_header',text,1,provenance=[ProvenanceInfo(1,BoundingBox(1.123,2.345,50,80), (0,4))]))
        doc.elements.append(DocumentElement('p'+str(i),ElementType.PARAGRAPH,'text',
             ('The experiment measures retrieval accuracy and scientific results with reproducible evidence. '*14),1,provenance=[ProvenanceInfo(1)]))
    doc.elements.append(DocumentElement('table',ElementType.TABLE,'table','Measurement',2,provenance=[ProvenanceInfo(2)],
        table_data=pd.DataFrame([['A',0.123456789123456, None],['B',2,3]],columns=['Metric','Value','Value']),
        table_markdown='Metric Value A 90% B 95%'))
    elements=[encode_element(e,i) for i,e in enumerate(doc.elements)]
    chunks=LayoutAwareChunker().chunk(doc)
    vectors=float32_vectors([[0.1*(i+1),1.0]+[0.0]*1022 for i in range(len(chunks))])
    config=ChunkingConfig().compute_config_hash()
    key=LocalVectorStore.compute_cache_key(None,doc.compute_content_hash(),config,'jina-embeddings-v5-text-small',1024)
    revision={'id':REV,'parse_metadata':doc.metadata.to_dict(),'pages':{str(k):v.to_dict() for k,v in doc.pages.items()},'full_markdown':doc.full_markdown,
        'content_hash':doc.compute_content_hash(),'chunk_config_hash':config,'index_key':key,'state':'ready',
        'runtime_fingerprint':{'chunk_policy':'phase3-v2','content_hash_policy':doc.content_hash_policy},
        'embedding_model':'jina-embeddings-v5-text-small','embedding_dimensions':1024,'total_chunks':len(chunks),
        'chunk_manifest_hash':digest([c.to_dict() for c in chunks]),'vector_checksum':digest(vectors)}
    rows=[{**row,'domain_document_id':c.document_id,'embedding':json.dumps(v),
        'embedding_input_hash':hashlib.sha256(c.get_embedding_text().encode()).hexdigest()} for row,c,v in zip(encode_chunks(chunks),chunks,vectors)]
    return doc,{'revision':revision,'elements':elements,'chunks':rows}


class TestPersistence(unittest.TestCase):
    def test_multiple_chunks_serialize_in_deterministic_canonical_order_without_changing_domain(self) -> None:
        doc,_=fixture()
        chunks=LayoutAwareChunker().chunk(doc)
        domain=[c.to_dict() for c in chunks]
        embedding_inputs=[c.get_embedding_text() for c in chunks]
        rows=encode_chunks(chunks)
        self.assertGreater(len(rows),1)
        self.assertEqual([r['position'] for r in rows],list(range(len(chunks))))
        self.assertEqual(rows,encode_chunks(LayoutAwareChunker().chunk(doc)))
        self.assertEqual([r['chunk_id'] for r in rows],[c.chunk_id for c in chunks])
        self.assertEqual([{k:v for k,v in r.items() if k!='position'} for r in rows],domain)
        restored=decode_chunks([{**r,'domain_document_id':r['document_id']} for r in rows])
        self.assertEqual([c.to_dict() for c in chunks],domain)
        self.assertEqual([c.to_dict() for c in restored],domain)
        self.assertEqual(digest([c.to_dict() for c in restored]),digest(domain))
        self.assertEqual([c.get_embedding_text() for c in restored],embedding_inputs)

    def test_missing_null_noninteger_duplicate_and_gapped_positions_are_rejected(self) -> None:
        _,data=fixture()
        for value in (None,True,1.0,'1',-1,0,999):
            rows=copy.deepcopy(data['chunks'])
            rows[1]['position']=value
            with self.subTest(position=value):
                with self.assertRaisesRegex(ValueError,'Chunk positions'):
                    validate_chunk_positions(rows)
                with self.assertRaises(ValueError):decode_index(data['revision'],rows)
        rows=copy.deepcopy(data['chunks']);rows[1].pop('position')
        with self.assertRaisesRegex(ValueError,'Chunk positions'):decode_chunks(rows)
        with self.assertRaisesRegex(ValueError,'Chunk positions'):decode_chunks(list(reversed(data['chunks'])))
        rows=copy.deepcopy(data['chunks'])
        for row in rows:row['position']+=1
        with self.assertRaisesRegex(ValueError,'Chunk positions'):decode_chunks(rows)

    def test_domain_roundtrip_keeps_table_order_hash_and_provenance(self) -> None:
        doc,data=fixture()
        restored=decode_document(data['revision'],data['elements'])
        self.assertEqual(doc.compute_content_hash(),restored.compute_content_hash())
        self.assertEqual(list(restored.get_tables()[0].table_data.columns),['Metric','Value','Value'])
        self.assertEqual(restored.get_tables()[0].table_data.iloc[0,1],0.123456789123456)
        self.assertEqual(restored.elements[0].provenance[0].charspan,(0,4))

    def test_numpy_ranking_and_scores_identical_after_pgvector_serialization(self) -> None:
        doc,data=fixture()
        chunks=LayoutAwareChunker().chunk(doc)
        vectors=float32_vectors([json.loads(r['embedding']) for r in data['chunks']])
        loaded,vectors2,_=decode_index(data['revision'],data['chunks'])
        embedding=MagicMock()
        embedding.embed_query.return_value=[0.4,1]+[0]*1022
        retriever=SemanticRetriever(embedding)
        for question in ('What are the results?','How is the experiment conducted?','What is this paper about?'):
            before=retriever.retrieve(question,chunks,vectors,top_k=len(chunks))
            after=retriever.retrieve(question,loaded,vectors2,top_k=len(chunks))
            self.assertEqual([p.to_dict() for p in before],[p.to_dict() for p in after])

    def test_numeric_table_keeps_integer_and_float_columns(self) -> None:
        doc,data=fixture()
        doc.get_tables()[0].table_data=pd.DataFrame({'count':[1,2],'ratio':[0.1,0.2]})
        data['elements']=[encode_element(e,i) for i,e in enumerate(doc.elements)]
        data['revision']['content_hash']=doc.compute_content_hash()
        restored=decode_document(data['revision'],data['elements'])
        self.assertEqual(restored.compute_content_hash(),doc.compute_content_hash())
        self.assertEqual(restored.get_tables()[0].table_data.to_dict(),doc.get_tables()[0].table_data.to_dict())

    def test_corrupt_vectors_mapping_and_content_fail_closed(self) -> None:
        _,data=fixture()
        for field,value in [('embedding','[0,1]'),('position',999),('embedding_input_hash','invalid')]:
            corrupted=copy.deepcopy(data)
            corrupted['chunks'][0][field]=value
            with self.assertRaises(ValueError):decode_index(corrupted['revision'],corrupted['chunks'])
        corrupted=copy.deepcopy(data);corrupted['elements'][1]['text']='tampered'
        with self.assertRaises(ValueError):decode_document(corrupted['revision'],corrupted['elements'])

    def test_owner_scope_is_sent_for_all_reads_even_admin(self) -> None:
        runtime=MagicMock()
        runtime.db.transaction.return_value.__enter__.return_value.execute.return_value.fetchone.return_value=None
        state=CloudState(runtime,Principal(UID,'test',{}, {'role':'ADMIN','is_active':True}))
        self.assertIsNone(state.get_document(DOC))
        runtime.db.transaction.assert_called_with(UID)
        with self.assertRaises(HTTPException):state.read_pdf(DOC)
        with patch('src.cloud.repository.Storage') as storage:
            with patch('src.cloud.repository.Database.call',return_value={'id':DOC}):
                with self.assertRaises(HTTPException):state.read_asset(DOC,'other-user-element')
            storage.assert_not_called()

    def test_deleting_document_blocks_all_access_immediately(self) -> None:
        runtime=MagicMock()
        runtime.db.transaction.return_value.__enter__.return_value.execute.return_value.fetchone.return_value={
            'id': DOC, 'delete_requested_at': datetime.now(timezone.utc), 'ingestion_status': 'deleting',
            'owner_id': UID, 'original_filename': 'paper.pdf'
        }
        state=CloudState(runtime,Principal(UID,'test',{}, {'role':'USER','is_active':True}))
        self.assertIsNone(state.row(DOC))
        self.assertIsNone(state.get_document(DOC))
        self.assertIsNone(state.snapshot(DOC))
        with self.assertRaises(HTTPException) as cm:
            state.read_pdf(DOC)
        self.assertEqual(cm.exception.status_code, 404)
        with self.assertRaises(HTTPException) as cm:
            state.read_asset(DOC, 'elem_1')
        self.assertEqual(cm.exception.status_code, 404)
        state.delete_document(DOC)
        self.assertNotIn('delete_document', [c.args[0] for c in state.db.rpc.call_args_list])

    def test_csv_cannot_import_foreign_or_new_records(self) -> None:
        state=MagicMock();store=CloudEvaluationStore(state)
        with patch.object(store,'get_all_runs',return_value=[]):
            with self.assertRaises(HTTPException):
                store.import_from_csv('record_id,relevance_label\nforeign,2\n')
        state.db.rpc.assert_not_called()

    def test_avatar_rejects_disguised_files_and_normalizes_metadata(self) -> None:
        with self.assertRaises(HTTPException):normalize_avatar(b'<svg onload="alert(1)"></svg>')
        image=Image.new('RGB',(1024,600),'red');output=io.BytesIO();image.save(output,'JPEG')
        result=normalize_avatar(output.getvalue())
        with Image.open(io.BytesIO(result)) as normalized:
            self.assertEqual(normalized.format,'PNG')
            self.assertLessEqual(max(normalized.size),512)


class TestWorkerRecovery(unittest.TestCase):
    def worker(self) -> Worker:
        with patch('src.cloud.worker.Database'),patch('src.cloud.worker.Storage'),patch('src.cloud.worker.JinaEmbeddingService'):
            return Worker(Settings('https://project.supabase.co','public','','postgresql://researchlens_worker:unused@localhost:5432/postgres','secret'))

    def fresh_payload(self) -> tuple[dict,dict,bytes]:
        doc,snapshot=fixture()
        payload={key:copy.deepcopy(snapshot['revision'][key]) for key in ('parse_metadata','pages','full_markdown','content_hash')}
        payload.update(elements=copy.deepcopy(snapshot['elements']),chunks=encode_chunks(LayoutAwareChunker().chunk(doc)),
                       content_hash_policy=doc.content_hash_policy)
        content=b'%PDF-controlled-worker-test'
        job={'id':DOC,'lease_token':REV,'owner_id':UID,'original_filename':'paper.pdf',
             'source_bucket':'research-pdfs','source_key':f'{UID}/{DOC}/source.pdf',
             'size_bytes':len(content),'sha256':hashlib.sha256(content).hexdigest()}
        return payload,job,content

    def test_fresh_parse_checkpoints_ordered_chunks_before_embedding_and_publication(self) -> None:
        payload,job,content=self.fresh_payload()
        worker=self.worker();worker.storage.get.return_value=content
        snapshot=None
        def rpc(name: str,args: tuple=()) -> dict | None:
            nonlocal snapshot
            if name=='job_snapshot':return copy.deepcopy(snapshot)
            if name=='job_parse':
                saved=copy.deepcopy(args[2].obj)
                snapshot={'revision':{**saved,'state':'building','total_chunks':len(saved['chunks'])},
                          'elements':saved['elements'],
                          'chunks':[{**row,'domain_document_id':row['document_id'],'embedding':None} for row in saved['chunks']]}
            if name=='job_vectors':
                for vector in args[3].obj:
                    next(row for row in snapshot['chunks'] if row['chunk_id']==vector['chunk_id'])['embedding']=vector['vector']
            return None
        worker.db.rpc.side_effect=rpc
        worker.embeddings.embed_documents.return_value=[[0.1*(i+1),1]+[0]*1022 for i in range(len(payload['chunks']))]
        with patch('src.cloud.worker.parse_isolated',return_value=payload):worker.ingest(job)
        names=[call.args[0] for call in worker.db.rpc.call_args_list]
        self.assertNotIn('job_fail',names)
        self.assertLess(names.index('job_parse'),names.index('job_vectors'))
        self.assertLess(names.index('job_vectors'),names.index('job_publish'))
        self.assertEqual([row['position'] for row in snapshot['chunks']],list(range(len(payload['chunks']))))
        chunks=decode_chunks(snapshot['chunks'])
        worker.embeddings.embed_documents.assert_called_once_with([c.get_embedding_text() for c in chunks])
        publish=next(call for call in worker.db.rpc.call_args_list if call.args[0]=='job_publish')
        self.assertEqual(publish.args[1][3],digest([c.to_dict() for c in chunks]))

    def test_invalid_parser_positions_fail_before_parse_rpc_asset_upload_or_embeddings(self) -> None:
        for case in ('missing','null','boolean','duplicate','reversed'):
            with self.subTest(case=case):
                payload,job,content=self.fresh_payload()
                if case=='missing':payload['chunks'][1].pop('position')
                elif case=='reversed':payload['chunks'].reverse()
                else:payload['chunks'][1]['position']={'null':None,'boolean':True,'duplicate':0}[case]
                worker=self.worker();worker.storage.get.return_value=content;worker.db.rpc.return_value=None
                with (patch('src.cloud.worker.parse_isolated',return_value=payload),
                      self.assertLogs('src.cloud.worker',level='ERROR') as errors):
                    worker.ingest(job)
                self.assertIn('code=ingestion_validation_failed',errors.output[0])
                names=[call.args[0] for call in worker.db.rpc.call_args_list]
                self.assertNotIn('job_parse',names);self.assertNotIn('job_vectors',names);self.assertNotIn('job_publish',names)
                self.assertEqual(names.count('job_fail'),1)
                worker.storage.put.assert_not_called()
                worker.embeddings.embed_documents.assert_not_called()

    def test_invalid_persisted_positions_fail_before_asset_recovery(self) -> None:
        _,snapshot=fixture();snapshot['revision']['state']='building';snapshot['chunks'][0]['position']=None
        worker=self.worker();worker.db.rpc.side_effect=lambda name,args=():snapshot if name=='job_snapshot' else None
        with patch.object(worker,'ensure_assets') as recover,self.assertLogs('src.cloud.worker',level='ERROR'):
            worker.ingest({'id':DOC,'lease_token':REV,'owner_id':UID})
        recover.assert_not_called();worker.embeddings.embed_documents.assert_not_called()
        names=[call.args[0] for call in worker.db.rpc.call_args_list]
        self.assertIn('job_fail',names);self.assertNotIn('job_publish',names)

    def test_partial_embeddings_resume_without_reparsing_or_reembedding_valid_rows(self) -> None:
        _,snapshot=fixture()
        snapshot['revision']['state']='building'
        saved=copy.deepcopy(snapshot['chunks'][0]['embedding'])
        snapshot['chunks'][1]['embedding']=None
        worker=self.worker()
        def rpc(name,args=(),*unused):
            if name=='job_snapshot':return copy.deepcopy(snapshot)
            if name=='job_vectors':
                for vector in args[3].obj:
                    next(r for r in snapshot['chunks'] if r['chunk_id']==vector['chunk_id'])['embedding']=vector['vector']
        worker.db.rpc.side_effect=rpc
        worker.embeddings.embed_documents.return_value=[[0.2,1]+[0]*1022]
        with patch('src.cloud.worker.parse_isolated') as parser:
            worker.ingest({'id':DOC,'lease_token':REV,'owner_id':UID})
            parser.assert_not_called()
        worker.embeddings.embed_documents.assert_called_once()
        self.assertEqual(snapshot['chunks'][0]['embedding'],saved)
        self.assertIn('job_publish',[c.args[0] for c in worker.db.rpc.call_args_list])
        self.assertNotIn('job_fail',[c.args[0] for c in worker.db.rpc.call_args_list])

    def test_invalid_embedding_cannot_publish_ready(self) -> None:
        _,snapshot=fixture();snapshot['revision']['state']='building';snapshot['chunks'][0]['embedding']=None
        worker=self.worker();worker.db.rpc.side_effect=lambda name,args=():snapshot if name=='job_snapshot' else None
        worker.embeddings.embed_documents.return_value=[[float('nan')]*1024]
        worker.ingest({'id':DOC,'lease_token':REV})
        calls=[c.args[0] for c in worker.db.rpc.call_args_list]
        self.assertIn('job_fail',calls);self.assertNotIn('job_publish',calls)

    def test_failed_auth_delete_retains_retryable_marker(self) -> None:
        worker=self.worker()
        worker.db.rpc.return_value={'documents':[],'accounts':[{'user_id':UID}]}
        with patch('src.cloud.worker.httpx.Client') as client:
            client.return_value.__enter__.return_value.delete.return_value.status_code=503
            with self.assertRaises(RuntimeError):worker.cleanup()
        self.assertIn('cleanup_account',[c.args[0] for c in worker.db.rpc.call_args_list])

    def test_cleanup_when_idle_does_not_access_storage(self) -> None:
        worker = self.worker()
        worker.db.rpc.return_value = {'documents': [], 'accounts': []}
        worker.cleanup()
        worker.storage.list_objects.assert_not_called()
        worker.storage.delete_prefix.assert_not_called()
        worker.storage.remove.assert_not_called()
        worker.storage.get.assert_not_called()
        worker.storage.put.assert_not_called()
        self.assertNotIn('avatar_cleanup_candidates', [c.args[0] for c in worker.db.rpc.call_args_list])

    def test_sweep_orphaned_avatars_cleans_unreferenced_files(self) -> None:
        worker = self.worker()
        worker.db.rpc.return_value = [{'user_id': UID, 'deleting': False}]
        worker.storage.list_objects.return_value = [f'{UID}/current.png', f'{UID}/orphaned.png']
        with patch('src.cloud.worker.Database.call', return_value={'avatar_path': f'{UID}/current.png'}):
            worker.sweep_orphaned_avatars()
        worker.storage.list_objects.assert_called_once_with('profile-avatars', str(UID))
        worker.storage.remove.assert_called_once_with('profile-avatars', [f'{UID}/orphaned.png'])

    def test_worker_cleanup_deletes_storage_and_document_durably(self) -> None:
        worker = self.worker()
        worker.db.rpc.return_value = {'documents': [{'id': DOC, 'owner_id': UID}], 'accounts': []}
        with patch('src.cloud.worker.Database.call') as db_call:
            worker.cleanup()
            db_call.assert_any_call(unittest.mock.ANY, 'lock_cleanup_document', (DOC,))
            db_call.assert_any_call(unittest.mock.ANY, 'cleanup_document', (DOC,))
        worker.storage.delete_prefix.assert_any_call('research-assets', f'{UID}/{DOC}')
        worker.storage.delete_prefix.assert_any_call('research-pdfs', f'{UID}/{DOC}')

    def test_worker_cleanup_partial_storage_failure_retains_tombstone(self) -> None:
        worker = self.worker()
        worker.db.rpc.return_value = {'documents': [{'id': DOC, 'owner_id': UID}], 'accounts': []}
        worker.storage.delete_prefix.side_effect = RuntimeError('Storage unavailable')
        with patch('src.cloud.worker.Database.call') as db_call:
            with self.assertRaises(RuntimeError):
                worker.cleanup()
            # cleanup_document must NOT be called if storage deletion fails
            calls = [c.args[1] for c in db_call.call_args_list]
            self.assertNotIn('cleanup_document', calls)


class TestGuestBoundaries(unittest.TestCase):
    def test_all_workspace_routes_require_auth(self) -> None:
        client=TestClient(create_app())
        for path in ('/api/documents','/api/documents/'+DOC,'/api/documents/'+DOC+'/pdf',
            '/api/documents/'+DOC+'/figures/e1/image','/api/documents/'+DOC+'/progress','/api/retrieval/'+DOC+'/status',
            '/api/evaluation/records','/api/evaluation/metrics','/api/evaluation/export','/api/admin/usage/overview','/api/me'):
            self.assertEqual(client.get(path).status_code,401,path)
        for path,body in (('/api/retrieval/'+DOC+'/search',{'query':'question'}),
            ('/api/generation/'+DOC+'/synthesis',{'question':'question'}),('/api/evaluation/records/x/label',{'relevance_label':2})):
            self.assertEqual(client.post(path,json=body).status_code,401,path)
        self.assertEqual(client.post('/api/documents/upload',files={'file':('p.pdf',b'%PDF-1.7','application/pdf')}).status_code,401)
        self.assertEqual(client.delete('/api/me').status_code,401)

    def test_request_body_limit_before_upload_processing(self) -> None:
        client=TestClient(create_app())
        response=client.post('/api/documents/upload',content=b'x',headers={'Content-Length':'60000000'})
        self.assertEqual(response.status_code,413)
