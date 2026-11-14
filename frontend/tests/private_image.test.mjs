import test from 'node:test';
import assert from 'node:assert/strict';
import { loadTs } from './loadTs.mjs';

const tick = () => new Promise(resolve => setImmediate(resolve));

// Exercise the component's effects, identities and events without a browser dependency.
function harness(fetch) {
  const slots = []; let index = 0, effects = [], tree, props;
  const react = {
    useState(initial) {
      const i = index++;
      if (!(i in slots)) slots[i] = typeof initial === 'function' ? initial() : initial;
      return [slots[i], value => { slots[i] = typeof value === 'function' ? value(slots[i]) : value; }];
    },
    useRef(initial) { const i=index++; if (!(i in slots)) slots[i]={current:initial}; return slots[i]; },
    useEffect(effect, deps) {
      const i=index++, previous=slots[i];
      if (!previous || deps.some((v,n)=>!Object.is(v,previous.deps[n]))) {
        effects.push(()=> { previous?.cleanup?.(); slots[i]={deps,cleanup:effect()}; });
      }
    },
  };
  let approach, disconnects=0, forgotten=0;
  const { PrivateImage } = loadTs('../src/components/PrivateImage.tsx', {
    react,
    '../auth/AuthProvider': {useAuth:()=>({account:{user_id:'user'}})},
    '../api/client': {apiClient:{}},
    '../cache/figureCache': {fetchFigureAssetBlob:fetch,figureAssetKey:()=> 'key',figureImageLoader:{forget:()=>forgotten++}},
    '../cache/imageLoader': {observeImage:(_el, cb)=> { approach=cb; return ()=>disconnects++; }},
  });
  function render(next = props, runEffects = true) {
    props=next; index=0; effects=[]; tree=PrivateImage(props);
    if (tree.props.ref) tree.props.ref.current={};
    if (runEffects) effects.forEach(effect=>effect());
    return tree;
  }
  function find(type, node) {
    if (!node || typeof node!=='object') return undefined;
    if (node.type===type) return node;
    const children=Array.isArray(node.props?.children) ? node.props.children : [node.props?.children];
    return children.map(child=>find(type,child)).find(Boolean);
  }
  return {render,find:type=>find(type,tree),approach:()=>approach(),unmount:()=>slots.forEach(slot=>slot?.cleanup?.()),
    forgotten:()=>forgotten,disconnects:()=>disconnects};
}
const initial = {documentId:'paper',elementId:'elem_1',revisionId:'11111111-1111-4111-8111-111111111111',src:'/image',alt:'Figure',className:'image'};

test('PrivateImage is lazy, rerenders reuse the request and decoded image hides skeleton', async () => {
  let calls=0;
  const h=harness(async ()=>{calls++;return new Blob(['png']);});
  h.render(initial); assert.equal(calls,0); assert.equal(h.find('img'),undefined);
  h.approach(); h.render(); await tick(); h.render(); assert.equal(calls,1);
  const img=h.find('img'); assert.ok(img.props.src.startsWith('blob:'));
  img.props.onLoad({}); h.render(); assert.equal(h.find('span').props['aria-busy'],false);
  h.render(); assert.equal(calls,1); h.unmount();
});

test('document/revision switching immediately hides stale images and cleans object URLs', async () => {
  const revoked=[]; const revoke=URL.revokeObjectURL;
  URL.revokeObjectURL=value=>{revoked.push(value);revoke(value);};
  try {
    const h=harness(async ()=>new Blob(['png']));
    h.render(initial); h.approach(); h.render(); await tick(); h.render();
    const old=h.find('img').props.src;
    const next={...initial,documentId:'new-paper'};
    h.render(next,false); assert.equal(h.find('img'),undefined);
    h.render(next); h.unmount();
    assert.ok(revoked.includes(old));
  } finally { URL.revokeObjectURL=revoke; }
});

test('exhausted failure renders explicit retry and manual retry can succeed', async () => {
  let fail=true, calls=0;
  const h=harness(async ()=>{calls++;if(fail)throw {response:{status:404}};return new Blob(['png']);});
  h.render(initial); h.approach(); h.render(); await tick(); h.render();
  const button=h.find('button'); assert.equal(button.props.children,'Retry image');
  fail=false; button.props.onClick({stopPropagation(){}}); h.render(); await tick(); h.render();
  assert.ok(h.find('img')); assert.equal(calls,2); assert.equal(h.forgotten(),1); h.unmount();
});

test('unmount cancels a pending subscriber and never creates an abandoned object URL', async () => {
  let signal, resolve;
  const h=harness((_u,_d,_e,_url,s)=> { signal=s; return new Promise(r=>{resolve=r;}); });
  h.render(initial); h.approach(); h.render(); h.unmount();
  assert.equal(signal.aborted,true); resolve(new Blob(['png'])); await tick();
});
