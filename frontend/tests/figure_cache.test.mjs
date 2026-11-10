import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

const require = createRequire(new URL('../package.json', import.meta.url));
const ts = require('typescript');

function load(path, mocks = {}) {
  const source = readFileSync(new URL(path, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      jsx: ts.JsxEmit.ReactJSX,
      target: ts.ScriptTarget.ES2022,
    },
  });
  const module = { exports: {} };
  new Function('require', 'module', 'exports', outputText)(
    (name) => (name in mocks ? mocks[name] : require(name)),
    module,
    module.exports
  );
  return module.exports;
}

let mockFiguresResponse = {
  document_id: 'doc-1',
  count: 2,
  figures: [
    { element_id: 'fig-1', page_no: 1, caption: 'Figure 1', has_image: true, image_url: '/api/documents/doc-1/figures/fig-1/image' },
    { element_id: 'fig-2', page_no: 2, caption: 'Figure 2', has_image: true, image_url: '/api/documents/doc-1/figures/fig-2/image' },
  ],
};

let getDocumentFiguresCallCount = 0;
let getAssetCallCount = 0;

const clientMock = {
  getDocumentFigures: async (_docId) => {
    getDocumentFiguresCallCount++;
    return mockFiguresResponse;
  },
  apiClient: {
    get: async (_url, _config) => {
      getAssetCallCount++;
      return { data: new Uint8Array([137, 80, 78, 71]) };
    },
  },
};

const figureCache = load('../src/cache/figureCache.ts', {
  '../api/client': clientMock,
});

test('figure metadata is fetched and cached, preventing duplicate requests', async () => {
  figureCache.clearUserFigureCache();
  getDocumentFiguresCallCount = 0;

  const figs1 = await figureCache.fetchFigureMetadata('user-1', 'doc-1', 'v1');
  assert.equal(figs1.length, 2);
  assert.equal(getDocumentFiguresCallCount, 1);

  // Subsequent call within staleTime returns cached data without calling backend
  const figs2 = await figureCache.fetchFigureMetadata('user-1', 'doc-1', 'v1');
  assert.equal(figs2.length, 2);
  assert.equal(getDocumentFiguresCallCount, 1);

  // Synchronous getCachedFigureMetadata returns cached list
  const syncFigs = figureCache.getCachedFigureMetadata('user-1', 'doc-1', 'v1');
  assert.equal(syncFigs?.length, 2);
});

test('user and revision cache isolation prevents cross-tenant or cross-revision leakage', async () => {
  figureCache.clearUserFigureCache();
  getDocumentFiguresCallCount = 0;

  await figureCache.fetchFigureMetadata('user-A', 'doc-1', 'rev-1');
  assert.equal(getDocumentFiguresCallCount, 1);

  // Different user requests same document -> triggers isolated fetch
  await figureCache.fetchFigureMetadata('user-B', 'doc-1', 'rev-1');
  assert.equal(getDocumentFiguresCallCount, 2);

  // Same user with new revision -> triggers isolated fetch
  await figureCache.fetchFigureMetadata('user-A', 'doc-1', 'rev-2');
  assert.equal(getDocumentFiguresCallCount, 3);
});

test('document deletion and user clear invalidates relevant cache entries', async () => {
  figureCache.clearUserFigureCache();
  await figureCache.fetchFigureMetadata('user-1', 'doc-1', 'v1');
  assert.ok(figureCache.getCachedFigureMetadata('user-1', 'doc-1', 'v1'));

  // Invalidate specific document
  figureCache.invalidateFigureCache('user-1', 'doc-1');
  assert.equal(figureCache.getCachedFigureMetadata('user-1', 'doc-1', 'v1'), null);

  // Populate and clear all user cache
  await figureCache.fetchFigureMetadata('user-1', 'doc-2', 'v1');
  assert.ok(figureCache.getCachedFigureMetadata('user-1', 'doc-2', 'v1'));
  figureCache.clearUserFigureCache('user-1');
  assert.equal(figureCache.getCachedFigureMetadata('user-1', 'doc-2', 'v1'), null);
});

test('figure asset blobs are cached and shared across views', async () => {
  figureCache.clearUserFigureCache();
  getAssetCallCount = 0;

  const blob1 = await figureCache.fetchFigureAssetBlob('user-1', 'doc-1', 'fig-1', '/api/figures/fig-1');
  assert.ok(blob1);
  assert.equal(getAssetCallCount, 1);

  // Second fetch (e.g. from StructuredReaderView) reuses cached blob
  const blob2 = await figureCache.fetchFigureAssetBlob('user-1', 'doc-1', 'fig-1', '/api/figures/fig-1');
  assert.equal(blob2, blob1);
  assert.equal(getAssetCallCount, 1);

  // Synchronous cache hit check
  const syncBlob = figureCache.getCachedFigureBlob('user-1', 'doc-1', 'fig-1');
  assert.equal(syncBlob, blob1);
});

