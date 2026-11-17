import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';

// Use the project's installed TypeScript and Node test runner; no test dependencies or emitted files.
const require = createRequire(new URL('../package.json', import.meta.url));
const ts = require('typescript');
function load(relative) {
  const source = readFileSync(new URL(relative, import.meta.url), 'utf8');
  const { outputText } = ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2022,
  }});
  const module = { exports: {} };
  new Function('require', 'module', 'exports', outputText)(require, module, module.exports);
  return module.exports;
}
const { validateSynthesisResponse, validateSearchResponse } = load('../src/api/responseValidation.ts');
const { answerReducer, initialAnswerState } = load('../src/components/workspace/answerState.ts');
const { CitationChips } = load('../src/components/workspace/CitationChips.tsx');
const { AnswerOutcomeNotice } = load('../src/components/workspace/AnswerOutcomeNotice.tsx');
const { renderToStaticMarkup } = require('react-dom/server');

const passage = { document_id: 'paper.pdf', chunk_id: 'c1', text: 'Measured accuracy was 90%.', similarity_score: 0.9, page_no: 2, page_numbers: [2, 3], section_heading: 'Results' };
function answer() {
  return { question: 'Accuracy?', answer_text: '90% [1].', citations: [{ citation_id: 1, chunk_id: 'c1', page_numbers: [2, 3], section_heading: 'Results', passage: structuredClone(passage), relevance_score: 0.9 }], invalid_citations: [], model: 'openai/gpt-oss-20b', is_insufficient_evidence: false, finish_reason: 'stop', retrieved_passages: [structuredClone(passage)] };
}

test('authoritative backend citation contract and multiple pages render and select evidence', () => {
  const response = validateSynthesisResponse(answer(), 'Accuracy?');
  let selected;
  const chips = CitationChips({ citations: response.citations, activeCitationId: null, onSelect: id => { selected = id; } });
  const markup = renderToStaticMarkup(chips);
  assert.match(markup, /\[1\]/);
  assert.match(markup, /Page 2, 3/);
  assert.match(markup, /Results/);
  chips.props.children[0].props.onClick();
  assert.equal(selected, 'c1');
});

test('empty evidence refusal is valid', () => {
  const response = { ...answer(), citations: [], retrieved_passages: [], answer_text: 'Insufficient evidence.', is_insufficient_evidence: true, finish_reason: 'no_evidence' };
  assert.equal(validateSynthesisResponse(response, 'Accuracy?'), response);
});

test('uncited factual responses cannot render as answered or partial', () => {
  for (const outcome of ['answered', 'partial']) {
    assert.throws(() => validateSynthesisResponse({ ...answer(), outcome, citations: [], answer_text: 'Accuracy was 90%.' }, 'Accuracy?'));
  }
});

const retrieval = () => ({ mode: 'dense_fallback', tokenizer_version: 'technical_nfkc_casefold_v1',
  bm25_k1: 1.2, bm25_b: .75, rrf_k: 20, dense_candidate_count: 1, bm25_candidate_count: 0,
  fused_candidate_count: 0, final_candidate_count: 1, bm25_build_ms: 1, bm25_scoring_ms: 0,
  dense_ranking_ms: 1, fusion_ms: 0, degraded: true, failure_category: 'index_unavailable' });

test('degraded retrieval is validated and shown even for an answered synthesis', () => {
  const a = { ...answer(), outcome: 'answered', evidence_diagnostics: {
    sufficiency: 'uncalibrated', parts: [], excluded_chunk_ids: [], retrieval: retrieval(),
  } };
  validateSynthesisResponse(a, 'Accuracy?');
  const markup = renderToStaticMarkup(AnswerOutcomeNotice({ answer: a }));
  assert.match(markup, /Some search capabilities are temporarily unavailable/);
  assert.doesNotMatch(markup, /BM25|cosine|semantic retrieval only/);
});

test('invalid or contradictory retrieval diagnostics fail validation', () => {
  for (const changes of [{ mode: 'hybrid' }, { failure_category: 'private exception' },
    { bm25_build_ms: NaN }, { fused_candidate_count: 1000 }, { rrf_k: 0 }]) {
    const response = { document_id: 'doc', query: 'q', query_intent: 'general', total_results: 1,
      results: [passage], retrieval_diagnostics: { ...retrieval(), ...changes } };
    assert.throws(() => validateSearchResponse(response, 'doc', 'q'));
  }
});

test('malformed, incomplete and truncated API responses are rejected', () => {
  for (const value of [null, {}, [], { ...answer(), finish_reason: 'length' }, { ...answer(), answer_text: '' }, { ...answer(), retrieved_passages: null }, { ...answer(), citations: null }, { ...answer(), invalid_citations: ['[9]'] }, { ...answer(), question: 'Old question' }, { ...answer(), finish_reason: null }]) {
    assert.throws(() => validateSynthesisResponse(value, 'Accuracy?'));
  }
});

test('unknown, duplicated and mismatched citation references fail validation', () => {
  for (const mutate of [a => { a.citations[0].citation_id = 2; }, a => { a.citations.push(a.citations[0]); }, a => { a.citations[0].passage.document_id = 'other.pdf'; }, a => { a.citations[0].chunk_id = 'foreign'; }, a => { a.citations[0].page_numbers = [4]; }, a => { a.citations[0].passage.text = 'Unrelated'; }, a => { a.citations[0].passage.page_no = 4; }]) {
    const value = answer(); mutate(value);
    assert.throws(() => validateSynthesisResponse(value, 'Accuracy?'));
  }
});

test('search responses must match the current document, query and count', () => {
  const response = { document_id: 'doc_123', query: 'Accuracy?', query_intent: 'general', total_results: 1, results: [passage] };
  assert.equal(validateSearchResponse(response, 'doc_123', 'Accuracy?'), response);
  for (const value of [{ ...response, document_id: 'old' }, { ...response, query: 'old' }, { ...response, total_results: 2 }, { ...response, results: [passage, passage] }, { ...response, results: [{ ...passage, similarity_score: NaN }] }]) {
    assert.throws(() => validateSearchResponse(value, 'doc_123', 'Accuracy?'));
  }
});

test('new request clears previous synthesis, evidence, errors and active citation immediately', () => {
  const old = { ...initialAnswerState, requestId: 1, synthesis: answer(), evidencePassages: [passage], activeCitationId: 'c1', error: 'old error', notice: 'old notice' };
  const current = answerReducer(old, { type: 'begin', requestId: 2 });
  assert.equal(current.isLoading, true);
  assert.equal(current.synthesis, null);
  assert.deepEqual(current.evidencePassages, []);
  assert.equal(current.activeCitationId, null);
  assert.equal(current.error, null);
  assert.equal(current.notice, null);
});

test('failed request and evidence fallback cannot revive an old answer', () => {
  let state = answerReducer({ ...initialAnswerState, synthesis: answer(), evidencePassages: [passage] }, { type: 'begin', requestId: 2 });
  state = answerReducer(state, { type: 'update', requestId: 2, values: { error: 'Generation failed', isLoading: false } });
  assert.equal(state.synthesis, null);
  assert.deepEqual(state.evidencePassages, []);
  state = answerReducer(state, { type: 'update', requestId: 2, values: { evidencePassages: [passage], notice: 'Evidence only' } });
  assert.equal(state.synthesis, null);
  assert.equal(state.evidencePassages.length, 1);
});

test('late success, error and finish events do not change the newer request', () => {
  const state = answerReducer(initialAnswerState, { type: 'begin', requestId: 3 });
  for (const values of [{ synthesis: answer(), evidencePassages: [passage] }, { error: 'old failure' }, { isLoading: false }]) {
    assert.equal(answerReducer(state, { type: 'update', requestId: 2, values }), state);
  }
});

test('partial and insufficient outcomes render truthful notices with current evidence', () => {
  const partial = { ...answer(), outcome: 'partial', evidence_diagnostics: {
    sufficiency: 'uncalibrated', excluded_chunk_ids: [], parts: [
      { part_id: 1, question: 'Accuracy?', status: 'unassessed', support: 'not_judged', chunk_ids: ['c1'] },
      { part_id: 2, question: 'Space?', status: 'no_evidence', support: 'not_judged', chunk_ids: [] },
    ],
  }};
  assert.equal(validateSynthesisResponse(partial, 'Accuracy?'), partial);
  assert.match(renderToStaticMarkup(AnswerOutcomeNotice({ answer: partial })), /support only part of this question/);
  const refusal = { ...partial, outcome: 'insufficient_evidence', is_insufficient_evidence: true,
    finish_reason: 'insufficient_evidence', answer_text: 'Insufficient evidence.', citations: [],
    evidence_diagnostics: { ...partial.evidence_diagnostics, parts: [] } };
  assert.equal(validateSynthesisResponse(refusal, 'Accuracy?'), refusal);
  const markup = renderToStaticMarkup(AnswerOutcomeNotice({ answer: refusal }));
  assert.match(markup, /retrieved passages/);
  assert.doesNotMatch(markup, /paper does not contain/);
  assert.equal(AnswerOutcomeNotice({ answer: answer() }), null);
});

test('invalid outcome and part coverage contracts are rejected', () => {
  const diagnostics = { sufficiency: 'uncalibrated', excluded_chunk_ids: [], parts: [
    { part_id: 1, question: 'Accuracy?', status: 'no_evidence', support: 'not_judged', chunk_ids: ['c1'] },
  ] };
  for (const response of [{ ...answer(), outcome: 'unknown' }, { ...answer(), outcome: 'insufficient_evidence' },
    { ...answer(), evidence_diagnostics: diagnostics }, { ...answer(), evidence_diagnostics: { ...diagnostics, parts: null } }]) {
    assert.throws(() => validateSynthesisResponse(response, 'Accuracy?'));
  }
});

test('answer outcome must agree with the insufficiency flag', () => {
  for (const outcome of ['answered', 'partial']) {
    assert.throws(() => validateSynthesisResponse({
      ...answer(), outcome, is_insufficient_evidence: true,
    }, 'Accuracy?'));
    const valid = { ...answer(), outcome, is_insufficient_evidence: false };
    assert.equal(validateSynthesisResponse(valid, 'Accuracy?'), valid);
  }
  const refusal = { ...answer(), outcome: 'insufficient_evidence', citations: [],
    answer_text: 'Insufficient evidence.', is_insufficient_evidence: true };
  assert.equal(validateSynthesisResponse(refusal, 'Accuracy?'), refusal);
  assert.throws(() => validateSynthesisResponse({ ...refusal, is_insufficient_evidence: false }, 'Accuracy?'));
});

test('context exhaustion notice identifies the budget rather than missing paper information', () => {
  const response = { ...answer(), outcome: 'insufficient_evidence', citations: [],
    answer_text: 'Evidence could not fit the context budget.', is_insufficient_evidence: true,
    finish_reason: 'insufficient_evidence', evidence_diagnostics: {
      sufficiency: 'uncalibrated', excluded_chunk_ids: ['c1'], parts: [
        { part_id: 1, question: 'Accuracy?', status: 'budget_excluded', support: 'not_judged', chunk_ids: [] },
      ],
    } };
  validateSynthesisResponse(response, 'Accuracy?');
  const markup = renderToStaticMarkup(AnswerOutcomeNotice({ answer: response }));
  assert.match(markup, /Try a narrower question/);
  assert.doesNotMatch(markup, /do not contain sufficient evidence/);
});
