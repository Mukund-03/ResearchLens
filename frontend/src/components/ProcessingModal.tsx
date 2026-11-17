import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, CircleDashed, AlertCircle, ArrowRight } from 'lucide-react';
import { createProgressEventSource, getDocumentStatus, retryDocument } from '../api/client';
import type { ProgressSource, ProgressStatus } from '../api/client';
import { processingLabel, processingStages } from './processingStatus';
import { userError } from '../api/errors';
import { useDialog } from './useDialog';

interface ProcessingModalProps { documentId: string; filename: string; onComplete: (id: string) => void; onCancel: () => void }
export function ProcessingModal({ documentId, filename, onComplete, onCancel }: ProcessingModalProps) {
  const [task, setTask] = useState<ProgressStatus | null>(null);
  const [connectionError, setConnectionError] = useState('');
  const [retrying, setRetrying] = useState(false);
  const [revision, setRevision] = useState(0);
  const completed = useRef(false);
  const completeRef = useRef(onComplete); completeRef.current = onComplete;
  const dialog = useDialog(onCancel);
  useEffect(() => {
    let alive = true; let source: ProgressSource | null = null;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let completeTimer: ReturnType<typeof setTimeout> | null = null;
    let terminal = false;
    let polling = false; let failures = 0;
    completed.current = false;
    const accept = (data: ProgressStatus) => {
      if (!alive || terminal || data.document_id !== documentId) return;
      setTask(data); setConnectionError('');
      if (data.status === 'ready' || data.status === 'error') { terminal = true; source?.close(); if (timer) clearTimeout(timer); }
      if (data.status === 'ready' && !completed.current) {
        completed.current = true; completeTimer = setTimeout(() => { if (alive) completeRef.current(documentId); }, 700);
      }
    };
    const poll = async () => {
      try { const data = await getDocumentStatus(documentId); if (!alive) return; accept(data); failures = 0;
        if (data.status === 'ready' || data.status === 'error') return;
      } catch (error) { if (alive) { failures++; setConnectionError(userError(error, 'Updates paused. We will reconnect automatically.')); } }
      if (alive && !terminal) timer = setTimeout(poll, document.visibilityState === 'hidden' ? 10000 : Math.min(15000, 3000 * 2 ** Math.min(failures, 2)));
    };
    const fallback = () => { source?.close(); if (!alive || terminal || polling) return; polling = true; void poll(); };
    source = createProgressEventSource(documentId);
    source.onmessage = event => { try { accept(JSON.parse(event.data)); } catch { fallback(); } };
    source.onerror = fallback;
    // Refresh/revisit recovers durable status even if the stream is delayed.
    void getDocumentStatus(documentId).then(accept).catch(fallback);
    return () => { alive = false; source?.close(); if (timer) clearTimeout(timer); if (completeTimer) clearTimeout(completeTimer); };
  }, [documentId, revision]);
  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-academic-primary/40 p-3 sm:p-6">
    <section ref={dialog} role="dialog" aria-modal="true" aria-labelledby="processing-title" className="product-card w-full max-w-lg p-5 sm:p-8 max-h-[92dvh] overflow-y-auto">
      <p className="text-xs text-academic-secondary truncate mb-3" title={filename}>{filename}</p>
      <h1 id="processing-title" className="text-xl font-bold">{task?.status === 'ready' ? 'Ready to explore' : task?.status === 'error' ? 'Processing needs your attention' : 'Preparing your paper'}</h1>
      <p role="status" aria-live="polite" className="text-sm text-academic-secondary mt-2">{task ? processingLabel(task.stage) : 'Connecting to your paper…'}</p>
      <ol className="my-6 space-y-4">{processingStages.map((label, index) => {
        const done = task?.status === 'ready' || Boolean(task && task.stage > index + 1);
        const current = task?.stage === index + 1;
        return <li key={label} aria-current={current ? 'step' : undefined} className="flex gap-3 text-sm items-center">
          {done ? <CheckCircle2 className="text-academic-olive shrink-0" size={19}/> : current && task?.status !== 'error' ? <CircleDashed className="text-academic-olive animate-spin shrink-0" size={19}/> : <span className="h-5 w-5 rounded-full border border-academic-border shrink-0"/>}
          <span className={current ? 'font-semibold text-academic-olive' : 'text-academic-secondary'}>{label}</span>
        </li>;
      })}</ol>
      {connectionError && <p role="alert" className="text-sm text-amber-800 mb-4">{connectionError}</p>}
      {task?.status === 'error' && <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800 mb-4 flex gap-2"><AlertCircle size={19} className="shrink-0"/><p>We couldn't process this paper. Try again, or choose another PDF if the problem continues.</p></div>}
      <div className="flex flex-wrap gap-3">
        <button className="product-link flex-1" onClick={onCancel}>Back to library</button>
        {task?.status === 'error' && <button disabled={retrying} className="primary-button flex-1" onClick={async () => {
          setRetrying(true); try { await retryDocument(documentId); setTask(null); setRevision(value => value + 1); }
          catch (error) { setConnectionError(userError(error)); } finally { setRetrying(false); }
        }}>{retrying ? 'Restarting…' : 'Try again'}</button>}
        {task?.status === 'ready' && <button className="primary-button flex items-center gap-2" onClick={() => completeRef.current(documentId)}>Open paper<ArrowRight size={17}/></button>}
      </div>
      {task?.status !== 'error' && task?.status !== 'ready' && <p className="text-xs text-academic-secondary mt-4">You can leave this page. Processing continues, and your library will keep the latest status.</p>}
    </section>
  </div>;
}
