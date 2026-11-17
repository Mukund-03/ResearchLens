import { useEffect, useRef, useState } from 'react';
import { Activity, RefreshCw } from 'lucide-react';
import { apiClient } from '../api/client';
import { userError } from '../api/errors';
interface Service { name: string; status: 'healthy' | 'degraded' | 'unavailable' | 'unknown'; detail: string; checked_at?: string; last_success_at?: string; last_failure_at?: string; last_failure_category?: string; latency_ms?: number }
interface Snapshot {
  models?: Record<string,string>;
  checked_at: string; services: Service[]; diagnostics_scope: string; events: Record<string,string>[];
  queue: { counts: Record<string,number>; recent_jobs: { id: string; ingestion_status: string; progress_stage: number; attempt_count: number; updated_at: string; error_category: string | null }[]; latest_ready?: string } | null;
}
const names: Record<string,string> = { api:'API', database:'Database', storage:'Supabase Storage', worker:'Worker', queue:'Ingestion queue', jina:'Jina embeddings', groq:'Groq generation' };
const colors: Record<string,string> = { healthy:'bg-emerald-50 text-emerald-800', degraded:'bg-amber-50 text-amber-800', unavailable:'bg-red-50 text-red-800', unknown:'bg-academic-muted text-academic-secondary' };
const date = (value?: string) => value ? new Date(value).toLocaleString() : 'Not observed';
export function AdminOperations({onBusyChange}:{onBusyChange?:(busy:boolean)=>void}) {
  const [data,setData] = useState<Snapshot | null>(null); const [error,setError] = useState(''); const [busy,setBusy] = useState(false);
  const alive = useRef(true); const pending = useRef(false);
  const load = async (external = false) => {
    if (pending.current) return; pending.current = true; setBusy(true); onBusyChange?.(true); setError('');
    const started = performance.now();
    try {
      const result = external ? await apiClient.post<Snapshot>('/api/admin/operations/check') : await apiClient.get<Snapshot>('/api/admin/operations');
      const api = result.data.services.find(service => service.name === 'api'); if (api) api.latency_ms = Math.round(performance.now()-started);
      if (alive.current) setData(result.data);
    } catch (failure) {
      if (alive.current) {
        const status = (failure as { response?: { status?: number } })?.response?.status;
        setError(status === 404
          ? 'Health and diagnostics are unavailable on this backend. Restart or update the API, then try again.'
          : userError(failure, 'Operations data is unavailable. Please try again.'));
      }
    }
    finally { pending.current = false; if (alive.current) { setBusy(false); onBusyChange?.(false); } }
  };
  useEffect(() => { alive.current = true; void load(); return () => { alive.current = false; }; }, []);
  return <div className="space-y-6">
    <section className="product-card p-5 sm:p-6"><div className="flex flex-wrap items-center justify-between gap-4">
      <div><h2 className="font-semibold text-lg flex items-center gap-2"><Activity size={20}/>System health</h2><p className="text-sm text-academic-secondary mt-1">Observed checks, not configuration indicators. Last loaded: {date(data?.checked_at)}</p></div>
      <div className="flex flex-wrap gap-2"><button disabled={busy} className="product-link border border-academic-border" onClick={() => void load()}><RefreshCw size={16}/><span className="ml-2">Refresh</span></button><button disabled={busy} className="primary-button" onClick={() => void load(true)}>{busy ? 'Checking…' : 'Check external services'}</button></div>
    </div><p className="text-xs text-academic-secondary mt-3">External checks inspect private bucket metadata, make one short Jina embedding request, and list Groq models. Normal provider retry limits apply. These checks may consume Jina quota; generation quality is not tested.</p></section>
    {error && <p role="alert" className="product-card p-4 text-red-800">{error}</p>}
    {!data && busy && <p role="status">Loading operational observations…</p>}
    {data && <>
      {data.models && <section className="product-card p-5 text-sm"><h2 className="font-semibold">Configured models</h2><p className="text-xs text-academic-secondary mt-1">Configuration describes the integration and does not establish service health.</p><dl className="mt-3 space-y-2 break-words">{Object.entries(data.models).map(([name,model]) => <div key={name}><dt className="inline font-medium">{names[name]}: </dt><dd className="inline font-mono text-xs">{model}</dd></div>)}</dl></section>}
      <div className="grid sm:grid-cols-2 xl:grid-cols-3 gap-4">{data.services.map(service => <article key={service.name} className="product-card p-5 min-w-0">
        <div className="flex items-center justify-between gap-2"><h3 className="font-semibold">{names[service.name] || service.name}</h3><span className={`rounded-full px-2 py-1 text-xs capitalize ${colors[service.status] || colors.unknown}`}>{service.status}</span></div>
        <p className="text-sm text-academic-secondary my-3">{service.detail}</p><dl className="text-xs space-y-1 break-words">
          <div>Checked: {date(service.checked_at)}</div><div>Latest success: {date(service.last_success_at)}</div>
          {service.latency_ms !== undefined && <div>Check latency: {service.latency_ms} ms</div>}
          {service.last_failure_at && <div>Last failure: {date(service.last_failure_at)} · {service.last_failure_category}</div>}
        </dl>
      </article>)}</div>
      <section className="product-card p-5"><h2 className="font-semibold text-lg">Ingestion activity</h2>
        {data.queue ? <><div className="flex flex-wrap gap-4 py-4 text-sm">{Object.entries(data.queue.counts).map(([state,count]) => <span key={state} className="rounded-lg bg-academic-muted p-3"><strong>{count}</strong> {state.replace('_',' ')}</span>)}</div>
        <div className="overflow-x-auto"><table className="w-full text-sm text-left"><thead><tr><th>Document</th><th>Status</th><th>Stage</th><th>Retries</th><th>Last update</th><th>Safe category</th></tr></thead><tbody>{data.queue.recent_jobs.map(job => <tr key={job.id} className="border-t border-academic-border"><td className="p-3 font-mono text-xs">{job.id.slice(0,8)}</td><td>{job.ingestion_status}</td><td>{job.progress_stage}</td><td>{Math.max(0,job.attempt_count-1)}</td><td className="whitespace-nowrap">{date(job.updated_at)}</td><td>{job.error_category || '—'}</td></tr>)}</tbody></table></div></> : <p className="text-sm text-academic-secondary mt-3">Global queue observations require the reviewed admin aggregate migration. No counts are assumed.</p>}
      </section>
      <section className="product-card p-5"><h2 className="font-semibold text-lg">Recent diagnostics</h2><p className="text-xs text-academic-secondary mt-2">{data.diagnostics_scope}</p>
        {data.events.length === 0 ? <p className="text-sm text-academic-secondary mt-4">No failures recorded in this API process.</p> : <ul className="mt-4 divide-y divide-academic-border">{data.events.map((event,index) => <li key={index} className="py-3 text-xs break-words space-y-1"><p>{date(event.timestamp)} · {event.event}</p><p className="font-mono">{event.code || 'category unknown'} {event.operation || ''}</p>{event.db_error_type && <p>{event.db_error_type} · SQLSTATE {event.db_sqlstate} · {event.db_phase} · {event.db_duration}s</p>}</li>)}</ul>}
      </section>
    </>}
  </div>;
}
