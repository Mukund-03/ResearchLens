"""Offline Phase 2 boundaries. Native tests use synthetic PDFs and local processes.

Provider tests use mock responses or a loopback HTTP server, never paid APIs.
Linux-only OS enforcement has separate tests and is not inferred from Windows.
"""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.testclient import TestClient
from starlette.datastructures import UploadFile

from src.api.auth import Principal, require_user, token_cache
from src.api.execution import Capacity, capacity, run_work, sse_capacity
from src.api.main import create_app
from src.api.state import AppState, DocumentRecord, TaskRecord, get_app_state
from src.cloud.admission import consume_file, safe_pdf_filename, validate_signature
from src.cloud.isolation import ParserFailure, WindowsMemoryJob, parse_isolated, preflight_pdf
from src.cloud.limits import InputLimits, MAX_PDF_BYTES
from src.cloud.parse_job import structural_preflight
from src.cloud.parser_security import cleanup_staging, staging_directory
from src.cloud.repository import CloudState, CloudUsageStore
from src.cloud.runtime import Runtime
from src.cloud.settings import ConfigurationError, Settings, frontend_origins
from src.embeddings import JinaEmbeddingService
from src.evaluation import EvaluationStore
from src.generation import GenerationService, GenerationError, GroqAuthenticationError, GroqConnectionError
from src.observability import PrivacyFilter, TelemetryStoreError, redact, safe_event
from src.provider_policy import (BudgetStream, BudgetTransport, OperationBudget, ProviderError,
    ProviderTimeout, call_with_retry, current_budget, operation_budget, retry_after)
from src.usage import UsageStore
from tests.test_cloud_persistence import fixture, UID, DOC, REV
from tests.test_guardrails import completion, evidence


def pdf_bytes(pages: int = 1, width: int = 612, height: int = 792) -> bytes:
    import pypdfium2 as pdfium
    output=io.BytesIO()
    with pdfium.PdfDocument.new() as pdf:
        for _ in range(pages):
            page=pdf.new_page(width,height)
            page.close()
        pdf.save(output)
    return output.getvalue()


def settings(**kwargs: object) -> Settings:
    return replace(Settings('https://fixture.supabase.co','public','api','worker','secret'),**kwargs)


class TestUploadBoundaries(unittest.IsolatedAsyncioTestCase):
    async def test_valid_maximum_pdf_and_misleading_mime_admission(self) -> None:
        base=pdf_bytes();prefix,trailer=base.rsplit(b'startxref',1)
        content=prefix+b' '*(MAX_PDF_BYTES-len(base))+b'startxref'+trailer
        self.assertEqual(len(content),MAX_PDF_BYTES)
        with TemporaryDirectory() as root:
            await asyncio.to_thread(preflight_pdf,content,'paper.pdf',settings(parser_staging_root=root))
            self.assertEqual(list(Path(root).iterdir()),[])
        app=create_app();state=MagicMock()
        state.user=Principal(UID,'fixture',{}, {'role':'USER'})
        state.runtime.settings=settings()
        state.accept_upload.return_value={'document_id':DOC,'task_id':REV,'filename':'paper.pdf','status':'processing','message':'Accepted'}
        app.dependency_overrides[require_user]=lambda:state.user
        app.dependency_overrides[get_app_state]=lambda:state
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://fixture') as client:
            response=await client.post('/api/documents/upload',files={'file':('paper.pdf',base,'text/plain')})
            self.assertEqual(response.status_code,202)
            state.accept_upload.assert_called_once()
            state.accept_upload.reset_mock()
            response=await client.post('/api/documents/upload',files={'file':('paper.pdf',b'fake PDF','application/pdf')})
            self.assertEqual(response.status_code,400);state.accept_upload.assert_not_called()

    async def test_body_deadline_does_not_cut_off_admitted_sse_disconnect_listener(self) -> None:
        received=[]
        async def downstream(scope,receive,send):
            received.append(await receive())
            with patch('src.cloud.limits.time.monotonic',return_value=time.monotonic()+120):
                received.append(await receive())
        receive=AsyncMock(side_effect=[{'type':'http.request','body':b'','more_body':False},{'type':'http.disconnect'}])
        scope={'type':'http','method':'GET','path':'/api/documents/p/progress','headers':[]}
        await InputLimits(downstream)(scope,receive,AsyncMock())
        self.assertEqual(received[-1]['type'],'http.disconnect')

    async def test_exact_file_ceiling_and_one_byte_over(self) -> None:
        for size in (MAX_PDF_BYTES,MAX_PDF_BYTES+1):
            file=UploadFile(io.BytesIO(b'x'*size),filename='paper.pdf')
            if size==MAX_PDF_BYTES:
                self.assertEqual(len(await consume_file(file)),size)
            else:
                with self.assertRaises(HTTPException) as error:await consume_file(file)
                self.assertEqual(error.exception.status_code,413)
            self.assertTrue(file.file.closed)

    async def test_empty_and_interrupted_file_consumption_closes_handle(self) -> None:
        file=UploadFile(io.BytesIO(),filename='paper.pdf')
        with self.assertRaises(HTTPException) as error:await consume_file(file)
        self.assertEqual(error.exception.status_code,400)
        file=MagicMock()
        file.read=AsyncMock(side_effect=[b'%PDF-1.7\n',OSError('interrupted')])
        file.close=AsyncMock()
        with self.assertRaises(OSError):await consume_file(file)
        file.close.assert_awaited_once()
        self.assertLessEqual(file.read.call_args.args[0],1_048_576)

    def test_safe_basename_and_signature(self) -> None:
        self.assertEqual(safe_pdf_filename('C:\\papers\\paper.pdf'),'paper.pdf')
        for name in ('','../','a\n.pdf','.pdf','a".pdf','a:bad.pdf','x'*181+'.pdf','paper.txt'):
            with self.subTest(name=name),self.assertRaises(HTTPException):safe_pdf_filename(name)
        validate_signature(b'%PDF-1.7\nbody')
        for content in (b'%PDF fake',b'%PDF-4.0\n',b'x'*1024+b'%PDF-1.7\n',b'not pdf'):
            with self.assertRaises(HTTPException):validate_signature(content)

    async def test_chunked_body_overflow_and_disconnect_close_multipart_files(self) -> None:
        from starlette.formparsers import SpooledTemporaryFile
        for disconnect in (False,True):
            app=create_app()
            app.add_middleware(InputLimits,max_body=250)
            app.dependency_overrides[require_user]=lambda: Principal(UID,'test',{}, {'role':'USER','is_active':True})
            state=MagicMock()
            app.dependency_overrides[get_app_state]=lambda:state
            first=b'--b\r\nContent-Disposition: form-data; name="file"; filename="paper.pdf"\r\nContent-Type: application/pdf\r\n\r\n'+b'x'*100
            events=[{'type':'http.request','body':first,'more_body':True},
                    {'type':'http.disconnect'} if disconnect else {'type':'http.request','body':b'x'*200,'more_body':False}]
            handles=[]
            def spool(*args: object,**kwargs: object):
                handle=SpooledTemporaryFile(*args,**kwargs);handles.append(handle);return handle
            async def receive():return events.pop(0)
            sent=[]
            async def send(event):sent.append(event)
            scope={'type':'http','asgi':{'version':'3.0'},'method':'POST','scheme':'http','path':'/api/documents/upload',
                   'raw_path':b'/api/documents/upload','query_string':b'','headers':[(b'content-type',b'multipart/form-data; boundary=b')],
                   'server':('test',80),'client':('local',1),'http_version':'1.1'}
            with patch('starlette.formparsers.SpooledTemporaryFile',side_effect=spool):
                await app(scope,receive,send)
            self.assertEqual(sent[0]['status'],400 if disconnect else 413)
            self.assertTrue(handles)
            self.assertTrue(all(handle.closed for handle in handles))
            state.accept_upload.assert_not_called()

    async def test_declared_body_rejected_without_consumption_and_health_reserved(self) -> None:
        downstream=AsyncMock()
        middleware=InputLimits(downstream,max_active=1)
        receive=AsyncMock()
        send=AsyncMock()
        scope={'type':'http','method':'POST','path':'/api/documents/upload','headers':[(b'content-length',b'50100001')]}
        await middleware(scope,receive,send)
        receive.assert_not_awaited();downstream.assert_not_awaited()
        self.assertEqual(send.call_args_list[0].args[0]['status'],413)
        middleware.active=1
        await middleware({**scope,'method':'GET','path':'/api/health','headers':[]},receive,send)
        downstream.assert_awaited_once()


class TestParserBoundaries(unittest.TestCase):
    def test_linux_seccomp_control_flow_without_claiming_host_enforcement(self) -> None:
        from src.cloud.parser_security import install_network_filter
        for machine,arch,network,clone,kill,ptrace in (
                ('x86_64',0xC000003E,41,56,62,101),('aarch64',0xC00000B7,198,220,129,117)):
            instructions=[]
            def prctl(operation: int,*args: object) -> int:
                if operation==22:
                    program=args[1]._obj
                    instructions.extend((row.code,row.jt,row.jf,row.k) for row in program.filter[:program.len])
                return 0
            with patch('src.cloud.parser_security.platform.machine',return_value=machine):
                install_network_filter(NS(prctl=prctl))
            def evaluate(number: int,arg: int = 0,architecture: int = arch) -> int:
                accumulator=0;pc=0
                while pc<len(instructions):
                    code,yes,no,value=instructions[pc]
                    if code==0x20:accumulator={0:number,4:architecture,16:arg}[value]
                    elif code==0x15:pc+=yes if accumulator==value else no
                    elif code==0x45:pc+=yes if accumulator&value else no
                    elif code==0x06:return value
                    else:raise AssertionError('Unexpected filter instruction')
                    pc+=1
                raise AssertionError('Unterminated filter')
            allow,deny=0x7FFF0000,0x00050001
            self.assertEqual(evaluate(network,2),deny)
            self.assertEqual(evaluate(network,1),allow)
            self.assertEqual(evaluate(clone,0),deny)
            self.assertEqual(evaluate(clone,0x10000),allow)
            self.assertEqual(evaluate(435),0x00050026)
            self.assertEqual(evaluate(ptrace),deny)
            self.assertEqual(evaluate(kill,os.getpid()),allow)
            self.assertEqual(evaluate(kill,os.getpid()+1),deny)
            self.assertEqual(evaluate(0,architecture=0),0)
            self.assertEqual(evaluate(0x40000000),deny)

    def test_real_cached_docling_parse_under_supervisor(self) -> None:
        from tests.test_parser import TestDoclingParser
        content=next(value for value in TestDoclingParser.test_parser_valid_pdf_conversion.__code__.co_consts
                     if isinstance(value,bytes) and value.startswith(b'%PDF'))
        with TemporaryDirectory() as root,staging_directory(root) as directory:
            (directory/'source.pdf').write_bytes(content)
            payload=parse_isolated(directory,'paper.pdf',settings(parser_timeout=90),threading.Event())
            self.assertEqual(payload['parse_metadata']['status'],'success')
            self.assertTrue(payload['chunks'])
            self.assertLess((directory/'parsed.json').stat().st_size,64_000_000)
        self.assertEqual(list(Path(root).iterdir()) if Path(root).exists() else [],[])

    @unittest.skipUnless(sys.platform=='linux','Linux kernel isolation requires a Linux host')
    def test_real_linux_filesystem_network_memory_limits(self) -> None:
        with TemporaryDirectory() as root:
            secret=Path(root)/'outside-secret';secret.write_text('fixture')
            with staging_directory(root) as directory:
                script=("import sys,os,json,ctypes,socket;from pathlib import Path;"
                        "sys.path.insert(0,sys.argv[1]);from src.cloud.parser_security import restrict_child;"
                        "restrict_child(dict(memory_mb=128,cpu_seconds=2,timeout=5,parent_pid=os.getppid()));"
                        "checks=[]\n"
                        "for call in (lambda:Path(sys.argv[2]).read_text(),lambda:socket.socket(socket.AF_INET),"
                        "lambda:ctypes.CDLL(None).socket(2,1,0)):\n"
                        " try: result=call();checks.append(result==-1)\n"
                        " except PermissionError:checks.append(True)\n"
                        "try: huge=bytearray(256*1024*1024);checks.append(False)\n"
                        "except MemoryError:checks.append(True)\n"
                        "Path('checks.json').write_text(json.dumps(checks))")
                result=subprocess.run([sys.executable,'-I','-B','-c',script,str(Path(__file__).resolve().parents[1]),str(secret)],
                                      cwd=directory,capture_output=True,timeout=10)
                self.assertEqual(result.returncode,0,'Linux isolation prerequisites unavailable')
                self.assertEqual(json.loads((directory/'checks.json').read_text()),[True]*4)
                # PR_SET_PDEATHSIG is inspected rather than simulated by killing
                # the test runner; restart/lease recovery is tested separately.

    def test_structural_preflight_page_dimension_and_pixel_limits(self) -> None:
        spec={'max_pages':2,'max_page_points':2000,'max_page_pixels':16_000_000,'max_render_pixels':200_000_000}
        self.assertEqual(structural_preflight(pdf_bytes(2),spec),2)
        for content,changed in ((b'%PDF-1.7 invalid',spec),(pdf_bytes(3),spec),
                                (pdf_bytes(width=3000),spec),(pdf_bytes(),{**spec,'max_render_pixels':10})):
            with self.assertRaises(ValueError):structural_preflight(content,changed)

    def test_real_preflight_in_keyless_process_and_temporary_cleanup(self) -> None:
        with TemporaryDirectory() as root:
            cfg=settings(parser_staging_root=root)
            preflight_pdf(pdf_bytes(),'paper.pdf',cfg)
            self.assertEqual(list(Path(root).iterdir()),[])
            for content in (b'%PDF-1.7 malformed',b'',pdf_bytes(2)):
                with self.assertRaises(HTTPException):preflight_pdf(content,'paper.pdf',replace(cfg,max_pages=1))
                self.assertEqual(list(Path(root).iterdir()),[])

    def run_child(self, directory: Path, action: str, cfg: Settings, cancel: threading.Event | None = None) -> dict:
        original=subprocess.Popen
        helper="import json,os,time;from pathlib import Path;p=Path(os.getcwd());\nwhile not (p/'budget.ready').exists():time.sleep(.01)\n"+action
        def child(command: list[str], **kwargs: object):
            return original([sys.executable,'-I','-B','-c',helper],**kwargs)
        with patch('src.cloud.isolation.subprocess.Popen',side_effect=child):
            return parse_isolated(directory,'paper.pdf',cfg,cancel or threading.Event())

    def test_timeout_crash_abnormal_exit_output_and_cancellation_cleanup(self) -> None:
        with TemporaryDirectory() as root:
            cases=[("time.sleep(5)",settings(parser_timeout=1),'parser_timeout'),
                   ("os._exit(7)",settings(),'parser_abnormal_exit'),
                   ("(p/'parsed.json').write_bytes(b'x'*100)",settings(max_parser_output_bytes=16),'parser_output_limit')]
            for action,cfg,code in cases:
                with staging_directory(root) as directory:
                    with self.assertRaises(ParserFailure) as error:self.run_child(directory,action,cfg)
                    self.assertEqual(error.exception.code,code)
                self.assertEqual(list(Path(root).iterdir()),[])
            cancel=threading.Event();timer=threading.Timer(.3,cancel.set);timer.start()
            try:
                with staging_directory(root) as directory:
                    with self.assertRaises(ParserFailure) as error:self.run_child(directory,'time.sleep(5)',settings(),cancel)
                    self.assertEqual(error.exception.code,'parser_cancelled')
            finally:timer.join()
            self.assertEqual(list(Path(root).iterdir()),[])

    def test_staging_budget_and_secret_filtered_environment(self) -> None:
        with TemporaryDirectory() as root,staging_directory(root) as directory:
            with patch.dict(os.environ,{'GROQ_API_KEY':'secret-do-not-pass','DATABASE_URL':'postgres://secret','AWS_SECRET_ACCESS_KEY':'key'}):
                result=self.run_child(directory,"(p/'parsed.json').write_text(json.dumps(dict(os.environ)))",settings())
            for key in ('GROQ_API_KEY','DATABASE_URL','AWS_SECRET_ACCESS_KEY'):
                self.assertNotIn(key,result)
            self.assertEqual(result['TMP'],str(directory.resolve()))
            self.assertEqual(result['HF_HUB_OFFLINE'],'1')
            with self.assertRaises(ParserFailure) as error:
                self.run_child(directory,"(p/'large.tmp').write_bytes(b'x'*1000);time.sleep(5)",settings(max_staging_bytes=500))
            self.assertEqual(error.exception.code,'parser_staging_limit')

    @unittest.skipUnless(os.name=='nt','Windows Job Object test; Linux has independent enforcement')
    def test_real_windows_memory_and_cpu_enforcement(self) -> None:
        for action,cpu in (('data=bytearray(512*1024*1024)',10),('while True:pass',1)):
            with TemporaryDirectory() as root:
                gate=Path(root)/'go'
                script="from pathlib import Path;import time\np=Path(r'"+str(gate)+"')\nwhile not p.exists():time.sleep(.01)\n"+action
                process=subprocess.Popen([sys.executable,'-I','-c',script],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                         creationflags=subprocess.CREATE_NO_WINDOW)
                job=WindowsMemoryJob(process,128*1024*1024,cpu)
                try:
                    gate.touch();process.wait(timeout=8)
                    self.assertNotEqual(process.returncode,0)
                finally:
                    job.close()
                    if process.poll() is None:process.kill()
                    process.wait(timeout=5)

    @unittest.skipUnless(os.name=='nt','Windows supervisor-death test; Linux requires its hosting test')
    def test_windows_supervisor_crash_terminates_parser_and_restart_cleans_staging(self) -> None:
        from src.cloud.parser_security import process_alive
        with TemporaryDirectory() as root:
            directory=Path(root)/'job-crashed';directory.mkdir()
            child_script="import os,time;from pathlib import Path;Path('child.pid').write_text(str(os.getpid()));time.sleep(30)"
            parent_script=("import sys,subprocess,time,os;from pathlib import Path;"
                           "sys.path.insert(0,sys.argv[1]);sys.path.insert(0,sys.argv[2]);"
                           "from src.cloud.isolation import WindowsMemoryJob;"
                           "Path('owner.json').write_text(__import__('json').dumps(dict(pid=os.getpid())));"
                           "p=subprocess.Popen([sys.executable,'-I','-c',sys.argv[3]],stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);"
                           "job=WindowsMemoryJob(p,128*1024*1024,10);time.sleep(30)")
            process=subprocess.Popen([sys._base_executable,'-I','-B','-c',parent_script,
                str(Path(__file__).resolve().parents[1]),str(Path(sys.prefix)/'Lib'/'site-packages'),child_script],
                cwd=directory,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
            try:
                deadline=time.monotonic()+8
                while not (directory/'child.pid').exists() and time.monotonic()<deadline:time.sleep(.05)
                self.assertTrue((directory/'child.pid').exists())
                child=int((directory/'child.pid').read_text())
                # Allow attachment to finish before abruptly killing the supervisor.
                time.sleep(.1);process.kill();process.wait(timeout=5)
                deadline=time.monotonic()+5
                while process_alive(child) and time.monotonic()<deadline:time.sleep(.05)
                self.assertFalse(process_alive(child))
                self.assertEqual(cleanup_staging(root),1)
            finally:
                if process.poll() is None:process.kill()
                process.wait(timeout=5)

    def test_restart_sweep_preserves_live_and_unmanaged_directories(self) -> None:
        with TemporaryDirectory() as root:
            for name,pid in (('job-dead',2**29),('job-live',os.getpid())):
                directory=Path(root)/name;directory.mkdir()
                (directory/'owner.json').write_text(json.dumps({'pid':pid}))
            (Path(root)/'job-unmanaged').mkdir()
            self.assertEqual(cleanup_staging(root),1)
            self.assertEqual({p.name for p in Path(root).iterdir()},{'job-live','job-unmanaged'})

    def test_missing_offline_assets_fail_without_network_or_ready_artifact(self) -> None:
        # Use a real text PDF from the existing parser fixture, with an empty cache.
        from tests.test_parser import TestDoclingParser
        content=next(value for value in TestDoclingParser.test_parser_valid_pdf_conversion.__code__.co_consts
                     if isinstance(value,bytes) and value.startswith(b'%PDF'))
        with TemporaryDirectory() as root,staging_directory(root) as directory:
            (directory/'source.pdf').write_bytes(content)
            with self.assertRaises(ParserFailure) as error:
                parse_isolated(directory,'paper.pdf',settings(parser_model_cache=str(Path(root)/'empty-models'),parser_timeout=90),threading.Event())
            self.assertEqual(error.exception.code,'parser_assets_missing')
            self.assertFalse((directory/'parsed.json').exists())
            self.assertLessEqual((directory/'failure.json').stat().st_size,256)


class TestProviderPolicy(unittest.TestCase):
    def test_groq_connection_read_server_error_exhaustion_and_recovery(self) -> None:
        from openai import APIConnectionError,APITimeoutError,InternalServerError
        request=httpx.Request('POST','https://fixture.invalid')
        failures=[APIConnectionError(request=request),APITimeoutError(request=request),
                  InternalServerError('private upstream body',response=httpx.Response(503,request=request),body={})]
        for failure in failures:
            client=MagicMock();client.chat.completions.create.side_effect=[failure,completion()]
            service=GenerationService(client=client)
            with patch.object(OperationBudget,'sleep'):
                self.assertEqual(service.generate_answer('private question',[evidence()]).finish_reason,'stop')
            self.assertEqual(client.chat.completions.create.call_count,2)
            client.chat.completions.create.side_effect=[failure]*3
            with patch.object(OperationBudget,'sleep'),self.assertRaises(GenerationError) as error:
                service.generate_answer('private question',[evidence()])
            self.assertEqual(client.chat.completions.create.call_count,5)
            self.assertNotIn('private upstream body',str(error.exception))

    def service(self,responses: list[object],retries: int = 2) -> tuple[JinaEmbeddingService,MagicMock]:
        client=MagicMock()
        client.post.side_effect=responses
        service=JinaEmbeddingService(api_key='offline-secret',http_client=client,max_retries=retries)
        service.rate_limiter=MagicMock()
        return service,client

    def response(self,status: int = 200,headers: dict | None = None,data: object = None) -> MagicMock:
        result=MagicMock(status_code=status,headers=headers or {})
        result.text='raw-body-secret passage question'
        result.json.return_value=data if data is not None else {'data':[{'index':0,'embedding':[.1]*1024}]}
        return result

    def test_timeouts_authentication_429_5xx_and_recovery(self) -> None:
        for failure in (httpx.ConnectTimeout('secret'),httpx.ReadTimeout('secret'),self.response(500),
                        self.response(429,{'retry-after':'2'}),self.response(429,{'retry-after':format_datetime(datetime.now(timezone.utc)+timedelta(seconds=5))})):
            service,client=self.service([failure,self.response()])
            with patch.object(OperationBudget,'sleep') as sleep:
                self.assertEqual(len(service.embed_query('private question')),1024)
            self.assertEqual(client.post.call_count,2)
            sleep.assert_called_once()
            timeout=client.post.call_args.kwargs['timeout']
            self.assertLessEqual(timeout.connect,5);self.assertLessEqual(timeout.read,15)
        for status in (400,401,403,404,422):
            service,client=self.service([self.response(status)])
            with self.assertRaises(ProviderError) as error:service.embed_query('question')
            self.assertNotIn('raw-body-secret',str(error.exception))
            self.assertEqual(client.post.call_count,1)

    def test_malformed_vectors_schema_and_retry_exhaustion(self) -> None:
        for data in ({'data':[]},{'data':[{'index':7,'embedding':[.1]}]},{'error':'sensitive body'},
                     {'data':[{'index':0,'embedding':[0.0]*1024}]},
                     {'data':[{'index':0,'embedding':[1e39]*1024}]}):
            service,client=self.service([self.response(data=data)])
            with self.assertRaises(ProviderError) as error:service.embed_query('private question')
            self.assertEqual(error.exception.code,'invalid_response')
            self.assertEqual(client.post.call_count,1)
            self.assertEqual(service._query_cache,{})
        service,client=self.service([self.response(503)]*3)
        with patch.object(OperationBudget,'sleep') as sleep,self.assertRaises(ProviderError):service.embed_query('question')
        self.assertEqual(client.post.call_count,3)
        self.assertEqual(sleep.call_count,2)  # No sleep after the final attempt.

    def test_retry_after_valid_invalid_and_bounded(self) -> None:
        self.assertEqual(retry_after('100000'),30)
        self.assertEqual(retry_after('2.5'),2.5)
        for value in ('nan','inf','-1','nonsense',None):self.assertIsNone(retry_after(value))
        stamp=format_datetime(datetime.now(timezone.utc)+timedelta(seconds=5))
        self.assertTrue(3<=retry_after(stamp)<=5)

    def test_cancellation_during_backoff_and_total_deadline(self) -> None:
        cancel=threading.Event()
        budget=OperationBudget.start(5,cancel)
        timer=threading.Timer(.05,cancel.set);timer.start()
        try:
            with self.assertRaises(ProviderError) as error:
                call_with_retry(lambda: (_ for _ in ()).throw(ProviderError('rate_limited',True,2)),budget)
            self.assertEqual(error.exception.code,'cancelled')
        finally:timer.join()
        with self.assertRaises(ProviderTimeout):
            call_with_retry(lambda: (_ for _ in ()).throw(ProviderError('rate_limited',True,2)),OperationBudget.start(.01))

    def test_groq_sdk_retry_owner_and_safe_typed_failure(self) -> None:
        with patch('openai.OpenAI') as factory:
            service=GenerationService(api_key='offline-secret')
            service._get_client()
            kwargs=factory.call_args.kwargs
            self.assertEqual(kwargs['max_retries'],0)
            self.assertLessEqual(kwargs['timeout'].connect,5)
            kwargs['http_client'].close()
        from openai import AuthenticationError, RateLimitError
        response=httpx.Response(401,request=httpx.Request('POST','https://fixture.invalid'))
        client=MagicMock()
        client.chat.completions.create.side_effect=AuthenticationError('body with question secret',response=response,body={})
        service=GenerationService(client=client)
        with self.assertRaises(GroqAuthenticationError) as error:service.generate_answer('question',[evidence()])
        self.assertNotIn('body with question',str(error.exception))
        self.assertEqual(client.chat.completions.create.call_count,1)
        response=httpx.Response(429,headers={'retry-after':'2'},request=httpx.Request('POST','https://fixture.invalid'))
        client.chat.completions.create.side_effect=[RateLimitError('secret body',response=response,body={}),completion()]
        with patch.object(OperationBudget,'sleep') as sleep:
            self.assertEqual(service.generate_answer('question',[evidence()]).finish_reason,'stop')
        sleep.assert_called_once_with(2)

    def test_real_slow_stream_total_deadline_and_output_size(self) -> None:
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args: object) -> None:pass
            def do_GET(self) -> None:
                self.send_response(200);self.send_header('Content-Length','1000');self.end_headers()
                try:
                    for _ in range(100):
                        self.wfile.write(b'x'*10);self.wfile.flush();time.sleep(.02)
                except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            url=f'http://127.0.0.1:{server.server_port}'
            with httpx.Client(transport=BudgetTransport(),trust_env=False) as client:
                started=time.monotonic()
                with operation_budget(.15),self.assertRaises((ProviderTimeout,httpx.TimeoutException)):
                    client.get(url,timeout=2)
                self.assertLess(time.monotonic()-started,.6)
            with httpx.Client(transport=BudgetTransport(response_limit=15),trust_env=False) as client:
                with operation_budget(2),self.assertRaises(ProviderError) as error:client.get(url)
            self.assertEqual(error.exception.code,'response_size_limit')
        finally:server.shutdown();server.server_close();thread.join(timeout=2)


class TestExecutionBoundaries(unittest.IsolatedAsyncioTestCase):
    async def test_cloud_status_poll_is_off_loop_and_terminal_subscriber_released(self) -> None:
        from src.api.routers.documents import stream_progress
        state=CloudState.__new__(CloudState)
        state.user=Principal(UID,'fixture',{}, {'role':'USER'})
        state._work_lock=threading.Lock();state._work_count=0;state._closing=False
        state.db=MagicMock()
        state.db.transaction.return_value.__enter__.return_value.execute.return_value.fetchone.return_value={'id':DOC}
        task=TaskRecord('task',DOC,'paper.pdf',status='ready')
        thread_ids=[]
        def get_task(document_id: str):thread_ids.append(threading.get_ident());return task
        state.get_task_by_document=get_task
        response=await stream_progress(DOC,state)
        self.assertEqual(sse_capacity.active,1)
        frames=[part async for part in response.body_iterator]
        self.assertEqual(len(frames),1);self.assertIn('ready',frames[0])
        self.assertEqual(sse_capacity.active,0)
        self.assertTrue(all(ident!=threading.get_ident() for ident in thread_ids))

    async def test_concurrency_user_isolation_rejection_and_release_after_error(self) -> None:
        slots=Capacity({'work':(2,1)},2)
        a=slots.acquire('work','a')
        with self.assertRaises(HTTPException) as error:slots.acquire('work','a')
        self.assertEqual(error.exception.status_code,429)
        b=slots.acquire('work','b')
        with self.assertRaises(HTTPException) as error:slots.acquire('work','c')
        self.assertEqual(error.exception.status_code,503)
        a();a();b();self.assertEqual(slots.active,0)
        with self.assertRaises(ValueError):await run_work('retrieval','a',lambda: (_ for _ in ()).throw(ValueError('failed')))
        self.assertEqual(capacity.active,0)

    async def test_timeout_retains_capacity_until_thread_finishes(self) -> None:
        stop=threading.Event();entered=threading.Event()
        def work():entered.set();stop.wait(1)
        try:
            with self.assertRaises(HTTPException) as error:await run_work('retrieval','isolated',work,timeout=.03)
            self.assertEqual(error.exception.status_code,504)
            with self.assertRaises(HTTPException):await run_work('retrieval','isolated',lambda:None)
        finally:stop.set()
        for _ in range(100):
            if not capacity.active:break
            await asyncio.sleep(.01)
        self.assertEqual(capacity.active,0)

    async def test_cloud_client_cleanup_waits_for_disconnected_work(self) -> None:
        runtime=MagicMock();state=CloudState(runtime,Principal(UID,'token',{}, {'role':'USER'}))
        state._generation_service=MagicMock()
        stop=threading.Event()
        def work():stop.wait(1)
        try:
            with self.assertRaises(HTTPException):await run_work('read',UID,work,state,timeout=.02)
            state.close();state._generation_service._client.close.assert_not_called()
        finally:stop.set()
        for _ in range(100):
            if not state._work_count:break
            await asyncio.sleep(.01)
        state._generation_service._client.close.assert_called_once()

    async def test_health_and_event_loop_remain_responsive_during_synthesis(self) -> None:
        app=create_app();doc,_=fixture();stop=threading.Event();entered=threading.Event()
        state=MagicMock();state.user=Principal(UID,'token',{}, {'role':'USER'})
        def load(_):entered.set();stop.wait(2);return DocumentRecord(DOC,'paper.pdf',b'','now',parsed_doc=doc,retrieval_service=MagicMock())
        state.get_document.side_effect=load
        state.get_generation_service.return_value=GenerationService(client=MagicMock())
        app.dependency_overrides[require_user]=lambda:state.user
        app.dependency_overrides[get_app_state]=lambda:state
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://fixture') as client:
            request=asyncio.create_task(client.post('/api/generation/'+DOC+'/synthesis',json={'question':'Accuracy?'}))
            for _ in range(100):
                if entered.is_set():break
                await asyncio.sleep(.01)
            self.assertTrue(entered.is_set())
            try:
                result=await asyncio.wait_for(client.get('/api/health'),.5)
                self.assertEqual(result.status_code,200)
                rejected=await client.post('/api/generation/'+DOC+'/synthesis',json={'question':'Accuracy?'})
                self.assertEqual(rejected.status_code,429)
            finally:stop.set();await request

    async def test_thread_event_delivery_coalesces_overflow_and_disconnect(self) -> None:
        with TemporaryDirectory() as root:
            state=AppState(cache_dir=root+'/cache',eval_storage_dir=root+'/eval',doc_storage_dir=root+'/docs',
                           figure_storage_dir=root+'/figures',usage_storage_dir=root+'/usage',parser=MagicMock())
            task=TaskRecord('task',DOC,'paper.pdf');state._tasks['task']=task
            stream=state.subscribe_task_events('task');await anext(stream)
            def deliver():
                for number in range(100):state.update_task_progress('task',2,'Parsing',number/100)
                state.update_task_progress('task',5,'Ready',1,status='ready')
            await asyncio.to_thread(deliver)
            await asyncio.sleep(.05)
            event=await asyncio.wait_for(anext(stream),1)
            self.assertEqual(event['status'],'ready')
            with self.assertRaises(StopAsyncIteration):await anext(stream)
            self.assertEqual(len(task.subscribers),0)
            task.status='processing'
            stream=state.subscribe_task_events('task');await anext(stream);await stream.aclose()
            self.assertEqual(len(task.subscribers),0)

    def test_rate_limits_are_isolated_by_user_and_operation(self) -> None:
        runtime=Runtime.__new__(Runtime)
        from collections import defaultdict,deque
        runtime._budgets=defaultdict(deque);runtime._budget_lock=threading.Lock()
        for _ in range(6):runtime.admit('a','/api/generation/p/synthesis')
        with self.assertRaises(HTTPException):runtime.admit('a','/api/generation/p/synthesis')
        runtime.admit('b','/api/generation/p/synthesis')
        runtime.admit('a','/api/retrieval/p/search')
        for _ in range(20):runtime.admit('a','/api/account/avatar','GET')


class TestPrivacyAndAccess(unittest.TestCase):
    def test_api_input_caps_reject_before_provider_requests(self) -> None:
        from pydantic import ValidationError
        from src.api.schemas import SearchRequest,SynthesisRequest
        from tests.test_guardrails import document
        self.assertEqual(len(SearchRequest(query='α'*4000).query),4000)
        for factory,kwargs in ((SearchRequest,{'query':'x'*4001}),
                               (SynthesisRequest,{'question':'x'*4001}),
                               (SearchRequest,{'query':'x','top_k':21}),
                               (SynthesisRequest,{'question':'x','temperature':float('nan')})):
            with self.assertRaises(ValidationError):factory(**kwargs)
        app=create_app();state=MagicMock()
        state.get_document.return_value.parsed_doc=document()
        app.dependency_overrides[require_user]=lambda:Principal(UID,'fixture',{}, {'role':'USER'})
        app.dependency_overrides[get_app_state]=lambda:state
        client=TestClient(app)
        cases=[(f'/api/generation/{DOC}/synthesis',{'question':'x','model':'unapproved'},400),
               (f'/api/retrieval/{DOC}/search',{'query':'x','ranking_config':{'results_boost':100}},400),
               (f'/api/retrieval/{DOC}/search',{'query':' '*4000},400),
               (f'/api/generation/{DOC}/synthesis',{'question':'x'*4001},422)]
        for path,payload,status in cases:self.assertEqual(client.post(path,json=payload).status_code,status)
        state.get_generation_service.return_value.ask_document.assert_not_called()
        state.get_document.return_value.retrieval_service.find_evidence.assert_not_called()

    def test_ordinary_search_does_not_record_content_and_optional_telemetry_failure(self) -> None:
        from src.api.routers.retrieval import search_evidence
        from src.api.schemas import SearchRequest
        state=MagicMock();state.runtime.settings.record_search_evaluations=False
        record=state.get_document.return_value
        record.parsed_doc.metadata.filename='paper.pdf'
        record.retrieval_service.find_evidence.return_value=[evidence()]
        # Inspect the synchronous handler; capacity is tested independently.
        search_evidence.__wrapped__(DOC,SearchRequest(query='private question'),state)
        state.eval_store.add_run.assert_not_called()
        state.runtime.settings.record_search_evaluations=True
        state.eval_store.add_run.side_effect=TelemetryStoreError()
        response=search_evidence.__wrapped__(DOC,SearchRequest(query='private question'),state)
        self.assertEqual(response.query,'private question')
        telemetry=MagicMock();telemetry.record_success.side_effect=TelemetryStoreError()
        client=MagicMock();client.chat.completions.create.return_value=completion()
        with self.assertLogs('src.generation',level='INFO') as logs:
            answer=GenerationService(client=client,usage_store=telemetry).generate_answer('private question',[evidence()])
        self.assertEqual(answer.finish_reason,'stop')
        self.assertIn('usage_write_failed',' '.join(logs.output))
        self.assertNotIn('private question',' '.join(logs.output))

    def test_redaction_and_bounded_metadata_do_not_retain_content(self) -> None:
        with patch.dict(os.environ,{'GROQ_API_KEY':'fixture-secret-value'}):
            for value in ('Bearer secret-token','password="private password"','refresh_token=secret-refresh',
                          'https://user:secret@db.example','https://site/?code=secret-code','fixture-secret-value'):
                self.assertNotIn(value,redact(value))
        with self.assertLogs('phase2.logs',level='INFO') as logs:
            safe_event(logging.getLogger('phase2.logs'),'failed',code='safe_code',question='private question',
                       passage='paper text',answer='full answer',document_id='x'*10000)
        self.assertLess(len(logs.output[0]),1200)
        for content in ('private question','paper text','full answer'):self.assertNotIn(content,logs.output[0])
        self.assertIn('code=safe_code',logs.output[0])
        record=logging.LogRecord('fixture',logging.ERROR,'',1,'failure',(),(RuntimeError,RuntimeError('private body'),None))
        PrivacyFilter().filter(record)
        self.assertIsNone(record.exc_info);self.assertNotIn('private body',record.getMessage())

    def test_corrupt_telemetry_is_explicit_and_preserved(self) -> None:
        with TemporaryDirectory() as root:
            for store in (UsageStore(root+'/usage'),EvaluationStore(root+'/evaluation')):
                store.storage_file.write_text('{broken private question',encoding='utf-8')
                before=store.storage_file.read_bytes()
                read=store.get_all_records if isinstance(store,UsageStore) else store.get_all_runs
                with self.assertRaises(TelemetryStoreError):read()
                self.assertEqual(store.storage_file.read_bytes(),before)
                if isinstance(store,UsageStore):
                    with self.assertRaises(TelemetryStoreError):store.record_failure('model','safe_code',1)
                    self.assertEqual(store.storage_file.read_bytes(),before)

    def test_cloud_usage_appends_without_reading_or_rewriting_history(self) -> None:
        state=MagicMock();store=CloudUsageStore(state)
        store.record_success('openai/gpt-oss-20b',1,1,2,0,1)
        state.db.transaction.assert_not_called()
        state.db.rpc.assert_called_once()
        self.assertEqual(state.db.rpc.call_args.args[0],'record_usage')

    def test_cors_public_routes_and_default_admin_credential_denial(self) -> None:
        with patch.dict(os.environ,{'FRONTEND_ORIGINS':'http://localhost:5173,https://research.example'}):
            client=TestClient(create_app())
            for origin,expected in (('https://research.example',200),('https://evil.example',400)):
                response=client.options('/api/documents',headers={'Origin':origin,'Access-Control-Request-Method':'GET'})
                self.assertEqual(response.status_code,expected)
            self.assertEqual(client.get('/api/health').status_code,200)
            self.assertEqual(client.get('/api/system/status').status_code,200)
            self.assertEqual(client.get('/api/admin/usage/overview',headers={'X-Admin-Key':'dev-admin-secret-key-change-in-prod'}).status_code,401)
        with patch.dict(os.environ,{'FRONTEND_ORIGINS':'*'}),self.assertRaises(ConfigurationError):frontend_origins()
        with self.assertRaises(ConfigurationError):Settings('https://fixture.supabase.co','p','postgres://researchlens_api@host/db','','').require_api()


class TestFreshAuthorization(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:await token_cache.clear()
    async def asyncTearDown(self) -> None:await token_cache.clear()

    async def test_cached_token_demotion_and_deactivation_keep_native_cache(self) -> None:
        from fastapi.security import HTTPAuthorizationCredentials
        from tests.test_cloud_auth import token,URL
        runtime=MagicMock();runtime.settings.supabase_url=URL;runtime.settings.publishable_key='public'
        connection=runtime.db.transaction.return_value.__enter__.return_value
        connection.execute.return_value.fetchone.return_value={'role':'ADMIN','is_active':True}
        native=MagicMock(status_code=200);native.json.return_value={'id':UID,'email_confirmed_at':'yes'}
        client=NS(get=AsyncMock(return_value=native))
        credentials=HTTPAuthorizationCredentials(scheme='Bearer',credentials=token())
        with patch('src.api.auth.get_runtime',return_value=runtime),patch('src.api.auth.get_auth_client',return_value=client):
            self.assertEqual((await require_user(credentials)).role,'ADMIN')
            connection.execute.return_value.fetchone.return_value={'role':'USER','is_active':True}
            self.assertEqual((await require_user(credentials)).role,'USER')
            connection.execute.return_value.fetchone.return_value={'role':'USER','is_active':False}
            with self.assertRaises(HTTPException) as error:await require_user(credentials)
            self.assertEqual(error.exception.status_code,403)
        self.assertEqual(client.get.await_count,1)


if __name__=='__main__':unittest.main()
