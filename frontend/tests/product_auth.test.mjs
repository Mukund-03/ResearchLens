import test from 'node:test';
import assert from 'node:assert/strict';
import { loadTs } from './loadTs.mjs';
import { hookHarness, settle, deferred } from './hookHarness.mjs';
const sessionHelpers = loadTs('../src/auth/session.ts');
const session = id => ({access_token:'fixture',user:{id,email:id+'@example.test'}});
const account = id => ({user_id:id,email:id+'@example.test',email_verified:true,profile:{role:'USER',is_active:true}});

test('concurrent session reads and forced refreshes are each single-flight', async () => {
  const first = deferred(), second = deferred(); let reads=0, refreshes=0;
  const client = {auth:{getSession:async () => {reads++; return first.promise;},refreshSession:async () => {refreshes++; return second.promise;}}};
  const a = sessionHelpers.loadSession(client), b = sessionHelpers.loadSession(client);
  const c = sessionHelpers.loadSession(client,{forceRefresh:true}), d = sessionHelpers.loadSession(client,{forceRefresh:true});
  first.resolve({data:{session:session('a')},error:null}); await settle();
  second.resolve({data:{session:session('a')},error:null});
  assert.equal((await a).user.id,'a'); await Promise.all([b,c,d]);
  assert.equal(reads,2); assert.equal(refreshes,1);
});
test('temporary SDK failure releases session flight for recovery',async () => {
  let attempts=0; const client = {auth:{getSession:async () => ++attempts === 1 ? {error:new Error('offline')} : {data:{session:session('a')}}}};
  await assert.rejects(sessionHelpers.loadSession(client)); assert.equal((await sessionHelpers.loadSession(client)).user.id,'a');
});

function provider() {
  globalThis.window = Object.assign(new EventTarget(),{location:new URL('http://localhost/library')});
  const harness = hookHarness(); let listener; let current = session('a'); let requests=0; let get = async () => ({data:account(current.user.id)});
  const sdk = {auth:{getSession:async () => ({data:{session:current}}),refreshSession:async () => ({data:{session:current}}),
    onAuthStateChange:callback => {listener=callback; return {data:{subscription:{unsubscribe(){}}}}}}};
  const {AuthProvider} = loadTs('../src/auth/AuthProvider.tsx',{'react':harness.hooks,'./supabase':{supabase:sdk,safeReturn:x=>x},
    '../api/client':{apiClient:{get:async () => {requests++; return get();}}},'../cache/figureCache':{clearUserFigureCache(){}}});
  const render = () => harness.render(() => AuthProvider({children:null})).props.value;
  return {render,harness,setGet:fn=>get=fn,event:(event,next)=>{current=next;listener(event,next);},get requests(){return requests;}};
}
test('initial authentication resolves once and token refresh keeps account mounted',async () => {
  const p = provider(); assert.equal(p.render().loading,true); await settle();
  assert.equal(p.render().account.user_id,'a'); assert.equal(p.requests,1);
  p.event('TOKEN_REFRESHED',session('a')); await settle();
  assert.equal(p.render().loading,false); assert.equal(p.requests,1); p.harness.unmount();
});
test('duplicate sign-in events coalesce with initial account validation',async () => {
  const p = provider(), pending=deferred(); p.setGet(()=>pending.promise); p.render(); await settle();
  p.event('SIGNED_IN',session('a')); p.event('SIGNED_IN',session('a'));
  await new Promise(r=>setTimeout(r,10)); assert.equal(p.requests,1);
  pending.resolve({data:account('a')}); await settle(); assert.equal(p.render().account.user_id,'a'); p.harness.unmount();
});
test('background profile/session refresh and temporary outages retain verified UI',async () => {
  const p=provider();p.render();await settle(); let view=p.render();
  const pending=deferred();p.setGet(()=>pending.promise);const refresh=view.refresh({forceSessionRefresh:true});await settle();
  view=p.render();assert.equal(view.loading,false);assert.equal(view.account.user_id,'a');
  pending.reject({isAxiosError:true,response:{status:503,data:{detail:'private SQL'}}});await refresh;
  view=p.render();assert.equal(view.account.user_id,'a');assert.match(view.error,/Check your connection/);assert.doesNotMatch(view.error,/SQL/);p.harness.unmount();
});
test('logout and expiry fence late account responses',async () => {
  for(const event of ['SIGNED_OUT','EXPIRED']) {
    const p=provider();p.render();await settle();const view=p.render();const pending=deferred();p.setGet(()=>pending.promise);
    const flight=view.refresh();await settle();
    if(event==='EXPIRED')window.dispatchEvent(new Event('researchlens:session-expired'));else p.event(event,null);
    pending.resolve({data:account('a')});await flight;
    assert.equal(p.render().account,null);assert.equal(p.render().session,null);p.harness.unmount();
  }
});
test('a user switch cannot be repopulated by the previous account response',async () => {
  const p=provider();p.render();await settle();const view=p.render();const pending=deferred();p.setGet(()=>pending.promise);
  const flight=view.refresh();await settle();p.event('SIGNED_IN',session('b'));p.setGet(async()=>({data:account('b')}));
  pending.resolve({data:account('a')});await flight;await new Promise(r=>setTimeout(r,10));await settle();
  assert.equal(p.render().account.user_id,'b');p.harness.unmount();
});
test('revoked accounts are cleared and a fresh provider reload revalidates identity',async () => {
  const p=provider();p.render();await settle();const view=p.render();p.setGet(async()=>{throw {response:{status:403}};});await view.refresh();
  assert.equal(p.render().account,null);assert.equal(p.render().session,null);p.harness.unmount();
  const reloaded=provider();reloaded.render();await settle();assert.equal(reloaded.render().account.user_id,'a');assert.equal(reloaded.requests,1);reloaded.harness.unmount();
});
test('bearer replay subject rejects malformed headers and distinguishes accounts',() => {
  const {bearerSubject} = loadTs('../src/auth/requestSession.ts');
  const token = id => 'Bearer h.'+Buffer.from(JSON.stringify({sub:id})).toString('base64url')+'.s';
  assert.equal(bearerSubject(token('a')),'a'); assert.notEqual(bearerSubject(token('b')),'a');
  for(const invalid of [null,'Bearer private','Basic x','Bearer h.e30.s'])assert.equal(bearerSubject(invalid),null);
});
