"""One retry owner and a deadline spanning pacing, transport and backoff.

The httpcore network backend caps *each* socket read/write at the remaining
deadline, including a peer that keeps sending small chunks. DNS is supplied by
the host resolver; deployments must configure a bounded resolver timeout.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import math
import random
import socket
import threading
import time
from typing import Any, Callable, Iterator, TypeVar

import httpcore
import httpx
from httpcore._backends.sync import SyncBackend, SyncStream


class ProviderError(RuntimeError):
    """Only server-created categories cross the adapter boundary."""

    def __init__(self, code: str, retryable: bool = False, retry_after: float | None = None) -> None:
        self.code, self.retryable, self.retry_after = code, retryable, retry_after
        super().__init__('Provider operation failed (' + code + '). Please retry or contact the operator.')


class ProviderTimeout(ProviderError, TimeoutError):
    pass


class ProviderAuthenticationError(ProviderError, PermissionError):
    pass


@dataclass
class OperationBudget:
    deadline: float
    cancel: threading.Event | None = None

    @classmethod
    def start(cls, seconds: float, cancel: threading.Event | None = None) -> OperationBudget:
        return cls(time.monotonic() + seconds, cancel)

    def remaining(self) -> float:
        if self.cancel is not None and self.cancel.is_set():
            raise ProviderError('cancelled')
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise ProviderTimeout('deadline_exceeded')
        return left

    def sleep(self, seconds: float) -> None:
        # Deadline/cancellation is checked during pacing as well as retry backoff.
        end = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < end:
            delay = min(0.1, end - time.monotonic(), self.remaining())
            if self.cancel is not None:
                self.cancel.wait(delay)
            else:
                time.sleep(delay)
        self.remaining()


current_budget: ContextVar[OperationBudget | None] = ContextVar('provider_budget', default=None)


@contextmanager
def operation_budget(seconds: float, cancel: threading.Event | None = None) -> Iterator[OperationBudget]:
    parent = current_budget.get()
    budget = OperationBudget.start(seconds, cancel)
    if parent is not None:
        budget.deadline = min(budget.deadline, parent.deadline)
        budget.cancel = cancel or parent.cancel
    token = current_budget.set(budget)
    try:
        budget.remaining()
        yield budget
    finally:
        current_budget.reset(token)


def socket_timeout(timeout: float | None) -> float | None:
    budget = current_budget.get()
    if budget is None:
        return timeout
    return min(timeout, budget.remaining()) if timeout is not None else budget.remaining()


class BudgetStream(httpcore.NetworkStream):
    def __init__(self, stream: httpcore.NetworkStream) -> None:
        self.stream = stream

    def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        return self.stream.read(max_bytes, socket_timeout(timeout))

    def write(self, buffer: bytes, timeout: float | None = None) -> None:
        # Bound each send even when the underlying stream would loop on a large body.
        for start in range(0, len(buffer), 16384):
            self.stream.write(buffer[start:start + 16384], socket_timeout(timeout))

    def start_tls(self, ssl_context: Any, server_hostname: str | None = None, timeout: float | None = None) -> BudgetStream:
        return BudgetStream(self.stream.start_tls(ssl_context, server_hostname, socket_timeout(timeout)))

    def get_extra_info(self, info: str) -> Any:
        return self.stream.get_extra_info(info)

    def close(self) -> None:
        self.stream.close()


class BudgetBackend(SyncBackend):
    def connect_tcp(self, host: str, port: int, timeout: float | None = None, **kwargs: Any) -> BudgetStream:
        try:addresses = socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
        except OSError:raise httpcore.ConnectError('Host resolution failed') from None
        last_error: Exception | None = None
        for family,kind,protocol,_,address in addresses:
            sock = socket.socket(family,kind,protocol)
            try:
                sock.settimeout(socket_timeout(timeout))
                local = kwargs.get('local_address')
                if local is not None:sock.bind((local,0))
                sock.connect(address)
                for option in kwargs.get('socket_options') or []:sock.setsockopt(*option)
                sock.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
                return BudgetStream(SyncStream(sock))
            except ProviderError:
                sock.close()
                raise
            except (OSError,TimeoutError) as error:
                sock.close()
                last_error=error
        if isinstance(last_error,socket.timeout):raise httpcore.ConnectTimeout('Connection timeout') from None
        raise httpcore.ConnectError('Connection failed') from None

    def connect_unix_socket(self, path: str, timeout: float | None = None, **kwargs: Any) -> BudgetStream:
        return BudgetStream(super().connect_unix_socket(path, socket_timeout(timeout), **kwargs))


class BoundedResponse(httpx.SyncByteStream):
    def __init__(self, stream: httpx.SyncByteStream, limit: int) -> None:
        self.stream, self.limit = stream, limit

    def __iter__(self) -> Iterator[bytes]:
        size = 0
        try:
            for part in self.stream:
                socket_timeout(None)
                size += len(part)
                if size > self.limit:
                    raise ProviderError('response_size_limit')
                yield part
        finally:
            self.stream.close()

    def close(self) -> None:
        self.stream.close()


class BudgetTransport(httpx.HTTPTransport):
    def __init__(self, response_limit: int = 4_000_000) -> None:
        super().__init__(retries=0, limits=httpx.Limits(max_connections=4, max_keepalive_connections=2))
        # httpx 0.28 / httpcore 1.0: this is the only private integration seam.
        # Regression tests exercise real sockets, headers, streaming and reuse.
        self._pool._network_backend = BudgetBackend()
        self.response_limit = response_limit

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        response = super().handle_request(request)
        if response.headers.get('content-encoding','identity').lower() != 'identity':
            response.close()
            raise ProviderError('invalid_response')
        response.stream = BoundedResponse(response.stream, self.response_limit)
        return response


def transport_timeout(read: float = 15.0) -> httpx.Timeout:
    return httpx.Timeout(connect=socket_timeout(5.0), read=socket_timeout(read),
                         write=socket_timeout(15.0), pool=socket_timeout(5.0))


def retry_after(value: Any, maximum: float | None = 30.0) -> float | None:
    if not isinstance(value, str):
        return None
    try:
        seconds = float(value)
    except ValueError:
        try:
            stamp = parsedate_to_datetime(value)
            if stamp.tzinfo is None:
                stamp = stamp.replace(tzinfo=timezone.utc)
            seconds = (stamp - datetime.now(timezone.utc)).total_seconds()
        except (TypeError, ValueError, OverflowError):
            return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return min(seconds, maximum) if maximum is not None else seconds


def status_failure(status: int, headers: Any = None) -> ProviderError:
    if status in (401, 403):
        return ProviderAuthenticationError('authentication_failed')
    if status == 429:
        return ProviderError('rate_limited', True, retry_after((headers or {}).get('retry-after'), maximum=None))
    if status == 408 or 500 <= status <= 599:
        return ProviderError('upstream_unavailable', True, retry_after((headers or {}).get('retry-after'), maximum=None))
    return ProviderError('model_unavailable' if status == 404 else 'invalid_request')


def classify_failure(error: Exception) -> ProviderError:
    if isinstance(error, ProviderError):
        return error
    status = getattr(error, 'status_code', None)
    if type(status) is int:
        return status_failure(status, getattr(getattr(error, 'response', None), 'headers', None))
    from openai import APIConnectionError, APITimeoutError
    if isinstance(error, (httpx.TimeoutException, APITimeoutError)):
        return ProviderTimeout('transport_timeout', True)
    if isinstance(error, (httpx.NetworkError, httpx.RemoteProtocolError, APIConnectionError)):
        return ProviderError('connection_failed', True)
    return ProviderError('invalid_response')


T = TypeVar('T')


def call_with_retry(call: Callable[[], T], budget: OperationBudget, retries: int = 2,
                    factor: float = 1.5, on_retry: Callable[[float, str], None] | None = None) -> T:
    for attempt in range(min(3, max(0, retries)) + 1):
        budget.remaining()
        try:
            result = call()
            budget.remaining()
            return result
        except Exception as error:
            failure = classify_failure(error)
            if not failure.retryable or attempt >= min(3, max(0, retries)):
                raise failure from None
            delay = failure.retry_after
            if delay is None:
                delay = min(30.0, factor * 2 ** attempt + random.uniform(0.0, 0.5))
            if delay >= budget.remaining():
                raise ProviderTimeout('deadline_exceeded') from None
            if on_retry is not None:
                on_retry(delay, failure.code)
            budget.sleep(delay)
    raise AssertionError('Unreachable retry state')
