"""Admin-only operational observations; no content or provider responses retained."""
from __future__ import annotations
import re
import threading
import time
from datetime import datetime, timezone
from typing import Any
from fastapi import HTTPException
from src.cloud.database import DatabaseFailure
from src.cloud.storage import Storage
from src.observability import recent_operational_events
from src.provider_policy import operation_budget, current_budget

def now() -> str:
    return datetime.now(timezone.utc).isoformat()

class OperationsMonitor:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.last_probe: float | None = None
        self.observations: dict[str, dict[str, Any]] = {}

    def observe(self, name: str, call: Any, detail: str) -> None:
        started = time.monotonic()
        previous = self.observations.get(name, {})
        result = {'name': name, 'checked_at': now(), 'last_success_at': previous.get('last_success_at'),
                  'last_failure_at': previous.get('last_failure_at'), 'last_failure_category': previous.get('last_failure_category')}
        try:
            with operation_budget(20) as budget:
                budget.remaining()
                call()
                budget.remaining()
            result.update(status='healthy', detail=detail, last_success_at=now(), error_category=None)
        except Exception as error:
            category = getattr(error, 'code', None)
            if not isinstance(category, str) or not re.fullmatch(r'[a-z_]{1,80}', category):
                status = getattr(error, 'status_code', None)
                category = 'access_denied' if status in (401,403) else 'dependency_unavailable'
            result.update(status='unavailable', detail='The dependency check did not succeed.',
                          error_category=category, last_failure_category=category, last_failure_at=now())
        result['latency_ms'] = round((time.monotonic()-started)*1000, 2)
        result['_observed_at'] = time.monotonic()
        self.observations[name] = result

    def service(self, name: str) -> dict[str, Any]:
        result = dict(self.observations.get(name, {'name':name,'status':'unknown','checked_at':None,
                     'detail':'No external check has been run in this API process.'}))
        observed = result.pop('_observed_at', None)
        if observed is not None and time.monotonic() - observed > 300:
            result.update(status='unknown', detail='The last check is older than five minutes. Run a new check.')
        return result

    def snapshot(self, state: Any, user_id: str) -> dict[str, Any]:
        def database() -> None:
            with state.db.transaction(user_id) as connection:
                if connection.execute('select 1 as ok').fetchone()['ok'] != 1: raise ValueError('Invalid probe')
        with self.lock:
            self.observe('database', database, 'Restricted PostgreSQL transaction succeeded.')
            queue = None
            if self.observations['database']['status'] == 'healthy':
                try: queue = state.db.rpc('admin_operations', user_id=user_id)
                except DatabaseFailure: pass
            services = [self.service(name) for name in ('database','storage','jina','groq')]
            services.insert(0, {'name':'api','status':'healthy','checked_at':now(),'last_success_at':now(),
                                'detail':'This authenticated API request completed.'})
            active = queue.get('active_leases',0) if queue else 0
            expired = queue.get('expired_leases',0) if queue else 0
            services.append({'name':'worker','status':'degraded' if expired and active else 'unavailable' if expired else 'healthy' if active else 'unknown',
                             'checked_at':now(),'detail':'Expired processing leases observed.' if expired else 'Active processing leases observed.' if active else 'No active lease observed; idle worker liveness is unknown.',
                             'last_success_at':queue.get('last_worker_activity') if queue else None})
            services.append({'name':'queue','status':'healthy' if queue is not None else 'unknown','checked_at':now(),
                             'detail':'Read-only global counts loaded.' if queue is not None else 'Admin aggregate migration is unavailable.'})
            models = {}
            for name, factory in (('jina',state.get_embedding_service), ('groq',state.get_generation_service)):
                try:
                    model = factory().model
                    if isinstance(model,str) and re.fullmatch(r'[a-zA-Z0-9_./-]{1,120}',model): models[name] = model
                except Exception:
                    pass  # Optional configuration display does not affect health.
            return {'checked_at':now(),'services':services,'queue':queue,'events':recent_operational_events(),
                    'models':models,
                    'diagnostics_scope':'Last 100 safe events from this API process. Worker event detail stays in worker-host logs.'}

    def check_external(self, state: Any) -> None:
        with self.lock:
            if self.last_probe is not None and time.monotonic()-self.last_probe < 60: raise HTTPException(429,'Wait before checking again',headers={'Retry-After':'60'})
            self.last_probe = time.monotonic()
            def storage() -> None:
                client = Storage(state.runtime.settings)
                for bucket in ('research-pdfs','research-assets','profile-avatars'):
                    data = client.request('GET','bucket/'+bucket).json()
                    if data.get('id') != bucket or data.get('public') is not False: raise ValueError('Private bucket check failed')
            self.observe('storage', storage, 'Private bucket metadata checked; object reads/writes were not tested.')
            def jina() -> None:
                state.get_embedding_service().embed_query('ResearchLens connectivity check')
            def groq() -> None:
                service = state.get_generation_service()
                result = service._get_client().models.list()
                if not any(item.id == service.model for item in result.data): raise ValueError('Model unavailable')
            for name, call, detail in (
                ('jina', jina, 'One short embedding request succeeded with vector validation.'),
                ('groq', groq, 'Authenticated model listing succeeded; answer generation was not tested.'),
            ):
                budget = current_budget.get()
                try:
                    if budget is not None: budget.remaining()
                except Exception:
                    previous = self.service(name)
                    previous.update(status='unknown', detail='This check was not run because the operation ended.')
                    self.observations[name] = previous
                    continue
                self.observe(name, call, detail)

_monitors: dict[str, OperationsMonitor] = {}
_monitor_lock = threading.Lock()
def monitor(state: Any) -> OperationsMonitor:
    key = state.runtime.settings.supabase_url
    with _monitor_lock:
        if key not in _monitors:
            if len(_monitors) >= 4: _monitors.clear()
            _monitors[key] = OperationsMonitor()
        return _monitors[key]
