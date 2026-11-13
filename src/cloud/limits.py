"""ASGI byte and concurrency limits apply before multipart parsing."""
from __future__ import annotations
import asyncio
import json
import time
from starlette.formparsers import MultiPartException
from typing import Any
from starlette.responses import JSONResponse

MAX_PDF_BYTES = 50_000_000

class InputLimits:
    def __init__(self,app: Any,max_body: int=50_100_000,max_active: int=64) -> None:
        self.app=app
        self.max_body=max_body
        self.max_active=max_active
        self.active=0
        self.uploads=0

    async def __call__(self,scope: dict,receive: Any,send: Any) -> None:
        if scope['type']!='http':
            await self.app(scope,receive,send);return
        path = scope['path']
        body_limit = self.max_body if path == '/api/documents/upload' else (
            2_100_000 if path == '/api/me/avatar' else 1_100_000 if path == '/api/evaluation/import' else 64_000)
        headers=dict(scope.get('headers',[]))
        try: declared=int(headers.get(b'content-length',b'0'))
        except ValueError:
            await JSONResponse({'detail':'Invalid content length'},400)(scope,receive,send);return
        if declared<0 or declared>body_limit:
            await JSONResponse({'detail':'Request body exceeds upload limit'},413)(scope,receive,send);return
        upload=scope['method'] in ('POST','PUT','PATCH') and ('/upload' in scope['path'] or '/avatar' in scope['path'] or '/import' in scope['path'])
        public_liveness = path in ('/api/health', '/api/system/status')
        if not public_liveness and (self.active>=self.max_active or (upload and self.uploads>=2)):
            await JSONResponse({'detail':'Server busy. Retry shortly.'},429,headers={'Retry-After':'5'})(scope,receive,send);return
        total=0
        body_complete=False
        failure: tuple[int, str] | None = None
        deadline = time.monotonic() + (120 if upload else 30)
        async def limited_receive() -> dict:
            nonlocal total, failure, body_complete
            # After body admission, SSE's disconnect listener must remain live
            # for the stream lifetime rather than inherit the upload deadline.
            if body_complete:
                return await receive()
            if time.monotonic() >= deadline:
                failure = 408, 'request_body_timeout'
                raise MultiPartException('Request body deadline exceeded')
            try:
                event = await asyncio.wait_for(receive(), max(0.001, min(30, deadline-time.monotonic())))
            except TimeoutError:
                failure = 408, 'request_body_timeout'
                raise MultiPartException('Request body deadline exceeded') from None
            if event['type'] == 'http.disconnect':
                failure = 400, 'upload_interrupted'
                raise MultiPartException('Request body interrupted')
            if event['type']=='http.request':
                total+=len(event.get('body',b''))
                if total>body_limit:
                    failure = 413, 'request_body_limit'
                    # Starlette closes spooled files on MultiPartException.
                    raise MultiPartException('Request body exceeds limit')
                body_complete = not event.get('more_body',False)
            return event
        async def private_send(message: dict) -> None:
            if failure is not None:
                status, code = failure
                payload = json.dumps({'detail':'Request body admission failed','code':code}).encode()
                if message['type'] == 'http.response.start':
                    message['status'] = status
                    message['headers'] = [(b'content-type',b'application/json'),(b'content-length',str(len(payload)).encode())]
                elif message['type'] == 'http.response.body':
                    message['body'], message['more_body'] = payload, False
            if message['type']=='http.response.start':
                if scope['path'].startswith('/api/') and scope['path'] not in ('/api/health','/api/system/status'):
                    message['headers']=[(k,v) for k,v in message.get('headers',[]) if k.lower()!=b'cache-control']
                    message['headers'].extend([(b'cache-control',b'private, no-store'),(b'x-content-type-options',b'nosniff')])
            await send(message)
        if not public_liveness:self.active+=1
        if upload:self.uploads+=1
        try:
            await self.app(scope,limited_receive,private_send)
        finally:
            if not public_liveness:self.active-=1
            if upload:self.uploads-=1
