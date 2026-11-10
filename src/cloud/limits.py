"""ASGI byte and concurrency limits apply before multipart parsing."""
from __future__ import annotations
from fastapi import HTTPException
from typing import Any
from starlette.responses import JSONResponse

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
        headers=dict(scope.get('headers',[]))
        try: declared=int(headers.get(b'content-length',b'0'))
        except ValueError:
            await JSONResponse({'detail':'Invalid content length'},400)(scope,receive,send);return
        if declared<0 or declared>self.max_body:
            await JSONResponse({'detail':'Request body exceeds upload limit'},413)(scope,receive,send);return
        upload=scope['method'] in ('POST','PUT','PATCH') and ('/upload' in scope['path'] or '/avatar' in scope['path'] or '/import' in scope['path'])
        if self.active>=self.max_active or (upload and self.uploads>=2):
            await JSONResponse({'detail':'Server busy. Retry shortly.'},429,headers={'Retry-After':'5'})(scope,receive,send);return
        total=0
        started=False
        async def limited_receive() -> dict:
            nonlocal total
            event=await receive()
            if event['type']=='http.request':
                total+=len(event.get('body',b''))
                if total>self.max_body: raise BodyTooLarge()
            return event
        async def private_send(message: dict) -> None:
            nonlocal started
            if message['type']=='http.response.start':
                started=True
                if scope['path'].startswith('/api/') and scope['path'] not in ('/api/health','/api/system/status'):
                    message['headers']=[(k,v) for k,v in message.get('headers',[]) if k.lower()!=b'cache-control']
                    message['headers'].extend([(b'cache-control',b'private, no-store'),(b'x-content-type-options',b'nosniff')])
            await send(message)
        self.active+=1
        if upload:self.uploads+=1
        try:
            await self.app(scope,limited_receive,private_send)
        except BodyTooLarge:
            if not started: await JSONResponse({'detail':'Request body exceeds upload limit'},413)(scope,receive,send)
        finally:
            self.active-=1
            if upload:self.uploads-=1

class BodyTooLarge(HTTPException):
    def __init__(self) -> None:
        super().__init__(413,'Request body exceeds upload limit')
