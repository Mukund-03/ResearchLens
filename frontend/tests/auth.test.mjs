import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
const require=createRequire(new URL('../package.json',import.meta.url));
const ts=require('typescript');
function load(path,mocks={}) {
  const source=readFileSync(new URL(path,import.meta.url),'utf8');
  const {outputText}=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,target:ts.ScriptTarget.ES2022}});
  const module={exports:{}};
  new Function('require','module','exports',outputText)(name=>name in mocks ? mocks[name] : require(name),module,module.exports);
  return module.exports;
}
const navigation=load('../src/auth/navigation.ts');
const {safeReturn}=navigation;
const errorHelpers=load('../src/auth/errors.ts');
const sessionHelpers=load('../src/auth/session.ts',{'./errors':errorHelpers});
test('safe return destination rejects external, protocol-relative and malformed paths',()=>{
  for(const input of [null,'https://evil.test','//evil.test','/admin/other','/workspace/x/../../admin','/workspace/x\\evil','/library\r\nLocation:evil','/auth/callback']) assert.equal(safeReturn(input),'/');
  for(const input of ['/','/library','/profile','/workspace/uuid','/admin','/admin/usage','/workspace/uuid?tab=reader']) assert.equal(safeReturn(input),input);
});
const React=require('react');
const {renderToStaticMarkup}=require('react-dom/server');
const {MemoryRouter}=require('react-router-dom');
const {ProtectedRoute,AuthContext,shouldRefreshAccountOnAuthEvent}=load('../src/auth/AuthProvider.tsx',{'./supabase':{supabase:null,safeReturn},'../api/client':{apiClient:{}},'./errors':errorHelpers,'./session':sessionHelpers,'../cache/figureCache':{clearUserFigureCache:()=>{}}});
const content=React.createElement('span',null,'PRIVATE WORKSPACE');
const user={session:{},account:{profile:{role:'USER'}},loading:false,error:null,refresh:async()=>{}};
function guard(value,admin=false){
  return renderToStaticMarkup(React.createElement(MemoryRouter,{initialEntries:['/workspace/uuid']},
    React.createElement(AuthContext.Provider,{value},React.createElement(ProtectedRoute,{admin},content))));
}
test('guests, initial loading and invalid accounts never render workspace',()=>{
  for(const value of [{...user,session:null},{...user,loading:true,account:null},{...user,account:null},{...user,isRecovery:true}]) assert.ok(!guard(value).includes('PRIVATE WORKSPACE'));
});
test('background loading does not unmount or hide already authenticated workspace',()=>{
  const backgroundLoading = {...user, loading: true, account: {profile: {role: 'USER'}}};
  assert.ok(guard(backgroundLoading).includes('PRIVATE WORKSPACE'));
});
test('USER can render workspace but cannot render administrator route',()=>{
  assert.ok(guard(user).includes('PRIVATE WORKSPACE'));
  assert.ok(!guard(user,true).includes('PRIVATE WORKSPACE'));
  assert.ok(guard({...user,account:{profile:{role:'ADMIN'}}},true).includes('PRIVATE WORKSPACE'));
});

function memoryStorage() {
  const values=new Map();
  return {getItem:key=>values.get(key) ?? null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};
}

test('OAuth and email callbacks use the exact allowed URL and preserve a safe destination',()=>{
  const storage=memoryStorage();
  assert.equal(navigation.authCallbackUrl('http://127.0.0.1:5173','/profile',storage),'http://127.0.0.1:5173/auth/callback');
  assert.equal(navigation.returnDestination('',storage),'/profile');
  assert.equal(navigation.returnDestination('?returnTo=%2Fworkspace%2Fuuid',storage),'/workspace/uuid');
  assert.equal(navigation.returnDestination('?returnTo=https%3A%2F%2Fevil.test',storage),'/');
  navigation.clearReturnDestination(storage);
  assert.equal(navigation.returnDestination('',storage),'/');
  assert.equal(navigation.authCallbackUrl('http://localhost:5173','https://evil.test',storage),'http://localhost:5173/auth/callback');
  assert.equal(navigation.returnDestination('',storage),'/');
});

test('unavailable session storage does not block authentication or allow an external return',()=>{
  const blocked={getItem:()=>{throw new Error('blocked');},setItem:()=>{throw new Error('blocked');},removeItem:()=>{throw new Error('blocked');}};
  assert.equal(navigation.authCallbackUrl('http://localhost:5173','/profile',blocked),'http://localhost:5173/auth/callback');
  assert.equal(navigation.returnDestination('',blocked),'/');
  assert.doesNotThrow(()=>navigation.clearReturnDestination(blocked));
});

test('account validation uses the session subject and an active freshly returned role',()=>{
  const session={user:{id:'user-a'}};
  const account={user_id:'user-a',email_verified:true,profile:{role:'USER',is_active:true}};
  assert.equal(sessionHelpers.validateAccount(account,session),account);
  for(const invalid of [null,{...account,user_id:'user-b'},{...account,email_verified:false},
    {...account,profile:{role:'ADMIN',is_active:false}},{...account,profile:{role:'owner',is_active:true}}]) {
    assert.throws(()=>sessionHelpers.validateAccount(invalid,session));
  }
});

test('API 503 and transport errors display safe connection advice without details',()=>{
  const message='Replace the example placeholders in: DATABASE_URL.';
  assert.match(errorHelpers.authErrorMessage({isAxiosError:true,response:{status:503,data:{detail:message}}}),/Check your connection/);
  assert.doesNotMatch(errorHelpers.authErrorMessage({isAxiosError:true,response:{status:503,data:{detail:message}}}),/DATABASE_URL/);
  assert.match(errorHelpers.authErrorMessage({isAxiosError:true,config:{headers:{Authorization:'do-not-display'}}}),/Check your connection/);
  assert.equal(errorHelpers.authErrorMessage({isAxiosError:true,response:{data:{detail:{private:'do-not-display'}}}},'Failed'),'Failed');
});

test('callback errors include cancellation and expiry without echoing URL descriptions',async()=>{
  const cancelled=new URL('http://localhost:5173/auth/callback#error=access_denied&error_description=do-not-display');
  assert.match(errorHelpers.redirectError(cancelled),/cancelled/);
  assert.match(errorHelpers.redirectError(new URL('http://localhost:5173/reset-password?error_code=otp_expired')),/expired/);
  assert.ok(!errorHelpers.redirectError(cancelled).includes('do-not-display'));
  const client={auth:{initialize:async()=>({error:null})}};
  await assert.rejects(sessionHelpers.verifyAuthRedirect(client,()=>cancelled),/cancelled/);
  await assert.rejects(sessionHelpers.verifyAuthRedirect(client,()=>new URL('http://localhost:5173/auth/callback?code=unconsumed')),/same browser/);
});

test('callback awaits the SDK exchange and never attempts a second code exchange',async()=>{
  let url=new URL('http://localhost:5173/auth/callback?code=one-use');
  let initialized=0;
  const client={auth:{initialize:async()=>{initialized++; url.searchParams.delete('code'); return {error:null};},exchangeCodeForSession:()=>assert.fail('duplicate exchange')}};
  await sessionHelpers.verifyAuthRedirect(client,()=>url);
  assert.equal(initialized,1);
  const expected=new Error('session refresh failed');
  await assert.rejects(sessionHelpers.loadSession({auth:{getSession:async()=>({data:{session:null},error:expected})}}),error=>error===expected);
});

const {createClient}=require('@supabase/supabase-js');
const UID='12345678-1234-1234-1234-123456789abc';
const PROJECT='https://auth-fixture.supabase.co';
function tokenResponse(provider='email',suffix='token') {
  const encode=value=>Buffer.from(JSON.stringify(value)).toString('base64url');
  const expires=Math.floor(Date.now()/1000)+3600;
  return {access_token:encode({alg:'HS256',typ:'JWT'})+'.'+encode({sub:UID,iss:PROJECT+'/auth/v1',aud:'authenticated',role:'authenticated',exp:expires})+'.'+suffix,
    refresh_token:'test-only-refresh-'+suffix,expires_in:3600,expires_at:expires,token_type:'bearer',
    user:{id:UID,aud:'authenticated',role:'authenticated',email:'fixture@example.test',email_confirmed_at:'2026-11-10T00:00:00Z',
      identities:[{provider}],app_metadata:{provider,providers:[provider]},user_metadata:{},created_at:'2026-11-10T00:00:00Z'}};
}
function sdk(storage,key,fetch) {
  return createClient(PROJECT,'test-only-public-key',{auth:{storage,storageKey:key,persistSession:true,autoRefreshToken:false,detectSessionInUrl:true,flowType:'pkce'},global:{fetch}});
}

test('installed Supabase SDK persists email login, refreshes an expired session and clears sign-out',async()=>{
  const storage=memoryStorage(); const requests=[];
  const fetch=async(input,options)=>{
    const url=new URL(input); const body=options.body ? JSON.parse(options.body) : null;
    requests.push({url,body});
    if(url.pathname==='/auth/v1/token') return new Response(JSON.stringify(tokenResponse('email',url.searchParams.get('grant_type'))),{status:200,headers:{'Content-Type':'application/json'}});
    if(url.pathname==='/auth/v1/logout') return new Response(null,{status:204});
    assert.fail('Unexpected SDK request');
  };
  const key='researchlens-email-fixture';
  const first=sdk(storage,key,fetch);
  const result=await first.auth.signInWithPassword({email:'fixture@example.test',password:'test-only-password'});
  assert.equal(result.error,null);
  assert.equal(requests[0].url.searchParams.get('grant_type'),'password');
  const reopened=sdk(storage,key,fetch);
  assert.equal((await sessionHelpers.loadSession(reopened)).user.id,UID);
  const expired=JSON.parse(storage.getItem(key)); expired.expires_at=1;
  storage.setItem(key,JSON.stringify(expired));
  const refreshing=sdk(storage,key,fetch);
  const next=await sessionHelpers.loadSession(refreshing);
  assert.match(next.access_token,/refresh_token$/);
  assert.equal(requests.at(-1).body.refresh_token,expired.refresh_token);
  assert.equal((await refreshing.auth.signOut({scope:'local'})).error,null);
  assert.equal(storage.getItem(key),null);
  assert.equal(await sessionHelpers.loadSession(refreshing),null);
  await Promise.all([first,reopened,refreshing].map(client=>client.auth.stopAutoRefresh()));
});

for(const flow of ['google','recovery']) test(`installed Supabase SDK completes and persists the ${flow} PKCE callback exactly once`,async()=>{
  const storage=memoryStorage(); const key='researchlens-'+flow+'-fixture'; const requests=[];
  const fetch=async(input,options)=>{
    const url=new URL(input); requests.push({url,body:options.body ? JSON.parse(options.body) : null});
    if(url.pathname==='/auth/v1/recover') return new Response('{}',{status:200,headers:{'Content-Type':'application/json'}});
    if(url.pathname==='/auth/v1/token' && url.searchParams.get('grant_type')==='pkce') {
      return new Response(JSON.stringify(tokenResponse(flow==='google'?'google':'email',flow)),{status:200,headers:{'Content-Type':'application/json'}});
    }
    assert.fail('Unexpected SDK request');
  };
  const start=sdk(storage,key,fetch); let callback;
  if(flow==='google') {
    callback=navigation.authCallbackUrl('http://localhost:5173','/profile',storage);
    const {data,error}=await start.auth.signInWithOAuth({provider:'google',options:{redirectTo:callback,skipBrowserRedirect:true}});
    assert.equal(error,null);
    const authorization=new URL(data.url);
    assert.equal(authorization.pathname,'/auth/v1/authorize');
    assert.equal(authorization.searchParams.get('provider'),'google');
    assert.equal(authorization.searchParams.get('redirect_to'),callback);
    assert.equal(authorization.searchParams.get('code_challenge_method'),'s256');
    assert.ok(authorization.searchParams.get('code_challenge'));
  } else {
    callback='http://localhost:5173/reset-password';
    const {error}=await start.auth.resetPasswordForEmail('fixture@example.test',{redirectTo:callback});
    assert.equal(error,null);
    assert.equal(requests[0].url.searchParams.get('redirect_to'),callback);
  }
  const oldWindow=globalThis.window; const oldDocument=globalThis.document; const oldChannel=globalThis.BroadcastChannel;
  const location={href:callback+'?code=test-only-one-time-code'};
  globalThis.window={location,history:{state:{},replaceState:(_state,_title,url)=>{location.href=url;}}};
  globalThis.document={visibilityState:'visible'};
  // A browser without BroadcastChannel still supports PKCE. Avoid Node-owned channel handles in this fixture.
  globalThis.BroadcastChannel=undefined;
  let returning;
  try {
    returning=sdk(storage,key,fetch);
    const events=[];
    const {data:{subscription}}=returning.auth.onAuthStateChange(event=>events.push(event));
    await sessionHelpers.verifyAuthRedirect(returning,()=>new URL(location.href));
    assert.equal(new URL(location.href).searchParams.has('code'),false);
    assert.equal((await sessionHelpers.loadSession(returning)).user.id,UID);
    await new Promise(resolve=>setTimeout(resolve,0));
    assert.ok(events.includes(flow==='recovery'?'PASSWORD_RECOVERY':'SIGNED_IN'));
    assert.equal(requests.filter(request=>request.url.searchParams.get('grant_type')==='pkce').length,1);
    assert.ok(JSON.parse(storage.getItem(key)).refresh_token);
    // Reused links cannot be mistaken for successful sign-in with a previously persisted session.
    location.href=callback+'?code=reused-code';
    await assert.rejects(sessionHelpers.verifyAuthRedirect(returning,()=>new URL(location.href)),/same browser/);
    subscription.unsubscribe();
  } finally {
    await start.auth.stopAutoRefresh(); await returning?.auth.stopAutoRefresh();
    if(oldWindow===undefined) delete globalThis.window; else globalThis.window=oldWindow;
    if(oldDocument===undefined) delete globalThis.document; else globalThis.document=oldDocument;
    globalThis.BroadcastChannel=oldChannel;
  }
});

test('partial double-confirmation email-change redirects surface step 1 of 2 notice safely',()=>{
  const partial=new URL('http://localhost:5173/auth/callback#message=Confirmation+link+accepted.+Please+proceed+to+confirm+link+sent+to+the+other+email');
  const notice=errorHelpers.redirectNotice(partial);
  assert.equal(notice?.kind,'partial_email_change');
  assert.match(notice?.title || '',/Step 1 of 2/);
  assert.match(notice?.message || '',/NOT changed yet/);

  const generic=new URL('http://localhost:5173/auth/callback#message=do-not-echo-untrusted-text');
  const genericNotice=errorHelpers.redirectNotice(generic);
  assert.equal(genericNotice?.kind,'info');
  assert.ok(!genericNotice?.message.includes('do-not-echo-untrusted-text'));
  assert.equal(errorHelpers.redirectNotice(new URL('http://localhost:5173/auth/callback?code=abc')),null);
});

test('AuthProvider refreshes account when same user_id changes email on SIGNED_IN or TOKEN_REFRESHED',()=>{
  const currentAccount={
    user_id:UID,
    email:'old@example.test',
    email_verified:true,
    avatar_url:null,
    profile:{role:'USER',display_name:'Researcher',avatar_path:null,is_active:true},
  };
  const sameSession={user:{id:UID,email:'old@example.test'}};
  const updatedEmailSession={user:{id:UID,email:'new@example.test'}};
  const switchedUserSession={user:{id:'other-user',email:'old@example.test'}};

  assert.equal(shouldRefreshAccountOnAuthEvent('TOKEN_REFRESHED',sameSession,currentAccount),false);
  assert.equal(shouldRefreshAccountOnAuthEvent('SIGNED_IN',sameSession,currentAccount),false);
  assert.equal(shouldRefreshAccountOnAuthEvent('TOKEN_REFRESHED',updatedEmailSession,currentAccount),true);
  assert.equal(shouldRefreshAccountOnAuthEvent('SIGNED_IN',updatedEmailSession,currentAccount),true);
  assert.equal(shouldRefreshAccountOnAuthEvent('USER_UPDATED',sameSession,currentAccount),true);
  assert.equal(shouldRefreshAccountOnAuthEvent('SIGNED_IN',switchedUserSession,currentAccount),true);
  assert.equal(shouldRefreshAccountOnAuthEvent('SIGNED_IN',sameSession,null),true);
  assert.equal(shouldRefreshAccountOnAuthEvent('SIGNED_OUT',null,currentAccount),false);
});

test('loadSession forceRefresh contacts refreshSession when a session exists',async()=>{
  let refreshCalls=0;
  const refreshed={access_token:'new-jwt',user:{id:UID,email:'new@example.test'}};
  const client={
    auth:{
      getSession:async()=>({data:{session:{access_token:'old-jwt',user:{id:UID,email:'old@example.test'}}},error:null}),
      refreshSession:async()=>{refreshCalls++;return {data:{session:refreshed},error:null};},
    },
  };
  const next=await sessionHelpers.loadSession(client,{forceRefresh:true});
  assert.equal(refreshCalls,1);
  assert.equal(next.access_token,'new-jwt');
  assert.equal(next.user.email,'new@example.test');

  let emptyRefreshCalls=0;
  const signedOutClient={
    auth:{
      getSession:async()=>({data:{session:null},error:null}),
      refreshSession:async()=>{emptyRefreshCalls++;return {data:{session:null},error:null};},
    },
  };
  assert.equal(await sessionHelpers.loadSession(signedOutClient,{forceRefresh:true}),null);
  assert.equal(emptyRefreshCalls,0);
});
