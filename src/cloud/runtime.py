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
from src.cloud.figure_assets import FigureAssetCache
from src.cloud.storage import Storage

logger = logging.getLogger(__name__)


class Runtime:
    def __init__(self, settings: Settings) -> None:
        settings.require_api()
        self.settings = settings
        self.db = Database(settings.database_url)
        self.figure_cache = FigureAssetCache()
        self.figure_storage = Storage(settings, reuse_connections=True)
        self.query_rate_config=RateLimitConfig(requests_per_minute=25,tokens_per_minute=25000,max_batch_tokens=20000,max_batch_inputs=50,safety_margin_tokens=1000)
        self.query_limiter=RollingWindowRateLimiter(self.query_rate_config)
        self._budgets: dict[str,deque]=defaultdict(deque)
        self._budget_lock=threading.Lock()

    def admit(self,user_id: str,path: str,method: str = 'POST') -> None:
        policies = {'generation':(6,15),'retrieval':(12,20),'draft':(2,4),'upload':(12,20),
                    'profile':(6,12),'evaluation_import':(4,8),'retry':(6,12),'figure':(180,360)}
        kind = ('figure' if method == 'GET' and '/figures/' in path and path.endswith('/image') else
                'generation' if path.endswith('/synthesis') else 'retrieval' if path.endswith('/search') else
                'draft' if '/draft-dataset/' in path else 'upload' if path.endswith('/upload') else
                'profile' if path.endswith('/avatar') and method in ('POST','PUT','PATCH','DELETE') else 'evaluation_import' if path.endswith('/evaluation/import') else
                'retry' if path.endswith('/retry') else None)
        if kind is None:
            return
        now=time.monotonic()
        with self._budget_lock:
            for key in list(self._budgets):
                queue=self._budgets[key]
                while queue and queue[0]<now-60: queue.popleft()
                if not queue: del self._budgets[key]
            per_user, globally=policies[kind]
            limits=[(kind+':'+user_id,per_user),(kind+':global',globally)]
            if any(len(self._budgets[key])>=limit for key,limit in limits):
                if kind == 'figure':
                    raise HTTPException(429, {'message': 'Image request budget exceeded. Retry shortly.', 'code': 'figure_rate_limited'},
                                        headers={'Retry-After':'60'})
                raise HTTPException(429,'Request budget exceeded. Retry shortly.',headers={'Retry-After':'60'})
            for key,_ in limits:self._budgets[key].append(now)



@lru_cache(maxsize=1)
def get_runtime() -> Runtime:
    try:
        return Runtime(Settings.from_env())
    except ConfigurationError as exc:
        logger.error('Supabase backend configuration failed: %s', exc)
        raise HTTPException(503, 'ResearchLens backend configuration is incomplete. Please contact the administrator.') from None
