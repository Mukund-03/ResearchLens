import { readFileSync, existsSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../package.json', import.meta.url));
const ts = require('typescript');

/** Resolve local TS modules within one test graph, preserving singleton identity and mocks. */
export function loadTs(file, mocks = {}, modules = new Map()) {
  const url = file instanceof URL ? file : new URL(file, import.meta.url);
  if (modules.has(url.href)) return modules.get(url.href).exports;
  const module = { exports: {} };
  modules.set(url.href, module);
  const { outputText } = ts.transpileModule(readFileSync(url, 'utf8'), { compilerOptions: {
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022,
  }});
  const localRequire = name => {
    if (name in mocks) return mocks[name];
    if (name.startsWith('.')) for (const extension of ['.ts', '.tsx']) {
      const target = new URL(name + extension, url);
      if (existsSync(target)) return loadTs(target, mocks, modules);
    }
    return require(name);
  };
  new Function('require', 'module', 'exports', outputText)(localRequire, module, module.exports);
  return module.exports;
}
