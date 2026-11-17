import { createRequire } from 'node:module';
const require = createRequire(new URL('../package.json', import.meta.url));
const React = require('react');
/** A deterministic hook driver for async state tests without a new DOM dependency. */
export function hookHarness() {
  let cursor = 0; const slots = []; const effects = [];
  const changed = (a,b) => !a || !b || a.length !== b.length || a.some((v,i) => v !== b[i]);
  const hooks = {...React,
    useState(initial) { const index = cursor++; if (!(index in slots)) slots[index] = typeof initial === 'function' ? initial() : initial;
      return [slots[index], next => { slots[index] = typeof next === 'function' ? next(slots[index]) : next; }]; },
    useRef(initial) { const index = cursor++; return slots[index] ||= {current:initial}; },
    useCallback(callback,deps) { const index = cursor++; if (changed(slots[index]?.deps,deps)) slots[index] = {deps,callback}; return slots[index].callback; },
    useEffect(effect,deps) { const index = cursor++; const previous = slots[index]; if (changed(previous?.deps,deps)) {
      slots[index] = {deps, cleanup:previous?.cleanup}; effects.push(() => { slots[index].cleanup?.(); slots[index].cleanup = effect(); }); } },
  };
  return {hooks, render(call) { cursor = 0; const result = call(); while (effects.length) effects.shift()(); return result; },
    unmount() { slots.forEach(slot => slot?.cleanup?.()); }};
}
export const settle = async () => { for (let i=0;i<12;i++) await Promise.resolve(); };
export const deferred = () => { let resolve, reject; const promise = new Promise((a,b) => {resolve=a;reject=b;}); return {promise,resolve,reject}; };
