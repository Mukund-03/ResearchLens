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

let mockTablesResponse = {
  document_id: 'doc-1',
  count: 2,
  tables: [
    { element_id: 'tbl-1', page_no: 1, caption: 'Table 1', markdown: '| A | B |', columns: ['A', 'B'], rows: [['1', '2']] },
    { element_id: 'tbl-2', page_no: 2, caption: 'Table 2', markdown: '| C | D |', columns: ['C', 'D'], rows: [['3', '4']] },
  ],
};

let mockEmptyTablesResponse = {
  document_id: 'doc-empty-tables',
  count: 0,
  tables: [],
};

let mockOutlineResponse = {
  document_id: 'doc-1',
  outline: [
    { element_id: 'sec-1', text: '1. Introduction', level: 1, page_no: 1 },
    { element_id: 'sec-2', text: '2. Methodology', level: 1, page_no: 2 },
  ],
};

let mockEmptyOutlineResponse = {
  document_id: 'doc-empty-outline',
  outline: [],
};

let getDocumentTablesCallCount = 0;
let getDocumentOutlineCallCount = 0;
let getDocumentFiguresCallCount = 0;

const clientMock = {
  getDocumentTables: async (docId) => {
    getDocumentTablesCallCount++;
    if (docId === 'doc-empty-tables') return mockEmptyTablesResponse;
    if (docId === 'doc-fail') throw new Error('Network error loading tables');
    return mockTablesResponse;
  },
  getDocumentOutline: async (docId) => {
    getDocumentOutlineCallCount++;
    if (docId === 'doc-empty-outline') return mockEmptyOutlineResponse;
    if (docId === 'doc-fail') throw new Error('Network error loading outline');
    return mockOutlineResponse;
  },
  getDocumentFigures: async (_docId) => {
    getDocumentFiguresCallCount++;
    return {
      document_id: 'doc-1',
      count: 1,
      figures: [{ element_id: 'fig-1', page_no: 1, caption: 'Fig 1', has_image: true }],
    };
  },
  apiClient: {
    get: async () => ({ data: new Uint8Array([137, 80, 78, 71]) }),
  },
};

const docCache = load('../src/cache/documentCache.ts', {
  '../api/client': clientMock,
});

test('Paper Outline caching: avoids duplicate GET requests on tab switch', async () => {
  docCache.clearUserDocumentCache();
  getDocumentOutlineCallCount = 0;

  // Initial fetch triggers backend API
  const outline1 = await docCache.fetchOutlineData('user-1', 'doc-1', 'v1');
  assert.equal(outline1.length, 2);
  assert.equal(getDocumentOutlineCallCount, 1);

  // Switching away and returning reads from cache without GET request
  const outline2 = await docCache.fetchOutlineData('user-1', 'doc-1', 'v1');
  assert.equal(outline2.length, 2);
  assert.equal(getDocumentOutlineCallCount, 1);

  // Synchronous getter returns cached outline immediately
  const syncOutline = docCache.getCachedOutlineData('user-1', 'doc-1', 'v1');
  assert.ok(syncOutline);
  assert.equal(syncOutline.outline.length, 2);
});

test('Paper Outline caching: legitimate empty outline is cached and avoids refetching', async () => {
  docCache.clearUserDocumentCache();
  getDocumentOutlineCallCount = 0;

  // First fetch for document with no headings returns empty array
  const empty1 = await docCache.fetchOutlineData('user-1', 'doc-empty-outline', 'v1');
  assert.equal(empty1.length, 0);
  assert.equal(getDocumentOutlineCallCount, 1);

  // Return to outline tab: reads cached empty result without duplicate GET request
  const empty2 = await docCache.fetchOutlineData('user-1', 'doc-empty-outline', 'v1');
  assert.equal(empty2.length, 0);
  assert.equal(getDocumentOutlineCallCount, 1);

  // Synchronous getter confirms cached empty outline
  const syncEmpty = docCache.getCachedOutlineData('user-1', 'doc-empty-outline', 'v1');
  assert.ok(syncEmpty);
  assert.equal(syncEmpty.outline.length, 0);
});

test('Tables caching: avoids duplicate GET requests and caches non-empty results', async () => {
  docCache.clearUserDocumentCache();
  getDocumentTablesCallCount = 0;

  // First request fetches tables
  const tables1 = await docCache.fetchTableData('user-1', 'doc-1', 'v1');
  assert.equal(tables1.length, 2);
  assert.equal(getDocumentTablesCallCount, 1);

  // Return to tab: served from cache
  const tables2 = await docCache.fetchTableData('user-1', 'doc-1', 'v1');
  assert.equal(tables2.length, 2);
  assert.equal(getDocumentTablesCallCount, 1);

  // Synchronous getter returns cached tables immediately
  const syncTables = docCache.getCachedTableData('user-1', 'doc-1', 'v1');
  assert.ok(syncTables);
  assert.equal(syncTables.tables.length, 2);
  assert.equal(syncTables.count, 2);
});

test('Tables caching: legitimate empty tables response (count: 0) is cached', async () => {
  docCache.clearUserDocumentCache();
  getDocumentTablesCallCount = 0;

  // Document with no tables
  const emptyTables1 = await docCache.fetchTableData('user-1', 'doc-empty-tables', 'v1');
  assert.equal(emptyTables1.length, 0);
  assert.equal(getDocumentTablesCallCount, 1);

  // Return to Tables view: must NOT repeat GET request
  const emptyTables2 = await docCache.fetchTableData('user-1', 'doc-empty-tables', 'v1');
  assert.equal(emptyTables2.length, 0);
  assert.equal(getDocumentTablesCallCount, 1);

  // Synchronous getter confirms empty table result is preserved in cache
  const syncEmpty = docCache.getCachedTableData('user-1', 'doc-empty-tables', 'v1');
  assert.ok(syncEmpty);
  assert.equal(syncEmpty.count, 0);
  assert.equal(syncEmpty.tables.length, 0);
});

test('Failed API requests are NOT cached as successful results', async () => {
  docCache.clearUserDocumentCache();
  getDocumentTablesCallCount = 0;
  getDocumentOutlineCallCount = 0;

  // Tables failure
  await assert.rejects(
    () => docCache.fetchTableData('user-1', 'doc-fail', 'v1'),
    /Network error/
  );
  assert.equal(docCache.getCachedTableData('user-1', 'doc-fail', 'v1'), null);

  // Outline failure
  await assert.rejects(
    () => docCache.fetchOutlineData('user-1', 'doc-fail', 'v1'),
    /Network error/
  );
  assert.equal(docCache.getCachedOutlineData('user-1', 'doc-fail', 'v1'), null);
});

test('Tenant, document and revision isolation prevents data leakage', async () => {
  docCache.clearUserDocumentCache();
  getDocumentTablesCallCount = 0;

  // User A requests doc-1
  await docCache.fetchTableData('user-A', 'doc-1', 'rev-1');
  assert.equal(getDocumentTablesCallCount, 1);

  // User B requests same doc-1 -> isolated cache misses, triggers fetch
  await docCache.fetchTableData('user-B', 'doc-1', 'rev-1');
  assert.equal(getDocumentTablesCallCount, 2);

  // User A with revision 2 -> isolated revision triggers fetch
  await docCache.fetchTableData('user-A', 'doc-1', 'rev-2');
  assert.equal(getDocumentTablesCallCount, 3);
});

test('Document deletion and user logout invalidates all categories (figures, tables, outline)', async () => {
  docCache.clearUserDocumentCache();

  // Populate cache for all three categories
  await docCache.fetchTableData('user-1', 'doc-1', 'v1');
  await docCache.fetchOutlineData('user-1', 'doc-1', 'v1');
  await docCache.fetchFigureMetadata('user-1', 'doc-1', 'v1');

  assert.ok(docCache.getCachedTableData('user-1', 'doc-1', 'v1'));
  assert.ok(docCache.getCachedOutlineData('user-1', 'doc-1', 'v1'));
  assert.ok(docCache.getCachedFigureMetadata('user-1', 'doc-1', 'v1'));

  // Invalidate single document
  docCache.invalidateDocumentCache('user-1', 'doc-1');

  assert.equal(docCache.getCachedTableData('user-1', 'doc-1', 'v1'), null);
  assert.equal(docCache.getCachedOutlineData('user-1', 'doc-1', 'v1'), null);
  assert.equal(docCache.getCachedFigureMetadata('user-1', 'doc-1', 'v1'), null);

  // Repopulate and test clearUserDocumentCache
  await docCache.fetchTableData('user-1', 'doc-2', 'v1');
  assert.ok(docCache.getCachedTableData('user-1', 'doc-2', 'v1'));
  docCache.clearUserDocumentCache('user-1');
  assert.equal(docCache.getCachedTableData('user-1', 'doc-2', 'v1'), null);
});

test('RAG state caching persists question, answer, chunks, citations and invalidates on deletion', () => {
  docCache.clearUserDocumentCache();

  const ragState = {
    question: 'What is the methodology?',
    answer: 'The paper uses transformer architectures.',
    retrievedChunks: [{ chunk_id: 'c1', text: 'Transformer details' }],
    citations: ['1'],
    selectedCitation: '1',
    expandedChunkId: 'c1',
    showAllChunks: true,
  };

  // Cache state for user-1, doc-1, rev-1
  docCache.setCachedRagState('user-1', 'doc-1', 'rev-1', ragState);

  // Synchronous read
  const cached = docCache.getCachedRagState('user-1', 'doc-1', 'rev-1');
  assert.ok(cached);
  assert.equal(cached.question, 'What is the methodology?');
  assert.equal(cached.answer, 'The paper uses transformer architectures.');
  assert.equal(cached.retrievedChunks.length, 1);
  assert.equal(cached.citations[0], '1');

  // Isolation across revision and user
  assert.equal(docCache.getCachedRagState('user-1', 'doc-1', 'rev-2'), null);
  assert.equal(docCache.getCachedRagState('user-2', 'doc-1', 'rev-1'), null);

  // Invalidate specific document
  docCache.invalidateDocumentCache('user-1', 'doc-1');
  assert.equal(docCache.getCachedRagState('user-1', 'doc-1', 'rev-1'), null);

  // Repopulate and test clearUserDocumentCache
  docCache.setCachedRagState('user-1', 'doc-2', 'rev-1', ragState);
  assert.ok(docCache.getCachedRagState('user-1', 'doc-2', 'rev-1'));
  docCache.clearUserDocumentCache('user-1');
  assert.equal(docCache.getCachedRagState('user-1', 'doc-2', 'rev-1'), null);

  // Test default 'active' revision and question typing update
  docCache.setCachedRagState('user-1', 'doc-3', 'active', {
    question: 'How does attention work?',
    topK: 5,
    answerState: { synthesis: null, evidencePassages: [], activeCitationId: null, error: null, notice: null },
  });
  const cachedActive = docCache.getCachedRagState('user-1', 'doc-3');
  assert.ok(cachedActive);
  assert.equal(cachedActive.question, 'How does attention work?');

  // Typing continuation updates question in place
  docCache.setCachedRagState('user-1', 'doc-3', 'active', {
    ...cachedActive,
    question: 'How does attention work in transformers?',
  });
  const updatedActive = docCache.getCachedRagState('user-1', 'doc-3');
  assert.equal(updatedActive.question, 'How does attention work in transformers?');
});
