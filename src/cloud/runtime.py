"""Lazy cloud services; never restores local application data."""
from __future__ import annotations
from functools import lru_cache
from collections import defaultdict, deque
import threading
import time
import logging
from src.embeddings import RateLimitConfig, RollingWindowRateLimiter
from fastapi import HTTPException
from src.cloud.database import Database
from src.cloud.settings import ConfigurationError, Settings

logger = logging.getLogger(__name__)


class Runtime:
    def __init__(self, settings: Settings) -> None:
        settings.require_api()
        self.settings = settings
        self.db = Database(settings.database_url)
        self.query_rate_config=RateLimitConfig(requests_per_minute=25,tokens_per_minute=25000,max_batch_tokens=20000,max_batch_inputs=50,safety_margin_tokens=1000)
        self.query_limiter=RollingWindowRateLimiter(self.query_rate_config)
        self._budgets: dict[str,deque]=defaultdict(deque)
        self._budget_lock=threading.Lock()

    def admit(self,user_id: str,path: str) -> None:
        if not any(part in path for part in ('/synthesis','/search','/draft-dataset/','/upload')):
            return
        kind='generation' if path.endswith('/synthesis') else 'work'
        now=time.monotonic()
        with self._budget_lock:
            for key in list(self._budgets):
                queue=self._budgets[key]
                while queue and queue[0]<now-60: queue.popleft()
                if not queue: del self._budgets[key]
            limits=[(kind+':'+user_id,6 if kind=='generation' else 12),(kind+':global',15 if kind=='generation' else 20)]
            if any(len(self._budgets[key])>=limit for key,limit in limits):
                raise HTTPException(429,'Request budget exceeded. Retry shortly.',headers={'Retry-After':'60'})
            for key,_ in limits:self._budgets[key].append(now)



@lru_cache(maxsize=1)
def get_runtime() -> Runtime:
    try:
        return Runtime(Settings.from_env())
    except ConfigurationError as exc:
        logger.error('Supabase backend configuration failed: %s', exc)
        raise HTTPException(503, 'ResearchLens backend configuration is incomplete. Please contact the administrator.') from None
