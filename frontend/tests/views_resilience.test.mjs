import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import React from 'react';
import ReactDOMServer from 'react-dom/server';

const require = createRequire(new URL('../package.json', import.meta.url));
const ts = require('typescript');

function loadModule(path, mocks = {}) {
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

test('Diagnose StructuredReaderView with tables and figures', () => {
  const mockDocWithTables = {
    document_id: 'doc-123',
    page_count: 5,
    element_count: 5,
    table_count: 1,
    figure_count: 1,
    metadata: {
      title: 'Test Paper',
      filename: 'paper.pdf',
      authors: ['Author A'],
      num_pages: 5,
    },
    elements: [
      {
        id: 'elem_1',
        element_type: 'heading',
        text: 'Introduction',
        level: 1,
        page_no: 1,
      },
      {
        id: 'elem_2',
        element_type: 'paragraph',
        text: 'This is a test paragraph.',
        page_no: 1,
      },
      {
        id: 'elem_3',
        element_type: 'table',
        text: 'Table text',
        caption: 'Table 1: Test table',
        page_no: 2,
        table_data: {
          columns: ['Col A', 'Col B'],
          rows: [
            { 'Col A': 'val1', 'Col B': 'val2' },
            { 'Col A': 'val3', 'Col B': 'val4' },
          ],
        },
      },
      {
        id: 'elem_4',
        element_type: 'figure',
        text: 'Figure text',
        caption: null,
        page_no: 3,
      },
      {
        id: 'elem_5',
        element_type: 'formula',
        text: 'x = y + 1',
        page_no: 4,
      },
    ],
  };

  const { StructuredReaderView } = loadModule('../src/components/workspace/StructuredReaderView.tsx', {
    '../PrivateImage': {
      PrivateImage: (props) => React.createElement('img', { alt: props.alt }),
    },
    '../../api/client': {
      getFigureImageUrl: (docId, elId) => `/api/documents/${docId}/figures/${elId}/image`,
    },
  });

  const html = ReactDOMServer.renderToString(
    React.createElement(StructuredReaderView, { doc: mockDocWithTables })
  );
  assert.ok(html.length > 0);
  assert.ok(html.includes('Introduction'));
  assert.ok(html.includes('val1'));
  console.log('StructuredReaderView successfully passed rendering test!');
});

test('Diagnose FiguresView with PrivateImage and safe blob handling', () => {
  const authMock = {
    useAuth: () => ({
      account: { user_id: 'user-123' },
    }),
  };

  const clientMock = {
    getFigureImageUrl: (docId, elId) => `/api/documents/${docId}/figures/${elId}/image`,
    apiClient: {
      get: async () => ({ data: new Blob(['png-data'], { type: 'image/png' }) }),
    },
    getDocumentFigures: async () => ({
      document_id: 'doc-123',
      count: 2,
      figures: [
        { element_id: 'fig_1', page_no: 1, caption: 'Figure 1', has_image: true },
        { element_id: 'fig_2', page_no: 2, caption: null, has_image: true },
      ],
    }),
  };

  if (!globalThis.URL.createObjectURL) {
    globalThis.URL.createObjectURL = (blob) => {
      if (!(blob instanceof Blob)) {
        throw new TypeError("Failed to execute 'createObjectURL' on 'URL': Overload resolution failed.");
      }
      return 'blob:http://localhost:5173/mock-uuid';
    };
    globalThis.URL.revokeObjectURL = () => {};
  }

  const figureCacheMock = {
    getCachedFigureMetadata: () => [
      { element_id: 'fig_1', page_no: 1, caption: 'Figure 1', has_image: true, image_url: '/api/doc/fig1' },
      { element_id: 'fig_2', page_no: 2, caption: null, has_image: true, image_url: '/api/doc/fig2' },
    ],
    fetchFigureMetadata: async () => [
      { element_id: 'fig_1', page_no: 1, caption: 'Figure 1', has_image: true, image_url: '/api/doc/fig1' },
      { element_id: 'fig_2', page_no: 2, caption: null, has_image: true, image_url: '/api/doc/fig2' },
    ],
    // Non-Blob cached item (e.g. ArrayBuffer or Uint8Array)
    getCachedFigureBlob: (userId, docId, elId) => new Uint8Array([1, 2, 3]),
    fetchFigureAssetBlob: async () => new Blob(['data'], { type: 'image/png' }),
  };

  const { PrivateImage } = loadModule('../src/components/PrivateImage.tsx', {
    '../auth/AuthProvider': authMock,
    '../cache/figureCache': figureCacheMock,
    '../api/client': clientMock,
  });

  const { FiguresView } = loadModule('../src/components/workspace/FiguresView.tsx', {
    '../auth/AuthProvider': authMock,
    '../cache/figureCache': figureCacheMock,
    '../../auth/AuthProvider': authMock,
    '../../cache/figureCache': figureCacheMock,
    '../../api/client': clientMock,
    '../PrivateImage': { PrivateImage },
  });

  const html = ReactDOMServer.renderToString(
    React.createElement(FiguresView, { documentId: 'doc-123' })
  );
  assert.ok(html.length > 0);
  assert.ok(html.includes('Extracted Document Figures'));
  console.log('FiguresView with PrivateImage successfully passed rendering test!');
});

test('Diagnose AskAnswerView rendering and resilience with cached and uncached state', () => {
  const authMock = {
    useAuth: () => ({ account: { user_id: 'user-test-123' } }),
  };
  const docCacheMock = {
    getCachedRagState: (userId, docId, revId) => ({
      question: 'What is the methodology?',
      topK: 5,
      answerState: {
        synthesis: {
          question: 'What is the methodology?',
          answer_text: 'The paper uses transformer architectures.',
          citations: [
            { citation_id: '1', chunk_id: 'c1', page_numbers: [1, 2], section_heading: 'Method' },
          ],
          invalid_citations: [],
          model: 'gpt-oss-20b',
          is_insufficient_evidence: false,
          finish_reason: 'stop',
          retrieved_passages: [],
        },
        evidencePassages: [
          { chunk_id: 'c1', text: 'Transformer details', page_numbers: [1] },
        ],
        activeCitationId: 'c1',
        error: null,
        notice: null,
      },
    }),
    setCachedRagState: () => {},
  };
  const clientMock = {
    searchEvidence: async () => ({ results: [] }),
    synthesizeAnswer: async () => ({ answer_text: '' }),
  };

  const { CitationChips } = loadModule('../src/components/workspace/CitationChips.tsx');
  const answerStateModule = loadModule('../src/components/workspace/answerState.ts');
  const outcomeNoticeModule = loadModule('../src/components/workspace/AnswerOutcomeNotice.tsx');

  const { AskAnswerView } = loadModule('../src/components/workspace/AskAnswerView.tsx', {
    '../../auth/AuthProvider': authMock,
    '../../cache/documentCache': docCacheMock,
    '../../api/client': clientMock,
    './CitationChips': { CitationChips },
    './answerState': answerStateModule,
    './AnswerOutcomeNotice': outcomeNoticeModule,
  });

  // Render with cached RAG state
  const htmlWithCache = ReactDOMServer.renderToString(
    React.createElement(AskAnswerView, {
      documentId: 'doc-123',
      documentFilename: 'paper.pdf',
      systemStatus: { status: 'ready', groq_configured: true, groq_model: 'gpt-oss-20b' },
      revisionId: 'rev-1',
    })
  );
  assert.ok(htmlWithCache.includes('Retrieved Evidence'));
  assert.ok(htmlWithCache.includes('The paper uses transformer architectures.'));
  assert.ok(htmlWithCache.includes('Referenced Citations'));

  // Render without cache (clean initial state)
  const docCacheEmptyMock = {
    getCachedRagState: () => null,
    setCachedRagState: () => {},
  };
  const { AskAnswerView: AskAnswerViewEmpty } = loadModule('../src/components/workspace/AskAnswerView.tsx', {
    '../../auth/AuthProvider': authMock,
    '../../cache/documentCache': docCacheEmptyMock,
    '../../api/client': clientMock,
    './CitationChips': { CitationChips },
    './answerState': answerStateModule,
    './AnswerOutcomeNotice': outcomeNoticeModule,
  });
  const htmlEmpty = ReactDOMServer.renderToString(
    React.createElement(AskAnswerViewEmpty, {
      documentId: 'doc-456',
      documentFilename: 'paper2.pdf',
      systemStatus: null,
      revisionId: 'rev-1',
    })
  );
  assert.ok(htmlEmpty.includes('Retrieved Evidence'));
  assert.ok(htmlEmpty.includes('Ready to Synthesize Research Answers'));
  console.log('AskAnswerView successfully passed rendering test with and without cache!');
});
