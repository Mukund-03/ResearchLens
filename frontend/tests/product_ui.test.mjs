import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { createRequire } from 'node:module';
import { loadTs } from './loadTs.mjs';
import { hookHarness, settle, deferred } from './hookHarness.mjs';
const require = createRequire(new URL('../package.json',import.meta.url));
const {renderToStaticMarkup} = require('react-dom/server');
const ts = require('typescript');
const token = (id,version='one') => 'h.'+Buffer.from(JSON.stringify({sub:id})).toString('base64url')+'.'+version;

function clientHarness() {
  globalThis.window = new EventTarget();window.location = new URL('http://unit.test/');let expired=0;window.addEventListener('researchlens:session-expired',()=>expired++);
  let requestHandler,responseHandler;let current={access_token:token('a'),user:{id:'a'}};let refreshes=0;let replay;
  const api = {interceptors:{request:{use(fn){requestHandler=fn;}},response:{use(_,fn){responseHandler=fn;}}},request:async config => replay(config)};
  const sdk={};const sessions={loadSession:async(_,options)=>{if(options?.forceRefresh){refreshes++; current={access_token:token('a','new'),user:{id:'a'}};}return current;}};
  const source=readFileSync(new URL('../src/api/client.ts',import.meta.url),'utf8').replaceAll('import.meta.env','__testEnv');
  const {outputText}=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}});
  const mocks={'axios':{create:()=>api},'../auth/supabase':{supabase:sdk},'../auth/session':sessions,
    '../auth/requestSession':loadTs('../src/auth/requestSession.ts'),'./responseValidation':{}};
  new Function('require','module','exports','__testEnv',outputText)(name=>mocks[name],{exports:{}},{},{VITE_API_BASE_URL:'http://unit.test'});
  return {request:config=>requestHandler(config),error:err=>responseHandler(err),setCurrent:value=>current=value,setRefresh:fn=>sessions.loadSession=fn,
    setReplay:fn=>replay=fn,get refreshes(){return refreshes;},get expired(){return expired;}};
}
const unauthorized = (id='a',version='one') => ({response:{status:401},config:{headers:{Authorization:'Bearer '+token(id,version)}}});
test('401 refresh retries the same account exactly once',async()=>{
 const h=clientHarness();let calls=0;h.setReplay(async config=>{calls++;assert.equal(config.headers.Authorization,'Bearer '+token('a','new'));return {data:'ok'};});
 assert.deepEqual(await h.error(unauthorized()),{data:'ok'});assert.equal(h.refreshes,1);assert.equal(calls,1);assert.equal(h.expired,0);
});
test('late 401 reuses an already refreshed token instead of rotating again',async()=>{
 const h=clientHarness();h.setCurrent({access_token:token('a','new'),user:{id:'a'}});h.setReplay(async()=>({data:'ok'}));
 await h.error(unauthorized());assert.equal(h.refreshes,0);
});
test('401 for a previous user never replays under a different account',async()=>{
 const h=clientHarness();h.setCurrent({access_token:token('b'),user:{id:'b'}});h.setReplay(()=>assert.fail('cross-user replay'));
 await assert.rejects(h.error(unauthorized()));assert.equal(h.refreshes,0);assert.equal(h.expired,0);
});
test('temporary refresh failure preserves the session and terminal replay expires it',async()=>{
 const h=clientHarness();h.setRefresh(async(_,opts)=>{if(opts?.forceRefresh)throw {status:503};return {access_token:token('a'),user:{id:'a'}};});
 await assert.rejects(h.error(unauthorized()));assert.equal(h.expired,0);
 const terminal=clientHarness();const error=unauthorized();error.config._sessionRetried=true;
 await assert.rejects(terminal.error(error));assert.equal(terminal.expired,1);assert.equal(terminal.refreshes,0);
});
test('logout during refresh prevents request replay',async()=>{
 const h=clientHarness();let reads=0;h.setRefresh(async(_,opts)=>{if(opts?.forceRefresh)return {access_token:token('a','new'),user:{id:'a'}};return ++reads===1 ? {access_token:token('a'),user:{id:'a'}} : null;});h.setReplay(()=>assert.fail('logged-out replay'));
 await assert.rejects(h.error(unauthorized()));
});

function walk(element,predicate) {
 if(!element||typeof element!=='object')return null;if(predicate(element))return element;
 for(const child of [element.props?.children].flat(Infinity)){const result=walk(child,predicate);if(result)return result;}return null;
}
function processing(initial='processing') {
 globalThis.document={visibilityState:'visible'};
 const hooks=hookHarness();let source;let retries=0;let completions=0;
 const status = state => ({document_id:'paper',task_id:'private-task',stage:3,total_stages:5,stage_name:'database.job_vectors',status:state,progress:0.5,error:'Private SQL and credentials',details:'checkpoint'});
 const api={createProgressEventSource(){source={onmessage:null,onerror:null,close(){}};return source;},getDocumentStatus:async()=>status(initial),retryDocument:async()=>{retries++;initial='processing';}};
 const {ProcessingModal}=loadTs('../src/components/ProcessingModal.tsx',{'react':hooks.hooks,'../api/client':api,'./useDialog':{useDialog:()=>({current:null})}});
 const render=()=>hooks.render(()=>ProcessingModal({documentId:'paper',filename:'paper.pdf',onComplete:()=>completions++,onCancel(){}}));
 return {render,hooks,send:state=>source.onmessage?.({data:JSON.stringify(status(state))}),get retries(){return retries;},get completions(){return completions;}};
}
test('processing status reloads from durable state and hides internal diagnostics',async()=>{
 const h=processing();h.render();await settle();const html=renderToStaticMarkup(h.render());
 assert.match(html,/Organizing sections, tables, and figures/);assert.match(html,/paper.pdf/);
 assert.doesNotMatch(html,/database\.job_vectors|checkpoint|private-task|Private SQL|50%/);h.hooks.unmount();
});
test('late duplicate or regressive progress cannot cancel ready completion',async()=>{
 const h=processing();h.render();await settle();h.send('ready');h.send('ready');h.send('processing');
 assert.match(renderToStaticMarkup(h.render()),/Ready to explore/);await new Promise(r=>setTimeout(r,730));assert.equal(h.completions,1);h.hooks.unmount();
});
test('retry uses the existing document instead of uploading or replacing it',async()=>{
 const h=processing('error');h.render();await settle();const view=h.render();const button=walk(view,el=>el.type==='button'&&el.props.children==='Try again');
 assert.ok(button);await button.props.onClick();h.render();await settle();assert.equal(h.retries,1);assert.doesNotMatch(renderToStaticMarkup(h.render()),/Processing needs your attention/);h.hooks.unmount();
});
test('research views keep technical scoring metadata in APIs and out of product labels',()=>{
 const ask=readFileSync(new URL('../src/components/workspace/AskAnswerView.tsx',import.meta.url),'utf8');
 assert.doesNotMatch(ask,/passage\.(?:score|similarity_score|bm25_score|rrf_score)|synthesis\.model|Cosine Ranked|Retrieved Evidence|Resolved Citations/);
 const app=readFileSync(new URL('../src/App.tsx',import.meta.url),'utf8');
 assert.match(app,/path="\/evaluation" element={<Navigate to="\/library"/);
 assert.equal(existsSync(new URL('../src/components/workspace/EvaluationView.tsx',import.meta.url)),false);
 assert.equal(existsSync(new URL('../../src/api/routers/evaluation.py',import.meta.url)),true);
});

test('custom profile avatars render without an OAuth avatar and saves verify in background',async()=>{
 const hooks=hookHarness();const refreshes=[];const saves=[];
 const account={email:'researcher@example.test',email_verified:true,avatar_url:null,profile:{display_name:'Researcher',role:'USER',avatar_path:'private-avatar'}};
 const {ProfilePage}=loadTs('../src/pages/ProfilePage.tsx',{'react':hooks.hooks,
  'react-router-dom':{useLocation:()=>({hash:''}),Link:({children})=>children},
  '../components/Navbar':{Navbar:()=>null},'../components/PrivateImage':{PrivateImage:props=>require('react').createElement('img',props)},
  '../auth/AuthProvider':{useAuth:()=>({account,session:{user:{app_metadata:{providers:['email']}}},refresh:async options=>{refreshes.push(options);return account;}})},
  '../auth/supabase':{supabase:null},'../api/client':{apiClient:{patch:async(...args)=>saves.push(args)}}});
 const render=()=>hooks.render(()=>ProfilePage());const view=render();
 assert.match(renderToStaticMarkup(view),/src="\/api\/me\/avatar"/);
 const form=walk(view,el=>el.type==='form');form.props.onSubmit({preventDefault(){}});await settle();
 assert.deepEqual(saves,[['/api/me',{display_name:'Researcher'}]]);assert.deepEqual(refreshes,[{background:true}]);hooks.unmount();
});

test('obsolete admin operations completion cannot hide a newer usage loading state',async()=>{
 const hooks=hookHarness();const first=deferred();const second=deferred();let reads=0;
 const {AdminUsagePage}=loadTs('../src/pages/AdminUsagePage.tsx',{'react':hooks.hooks,
  '../components/Navbar':{Navbar:()=>null},'../components/AdminOperations':{AdminOperations:()=>null},
  '../api/client':{getAdminOverview:()=>++reads===1?first.promise:second.promise,
   getAdminCacheStats:async()=>({}),getAdminModelStats:async()=>({}),getAdminHistory:async()=>({})}});
 const render=()=>hooks.render(()=>AdminUsagePage());
 const button=(view,label)=>walk(view,el=>el.type==='button'&&(el.props.children===label||walk(el,ch=>ch.type==='span'&&ch.props.children===label)));
 let view=render();await settle();button(view,'Overview').props.onClick();view=render();await settle();
 button(view,'Health & diagnostics').props.onClick();view=render();button(view,'Overview').props.onClick();render();
 first.resolve({});await settle();view=render();assert.equal(reads,2);
 assert.match(renderToStaticMarkup(view),/Loading/);hooks.unmount();second.resolve({});await settle();
});

test('admin operations 404 is a backend-availability error for snapshot and external check',async()=>{
 const hooks=hookHarness();const calls=[];
 const missing={response:{status:404,data:{detail:'Private diagnostic body'}}};
 const {AdminOperations}=loadTs('../src/components/AdminOperations.tsx',{'react':hooks.hooks,
  '../api/client':{apiClient:{get:async path=>{calls.push(['GET',path]);throw missing;},post:async path=>{calls.push(['POST',path]);throw missing;}}}});
 const render=()=>hooks.render(()=>AdminOperations({}));render();await settle();let view=render();
 for(let check=0;check<2;check++){
  const html=renderToStaticMarkup(view);assert.match(html,/Health and diagnostics are unavailable on this backend/);
  assert.doesNotMatch(html,/paper or resource|Return to your library|Private diagnostic/);
  if(check===0){await walk(view,el=>el.type==='button'&&el.props.children==='Check external services').props.onClick();view=render();}
 }
 assert.deepEqual(calls,[['GET','/api/admin/operations'],['POST','/api/admin/operations/check']]);hooks.unmount();
});
