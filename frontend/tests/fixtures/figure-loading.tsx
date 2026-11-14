/** Local-only UI harness using real stored images; API authentication and delay are fixtures. */
import React, { useState } from 'react';
import { createRoot } from 'react-dom/client';
import { AuthContext } from '../../src/auth/AuthProvider';
import { apiClient } from '../../src/api/client';
import { PrivateImage } from '../../src/components/PrivateImage';
import { figureImageLoader } from '../../src/cache/figureCache';
import '../../src/index.css';

const folder = '/@fs/E:/Projects/ReasearchLens/benchmarks/figure_loading';
const corpus = await fetch(`${folder}/corpus.json`).then(r => r.json());
const records: { element: string; status: number; start: number; duration: number }[] = [];
const attempts = new Map<string, number>();
let failureMode = false, started = performance.now(), firstImage = 0, loaded = new Set<string>();
let active = 0, maxActive = 0;

apiClient.get = (async (url: string, config: { signal: AbortSignal }) => {
  const element = url.split('/figures/')[1]?.split('/image')[0] || '';
  const original = element.split('_stress')[0];
  const n = attempts.get(element) || 0; attempts.set(element, n + 1);
  const begin = performance.now(); let status = 200;
  active++; maxActive = Math.max(maxActive, active);
  try {
    await new Promise<void>((resolve, reject) => {
      const abort = () => { clearTimeout(timer); reject({ code: 'ERR_CANCELED' }); };
      const timer = setTimeout(() => { config.signal.removeEventListener('abort', abort); resolve(); }, 150);
      config.signal.addEventListener('abort', abort, { once: true });
    });
    if (failureMode && n === 0 && element === corpus.figures[0].element_id) {
      status = 429; throw { response: { status, headers: { 'retry-after': '1' } } };
    }
    const r = await fetch(`${folder}/assets/${original}.png`, { signal: config.signal });
    if (!r.ok) { status = r.status; throw { response: { status, headers: {} } }; }
    return { data: await r.blob() };
  } finally { active--; records.push({ element, status, start: begin-started, duration:performance.now()-begin }); }
}) as typeof apiClient.get;

function Harness() {
  const [count, setCount] = useState(40), [version, setVersion] = useState(0), [mounted, setMounted] = useState(true);
  const [revision, setRevision] = useState(corpus.revision_id), [summary, setSummary] = useState('');
  const auth = { account: { user_id:'figure-fixture-user' }, session: null, loading:false, error:null,
    isRecovery:false, refresh:async () => null, exitRecovery:() => {} } as React.ContextType<typeof AuthContext>;
  const update = () => setSummary(JSON.stringify({ count, loaded:loaded.size, requests:records.length, maxActive,
    rateLimited:records.filter(r=>r.status===429).length, duplicateRequests:records.length-attempts.size,
    firstImageMs:Math.round(firstImage), elapsedMs:Math.round(performance.now()-started), ...figureImageLoader.stats },null,2));
  const reset = (next: number, retry: boolean) => {
    figureImageLoader.clear(); records.length=0; attempts.clear(); loaded=new Set(); firstImage=0;
    maxActive=0; started=performance.now(); failureMode=retry;
    Object.keys(figureImageLoader.stats).forEach(key => (figureImageLoader.stats as unknown as Record<string, number>)[key]=0);
    setCount(next); setVersion(v=>v+1); window.scrollTo(0,0);
  };
  const scan = async () => {
    window.scrollTo(0,0);
    while (window.scrollY + window.innerHeight < document.documentElement.scrollHeight - 10) {
      await new Promise(r=>setTimeout(r,600)); window.scrollBy(0,window.innerHeight-180); update();
    }
    await new Promise(r=>setTimeout(r,1500)); update();
  };
  return <AuthContext.Provider value={auth}>
    <header className="sticky top-0 z-20 bg-white p-3 border-b border-[#EAE8E0]">
      <h1 className="font-bold">Figure loading validation — local API fixture, real stored image bytes</h1>
      <p className="text-xs">{corpus.filename}. 40 real figures; 100 mode repeats source images with distinct fixture IDs.</p>
      <div className="flex flex-wrap gap-3 py-2 text-sm">
        <button onClick={()=>reset(40,false)}>Reset 40</button><button onClick={()=>reset(100,false)}>Stress 100</button>
        <button onClick={()=>reset(40,true)}>Inject one 429</button><button onClick={()=>void scan()}>Scroll through all</button>
        <button onClick={()=>setMounted(v=>!v)}>Toggle gallery</button><button onClick={()=>setRevision('44444444-4444-4444-8444-444444444444')}>Switch revision</button>
        <button onClick={update}>Read measurements</button>
      </div><pre className="text-xs max-h-36 overflow-auto" aria-label="Measurements">{summary}</pre>
    </header>
    {mounted && <main key={version} className="grid grid-cols-2 gap-4 p-4 max-w-5xl mx-auto">
      {Array.from({length:count},(_,i)=> {
        const source=corpus.figures[i%40], element=i<40 ? source.element_id : `${source.element_id}_stress${i}`;
        return <article key={element} className="border border-[#EAE8E0] rounded p-3 bg-[#FDFCF8]">
          <h2>Figure {i+1} · Page {source.page_no}</h2>
          <PrivateImage documentId={corpus.document_id} revisionId={revision} elementId={element}
            src={`/api/documents/${corpus.document_id}/figures/${element}/image`} alt={`Figure ${i+1}`} className="object-contain"
            onLoad={()=>{ loaded.add(element); if (!firstImage) firstImage=performance.now()-started; update(); }} />
          <p className="text-xs">{source.caption || 'Extracted image'}</p>
        </article>;
      })}
    </main>}
  </AuthContext.Provider>;
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><Harness /></React.StrictMode>);
