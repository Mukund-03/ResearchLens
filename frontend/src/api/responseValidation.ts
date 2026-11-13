import type { RetrievedPassage, SearchResponse, SynthesisResponse } from './client';

type RecordValue = Record<string, unknown>;
function record(value: unknown): RecordValue {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('Malformed API response.');
  return value as RecordValue;
}
const text = (value: unknown): value is string => typeof value === 'string' && value.trim().length > 0;
const page = (value: unknown): value is number => typeof value === 'number' && Number.isInteger(value) && value > 0;
const finite = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value);

function passages(value: unknown): RetrievedPassage[] {
  if (!Array.isArray(value)) throw new Error('Missing retrieved evidence.');
  const seen = new Set<string>();
  let document: unknown;
  for (const item of value) {
    const p = record(item);
    if (!text(p.chunk_id) || seen.has(p.chunk_id) || !text(p.document_id) || !text(p.text) || !finite(p.similarity_score)) throw new Error('Invalid evidence record.');
    seen.add(p.chunk_id);
    document ??= p.document_id;
    if (p.document_id !== document || !page(p.page_no) || !Array.isArray(p.page_numbers) || p.page_numbers.some(n => !page(n)) || new Set(p.page_numbers).size !== p.page_numbers.length || (p.page_numbers.length > 0 && p.page_numbers[0] !== p.page_no)) throw new Error('Invalid evidence provenance.');
    if (p.section_heading !== null && typeof p.section_heading !== 'string') throw new Error('Invalid evidence section.');
  }
  return value as RetrievedPassage[];
}

export function validateSearchResponse(value: unknown, documentId: string, query: string): SearchResponse {
  const result = record(value);
  const evidence = passages(result.results);
  if (result.document_id !== documentId || result.query !== query || result.total_results !== evidence.length || typeof result.query_intent !== 'string') throw new Error('Evidence response does not match this request.');
  return value as SearchResponse;
}

export function validateSynthesisResponse(value: unknown, question: string): SynthesisResponse {
  const result = record(value);
  const evidence = passages(result.retrieved_passages);
  if (result.question !== question || !text(result.answer_text) || !text(result.model) || typeof result.is_insufficient_evidence !== 'boolean' || !Array.isArray(result.invalid_citations) || result.invalid_citations.length || !Array.isArray(result.citations)) throw new Error('Incomplete answer response.');
  if (result.finish_reason !== 'stop' && !(['no_evidence', 'insufficient_evidence'].includes(String(result.finish_reason)) && result.is_insufficient_evidence && result.citations.length === 0 && (result.finish_reason !== 'no_evidence' || evidence.length === 0))) throw new Error('Answer completion failed validation.');
  if (result.outcome !== undefined) {
    if (typeof result.outcome !== 'string' || !['answered', 'partial', 'insufficient_evidence'].includes(result.outcome)) throw new Error('Invalid answer outcome.');
    if ((result.outcome === 'insufficient_evidence') !== result.is_insufficient_evidence || result.outcome === 'partial' && result.finish_reason !== 'stop') throw new Error('Inconsistent answer outcome.');
  }
  if (result.evidence_diagnostics !== undefined) {
    const diagnostics = record(result.evidence_diagnostics);
    if (typeof diagnostics.sufficiency !== 'string' || !Array.isArray(diagnostics.parts) || diagnostics.parts.length > 4 || !Array.isArray(diagnostics.excluded_chunk_ids)) throw new Error('Malformed evidence diagnostics.');
    const partIds = new Set<number>();
    for (const item of diagnostics.parts) {
      const part = record(item);
      if (!page(part.part_id) || part.part_id > 4 || partIds.has(part.part_id) || !text(part.question) || part.support !== 'not_judged' || !['unassessed', 'no_evidence', 'budget_excluded'].includes(String(part.status)) || !Array.isArray(part.chunk_ids) || part.chunk_ids.some(id => !evidence.some(p => p.chunk_id === id))) throw new Error('Invalid question part coverage.');
      partIds.add(part.part_id);
      if (part.status !== 'unassessed' && part.chunk_ids.length) throw new Error('Inconsistent question part coverage.');
    }
  }
  const seen = new Set<number>();
  for (const item of result.citations) {
    const c = record(item);
    if (!page(c.citation_id) || seen.has(c.citation_id) || c.citation_id > evidence.length) throw new Error('Invalid citation identifier.');
    seen.add(c.citation_id);
    const p = record(c.passage);
    const expected = evidence[c.citation_id - 1];
    const expectedPages = expected.page_numbers.length ? expected.page_numbers : [expected.page_no];
    for (const field of ['chunk_id', 'document_id', 'text', 'page_no', 'section_heading', 'similarity_score'] as const) {
      if (p[field] !== expected[field]) throw new Error('Citation is outside the current retrieval result.');
    }
    if (JSON.stringify(p.page_numbers) !== JSON.stringify(expected.page_numbers) || c.chunk_id !== expected.chunk_id || c.section_heading !== expected.section_heading || JSON.stringify(c.page_numbers) !== JSON.stringify(expectedPages) || c.relevance_score !== expected.similarity_score) throw new Error('Citation provenance mismatch.');
  }
  return value as SynthesisResponse;
}
