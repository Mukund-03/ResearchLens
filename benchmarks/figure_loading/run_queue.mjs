/** Real HTTP + real image bytes; viewport events are simulated, not a browser scrolling measurement. */
import { readFileSync, writeFileSync } from 'node:fs';
import { loadTs } from '../../frontend/tests/loadTs.mjs';

const { ImageLoader, imageKey } = loadTs('../../frontend/src/cache/imageLoader.ts');
const corpus = JSON.parse(readFileSync(new URL('./corpus.json', import.meta.url)));
const base = 'http://127.0.0.1:8766';
const percentile = (values, fraction) => [...values].sort((a,b)=>a-b)[Math.ceil(values.length*fraction)-1];

async function run(count) {
  await fetch(base+'/fixture/reset',{method:'POST'});
  let active = 0, maxActive = 0, firstReceived = null, requests = 0, statuses = [];
  const timings = [], batches = [];
  const loader = new ImageLoader(async (src,signal) => {
    const begin = performance.now(); requests++; active++; maxActive=Math.max(maxActive,active);
    try {
      const response = await fetch(base+src,{signal}); statuses.push(response.status);
      if (!response.ok) throw {response:{status:response.status,headers:{'retry-after':response.headers.get('retry-after')}}};
      return await response.blob();
    } finally { active--; timings.push(performance.now()-begin); }
  });
  const started = performance.now();
  // Four cards approach the simulated viewport at a time. No requests for the other 36/96 at mount.
  for (let offset=0;offset<count;offset+=4) {
    const begin = performance.now();
    const cards=Array.from({length:Math.min(4,count-offset)},(_,n)=> {
      const i=offset+n, source=corpus.figures[i%corpus.figures.length];
      const id=i<corpus.figures.length ? source.element_id : `${source.element_id}_stress${i}`;
      const key=imageKey('fixture',corpus.document_id,corpus.revision_id,id);
      const src=`/api/documents/${corpus.document_id}/figures/${id}/image?revision_id=${corpus.revision_id}`;
      // Two mounted consumers (gallery and reader/modal) exercise shared inflight deduplication.
      return Promise.all([loader.load(key,src),loader.load(key,src)]).then(([blob])=> {
        if (firstReceived===null) firstReceived=performance.now()-started;
        if (blob.size===0) throw new Error('Empty figure');
      });
    });
    await Promise.all(cards); batches.push(performance.now()-begin);
  }
  const elapsed = performance.now()-started;
  // Remounting the visited gallery should produce no additional requests.
  const beforeRemount=requests;
  for(let i=0;i<count;i++) {
    const source=corpus.figures[i%corpus.figures.length], id=i<corpus.figures.length ? source.element_id : `${source.element_id}_stress${i}`;
    await loader.load(imageKey('fixture',corpus.document_id,corpus.revision_id,id),
      `/api/documents/${corpus.document_id}/figures/${id}/image?revision_id=${corpus.revision_id}`);
  }
  const backend=await fetch(base+'/fixture/metrics').then(r=>r.json());
  const result={count,simulated_viewport:true,live_authenticated_browser:false,first_blob_received_ms:firstReceived,
    total_eligible_ms:elapsed,average_batch_ms:batches.reduce((a,b)=>a+b)/batches.length,p95_batch_ms:percentile(batches,.95),
    max_concurrent_frontend_requests:maxActive,requests,duplicated_http_requests:requests-count,
    remount_requests:requests-beforeRemount,status_429:statuses.filter(s=>s===429).length,
    automatic_retries:loader.stats.retries,average_http_ms:timings.reduce((a,b)=>a+b)/timings.length,p95_http_ms:percentile(timings,.95),
    backend_average_ms:backend.latencies_ms.reduce((a,b)=>a+b)/backend.latencies_ms.length,
    backend_max_active:backend.max_active,raw_http_timings_ms:timings,loader_stats:loader.stats};
  if (maxActive>3 || result.status_429 || result.duplicated_http_requests || result.remount_requests) throw new Error('Image queue regression');
  return result;
}
const results=[];
for(const count of [40,100]) results.push(await run(count));
const outputIndex = process.argv.indexOf('--output');
const output = outputIndex >= 0 ? process.argv[outputIndex+1] : new URL('./queue_measurements.json',import.meta.url);
writeFileSync(output,JSON.stringify(results,null,2),{flag:'wx'});
console.log(results.map(({raw_http_timings_ms,...result})=>result));
