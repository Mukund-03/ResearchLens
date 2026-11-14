"""No waiting queue: admitted synchronous work runs in a fixed-size executor.

Capacity stays charged to work that outlives a disconnected HTTP caller. Status
polls have their own small executor; parser jobs remain in the durable worker.
"""
from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from functools import wraps
import inspect
import logging
import threading
import time
from typing import Any, Callable
from uuid import uuid4

from fastapi import HTTPException
from starlette.types import ASGIApp, Receive, Scope, Send
from src.provider_policy import operation_budget
from src.observability import safe_event

logger = logging.getLogger(__name__)
figure_read_context: ContextVar[bool] = ContextVar('figure_read_admission', default=False)


class FigureReadAdmission:
    """Scope admission for the unchanged fresh-profile authorization dependency."""
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get('path', '')
        figure = (scope['type'] == 'http' and scope.get('method') == 'GET'
                  and path.startswith('/api/documents/') and '/figures/' in path and path.endswith('/image'))
        token = figure_read_context.set(figure)
        try:
            await self.app(scope, receive, send)
        finally:
            figure_read_context.reset(token)


class Capacity:
    def __init__(self, limits: dict[str, tuple[int, int]], total: int) -> None:
        self.limits, self.total = limits, total
        self.active = 0
        self.operations: dict[str, int] = {}
        self.users: dict[tuple[str, str], int] = {}
        self.lock = threading.Lock()

    def acquire(self, operation: str, user: str) -> Callable[[], None]:
        global_limit, user_limit = self.limits[operation]
        key = operation, user
        with self.lock:
            if self.users.get(key, 0) >= user_limit:
                if operation == 'figure':
                    raise HTTPException(429, {'message': 'Image capacity exceeded. Retry shortly.', 'code': 'figure_capacity_exceeded'},
                                        headers={'Retry-After': '5'})
                raise HTTPException(429, 'Operation capacity exceeded. Retry shortly.', headers={'Retry-After': '5'})
            if self.active >= self.total or self.operations.get(operation, 0) >= global_limit:
                raise HTTPException(503, 'Operation capacity unavailable. Retry shortly.', headers={'Retry-After': '5'})
            self.active += 1
            self.operations[operation] = self.operations.get(operation, 0) + 1
            self.users[key] = self.users.get(key, 0) + 1
        released = False

        def release() -> None:
            nonlocal released
            with self.lock:
                if released:
                    return
                released = True
                self.active -= 1
                self.operations[operation] -= 1
                self.users[key] -= 1
                if not self.users[key]:
                    del self.users[key]
        return release


capacity = Capacity({'generation': (2, 1), 'retrieval': (2, 1), 'draft': (1, 1),
                     'upload': (2, 1), 'read': (6, 3), 'figure': (3, 3), 'evaluation': (2, 1), 'profile': (2, 1)}, 8)
status_capacity = Capacity({'status': (4, 2), 'figure_auth': (3, 3)}, 4)
sse_capacity = Capacity({'sse': (16, 2)}, 16)
executor = ThreadPoolExecutor(max_workers=8, thread_name_prefix='researchlens-api')
status_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix='researchlens-status')


async def run_work(operation: str, user: str, call: Callable[[], Any], state: Any = None,
                   timeout: float = 120.0) -> Any:
    if operation == 'status' and figure_read_context.get():
        operation = 'figure_auth'
    is_status = operation in ('status', 'figure_auth')
    slots = status_capacity if is_status else capacity
    release = slots.acquire(operation, user)
    cancelled = threading.Event()
    if state is not None and hasattr(type(state), 'begin_work'):
        state.begin_work()

    def work() -> Any:
        started = time.monotonic()
        request_id = str(uuid4())
        outcome, code = 'success', None
        try:
            with operation_budget(timeout, cancelled):
                return call()
        except BaseException as error:
            outcome, code = 'failed', getattr(error,'code','operation_failed')
            raise
        finally:
            release()
            if state is not None and hasattr(type(state), 'end_work'):
                state.end_work()
            safe_event(logger,'api_operation_finished',request_id=request_id,user_id=user,stage=operation,
                       outcome=outcome,code=code,duration=time.monotonic()-started)

    try:
        future = (status_executor if is_status else executor).submit(work)
    except BaseException:
        release()
        if state is not None and hasattr(type(state), 'end_work'):
            state.end_work()
        raise
    wrapped = asyncio.wrap_future(future)
    # Retrieve abandoned failures without logging document/provider exception text.
    wrapped.add_done_callback(lambda completed: completed.exception() if not completed.cancelled() else None)
    try:
        return await asyncio.wait_for(asyncio.shield(wrapped), timeout)
    except TimeoutError:
        cancelled.set()
        raise HTTPException(504, 'Operation deadline exceeded. Please retry.') from None
    except asyncio.CancelledError:
        cancelled.set()
        raise


def bounded(operation: str) -> Callable:
    def decorate(function: Callable) -> Callable:
        @wraps(function)
        async def wrapper(*args: Any, **kwargs: Any) -> Any:
            bound = inspect.signature(function).bind(*args, **kwargs)
            state = bound.arguments.get('state')
            principal = bound.arguments.get('user') or bound.arguments.get('principal') or getattr(state, 'user', None)
            user = getattr(principal, 'user_id', 'offline-test')
            return await run_work(operation, user, lambda: function(*args, **kwargs), state)
        # Resolve annotations in the original module, not this decorator module.
        wrapper.__signature__ = inspect.signature(function, eval_str=True)
        return wrapper
    return decorate
