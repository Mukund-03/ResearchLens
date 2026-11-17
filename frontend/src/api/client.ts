import { validateSearchResponse, validateSynthesisResponse } from './responseValidation';
/**
 * Centralized API client for ResearchLens backend.
 * Uses axios with configurable base URL and typed response models.
 */

import axios from 'axios';
import { supabase } from '../auth/supabase';
import { loadSession } from '../auth/session';
import { bearerSubject } from '../auth/requestSession';

const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

export const apiClient = axios.create({
  baseURL: BASE_URL,
  headers: {
    'Accept': 'application/json',
  },
});

apiClient.interceptors.request.use(async config => {
  if (config.headers.Authorization) return config;
  const session = await loadSession(supabase);
  if (session) config.headers.Authorization = 'Bearer '+session.access_token;
  return config;
});

apiClient.interceptors.response.use(response => response, async error => {
  const request = error.config;
  if (error.response?.status !== 401 || !request || !supabase) throw error;
  const subject = bearerSubject(request.headers?.Authorization);
  const current = await loadSession(supabase);
  if (!subject || current?.user.id !== subject) throw error;
  const expire = async () => {
    const latest = await loadSession(supabase);
    if (!latest || latest.user.id === subject) window.dispatchEvent(new Event('researchlens:session-expired'));
  };
  if (request._sessionRetried) { await expire(); throw error; }
  request._sessionRetried = true;
  try {
    const next = request.headers.Authorization !== 'Bearer ' + current.access_token
      ? current : await loadSession(supabase, { forceRefresh: true });
    if (!next) { await expire(); throw error; }
    const latest = await loadSession(supabase);
    if (next.user.id !== subject || latest?.user.id !== subject) throw error;
    request.headers.Authorization = 'Bearer ' + next.access_token;
    return await apiClient.request(request);
  } catch (failure) {
    const status = (failure as { status?: number; response?: { status?: number } })?.status ?? (failure as { response?: { status?: number } })?.response?.status;
    if (status === 400 || status === 401 || status === 403) await expire();
    throw failure;
  }
});

export interface SystemStatus {
  status: string;
  embedding_provider?: 'jina';
  embedding_configured?: boolean;
  embedding_model?: string;
  embedding_rate_limit?: string;
  jina_configured?: boolean;
  jina_model?: string;
  groq_configured: boolean;
  groq_model: string;
}

export interface UploadResponse {
  document_id: string;
  task_id: string;
  filename: string;
  status: string;
  message: string;
}

export interface ProgressStatus {
  task_id: string;
  document_id: string;
  stage: number;
  total_stages: number;
  stage_name: string;
  progress: number;
  status: 'pending' | 'processing' | 'ready' | 'error';
  error: string | null;
  details: string | null;
}

export interface DocumentMetadata {
  filename: string;
  file_size_bytes: number;
  file_size_display: string;
  num_pages: number;
  title: string | null;
  authors?: string[];
  parse_duration_seconds: number;
  ocr_enabled: boolean;
  status: string;
  errors: string[];
}

export interface DocumentElement {
  id: string;
  element_type: string;
  raw_label: string;
  text: string;
  page_no?: number;
  level?: number;
  caption?: string;
  has_image?: boolean;
  table_data?: {
    columns: string[];
    rows: any[][];
  };
  table_markdown?: string;
}

export interface DocumentDetail {
  document_id: string;
  active_revision_id?: string;
  metadata: DocumentMetadata;
  element_count: number;
  page_count: number;
  table_count: number;
  figure_count: number;
  elements: DocumentElement[];
}

export interface LibraryDocument {
  id: string;
  original_filename: string;
  ingestion_status: 'pending_upload' | 'queued' | 'processing' | 'ready' | 'failed' | 'deleting' | string;
  progress_stage?: number;
  progress_stage_name?: string;
  progress_value?: number;
  last_error?: string | null;
  created_at: string;
}

export interface OutlineItem {
  element_id: string;
  text: string;
  level: number;
  page_no: number | null;
}

export interface DocumentOutlineResponse {
  document_id: string;
  outline: OutlineItem[];
}

export interface TableItem {
  element_id: string;
  page_no: number | null;
  caption: string | null;
  markdown: string;
  columns: string[];
  rows: any[][];
}

export interface TablesResponse {
  document_id: string;
  count: number;
  tables: TableItem[];
}

export interface FigureItem {
  element_id: string;
  page_no: number | null;
  caption: string | null;
  has_image: boolean;
  image_url?: string | null;
}

export interface FiguresResponse {
  document_id: string;
  count: number;
  figures: FigureItem[];
}

export interface RetrievalStatusResponse {
  document_id: string;
  is_indexed: boolean;
  total_chunks: number;
  indexed_chunks: number;
  cache_key: string | null;
}

export interface RetrievedPassage {
  document_id: string;
  page_numbers: number[];
  chunk_id: string;
  text: string;
  score?: number;
  similarity_score?: number;
  raw_similarity?: number;
  cosine_similarity?: number;
  ranking_score?: number;
  revision_id?: string;
  dense_ranking_score?: number;
  bm25_score?: number;
  rrf_score?: number;
  rank?: number;
  page_no: number | null;
  section_heading: string | null;
  element_id?: string;
}

export interface RetrievalDiagnostics {
  mode: 'hybrid' | 'dense_fallback';
  tokenizer_version: string;
  bm25_k1: number;
  bm25_b: number;
  rrf_k: number;
  dense_candidate_count: number;
  bm25_candidate_count: number;
  fused_candidate_count: number;
  final_candidate_count: number;
  bm25_build_ms: number;
  bm25_scoring_ms: number;
  dense_ranking_ms: number;
  fusion_ms: number;
  degraded: boolean;
  failure_category: 'index_unavailable' | 'resource_unavailable' | null;
  parts?: (RetrievalDiagnostics & { part_id: number })[];
}

export interface SearchResponse {
  document_id: string;
  query: string;
  query_intent: string;
  total_results: number;
  results: RetrievedPassage[];
  retrieval_diagnostics?: RetrievalDiagnostics;
}

export interface GroundedCitation {
  citation_id: number;
  chunk_id: string;
  page_numbers: number[];
  section_heading: string | null;
  passage: RetrievedPassage;
  relevance_score: number;
}

export interface SynthesisResponse {
  question: string;
  answer_text: string;
  citations: GroundedCitation[];
  invalid_citations: string[];
  model: string;
  is_insufficient_evidence: boolean;
  finish_reason: string | null;
  retrieved_passages: RetrievedPassage[];
  outcome?: 'answered' | 'partial' | 'insufficient_evidence';
  evidence_diagnostics?: {
    sufficiency: string;
    parts: { part_id: number; question: string; status: 'unassessed' | 'no_evidence' | 'budget_excluded'; support: string; chunk_ids: string[] }[];
    excluded_chunk_ids: string[];
    retrieval?: RetrievalDiagnostics;
  };
}

export interface EvaluationRecord {
  record_id: string;
  document_id: string;
  document_filename: string;
  chunk_id: string;
  passage_text: string;
  page_no: number | null;
  rank: number;
  raw_similarity?: number | null;
  cosine_similarity?: number | null;
  ranking_score: number;
  score?: number;
  section_heading: string | null;
  relevance_label: number | null; // 2 = relevant, 1 = partial, 0 = irrelevant, null = unlabeled
  expected_chunk_id?: string | null;
}

/**
 * Get image URL for a figure element, respecting API base URL.
 */
export function getFigureImageUrl(documentId: string, elementId: string): string {
  const apiBase = import.meta.env.VITE_API_BASE_URL || '';
  return `${apiBase}/api/documents/${documentId}/figures/${elementId}/image`;
}

export interface EvaluationRun {
  run_id: string;
  document_id: string;
  document_filename: string;
  query_text: string;
  query_intent: string;
  origin: string; // 'manual' | 'synthetic_draft'
  timestamp: string;
  records: EvaluationRecord[];
}

export interface EvaluationRunsResponse {
  count: number;
  runs: EvaluationRun[];
}

export interface EvaluationMetricsResponse {
  total_runs: number;
  total_records: number;
  labeled_records: number;
  unlabeled_records: number;
  label_breakdown: {
    directly_relevant_2: number;
    partially_relevant_1: number;
    irrelevant_0: number;
    unlabeled: number;
  };
  precision_at_k: Record<string, number | null>;
  mrr: number | null;
  judgment_coverage: number;
  complete_runs: number;
  incomplete_runs: number;
}

export interface DraftDatasetResponse {
  document_id: string;
  created_count: number;
  skipped_count: number;
  cases: Array<{
    query_text: string;
    query_intent: string;
    section_heading: string | null;
    expected_chunk_id: string | null;
  }>;
}

// ---------------------------------------------------------------------------
// API Methods
// ---------------------------------------------------------------------------

/**
 * Fetch system health and credential status without exposing keys.
 */
export async function getSystemStatus(): Promise<SystemStatus> {
  const response = await apiClient.get<SystemStatus>('/api/system/status');
  return response.data;
}

/**
 * Upload a research paper PDF file to the backend processing pipeline.
 */
export async function uploadDocument(
  file: File,
  onUploadProgress?: (percent: number) => void
): Promise<UploadResponse> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await apiClient.post<UploadResponse>('/api/documents/upload', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
    onUploadProgress: (progressEvent) => {
      if (progressEvent.total && onUploadProgress) {
        const percent = Math.round((progressEvent.loaded * 100) / progressEvent.total);
        onUploadProgress(percent);
      }
    },
  });

  return response.data;
}

/**
 * Poll document processing progress.
 */
export async function getDocumentStatus(documentId: string): Promise<ProgressStatus> {
  const response = await apiClient.get<ProgressStatus>(`/api/documents/${documentId}/status`);
  return response.data;
}

/**
 * Create an EventSource connection for Server-Sent Events (SSE) progress streaming.
 */
export interface ProgressSource { onmessage: ((event: {data:string})=>void) | null; onerror: (()=>void) | null; close: ()=>void; }
export function createProgressEventSource(documentId: string): ProgressSource {
  const controller=new AbortController();
  const source: ProgressSource={onmessage:null,onerror:null,close:()=>controller.abort()};
  void (async()=>{
    try {
      const session=await loadSession(supabase);
      if(!session) throw new Error('Sign in required');
      const response=await fetch(BASE_URL+'/api/documents/'+encodeURIComponent(documentId)+'/progress', {headers:{Authorization:'Bearer '+session.access_token},signal:controller.signal});
      if(!response.ok || !response.body) throw new Error('Progress unavailable');
      const reader=response.body.getReader(); const decoder=new TextDecoder(); let buffer='';
      while(!controller.signal.aborted){
        const {value,done}=await reader.read(); if(done) break;
        buffer+=decoder.decode(value,{stream:true});
        let boundary: number;
        while((boundary=buffer.indexOf('\n\n'))>=0){
          const event=buffer.slice(0,boundary); buffer=buffer.slice(boundary+2);
          const line=event.split('\n').find(line=>line.startsWith('data: '));
          if(line) source.onmessage?.({data:line.slice(6)});
        }
      }
      if(!controller.signal.aborted) source.onerror?.();
    }catch{if(!controller.signal.aborted) source.onerror?.();}
  })();
  return source;
}

/**
 * Fetch full structured document detail.
 */
export async function getDocumentDetail(
  documentId: string,
  page?: number,
  type?: string
): Promise<DocumentDetail> {
  const params: Record<string, any> = {};
  if (page !== undefined) params.page = page;
  if (type) params.type = type;

  const response = await apiClient.get<DocumentDetail>(`/api/documents/${documentId}`, { params });
  return response.data;
}

/**
 * Fetch document outline / sections.
 */
export async function getDocumentOutline(documentId: string): Promise<DocumentOutlineResponse> {
  const response = await apiClient.get<DocumentOutlineResponse>(`/api/documents/${documentId}/outline`);
  return response.data;
}

/**
 * Fetch extracted structured tables from document.
 */
export async function getDocumentTables(documentId: string): Promise<TablesResponse> {
  const response = await apiClient.get<TablesResponse>(`/api/documents/${documentId}/tables`);
  return response.data;
}

/**
 * Fetch extracted figures from document.
 */
export async function getDocumentFigures(documentId: string): Promise<FiguresResponse> {
  const response = await apiClient.get<FiguresResponse>(`/api/documents/${documentId}/figures`);
  return response.data;
}

/**
 * List documents in the authenticated user's library.
 */
export async function getLibraryDocuments(): Promise<LibraryDocument[]> {
  const response = await apiClient.get<{ documents: LibraryDocument[] }>('/api/documents');
  return response.data.documents;
}

/**
 * Delete a document from the user's library.
 */
export async function deleteDocument(documentId: string): Promise<void> {
  await apiClient.delete(`/api/documents/${documentId}`);
}

/**
 * Retry failed document analysis.
 */
export async function retryDocument(documentId: string): Promise<void> {
  await apiClient.post(`/api/documents/${documentId}/retry`);
}

/**
 * Export document in markdown, json, or text format.
 */
export async function exportDocument(
  documentId: string,
  format: 'json' | 'markdown' | 'text'
): Promise<string> {
  const response = await apiClient.get<string>(`/api/documents/${documentId}/export`, {
    params: { format },
    responseType: 'text',
  });
  return response.data;
}

/**
 * Fetch retrieval indexing status for a document.
 */
export async function getRetrievalStatus(documentId: string): Promise<RetrievalStatusResponse> {
  const response = await apiClient.get<RetrievalStatusResponse>(`/api/retrieval/${documentId}/status`);
  return response.data;
}

/**
 * Search top-k evidence passages for a question.
 */
export async function searchEvidence(
  documentId: string,
  query: string,
  topK: number = 5
): Promise<SearchResponse> {
  const response = await apiClient.post<SearchResponse>(`/api/retrieval/${documentId}/search`, {
    query,
    top_k: topK,
  });
  return validateSearchResponse(response.data, documentId, query);
}

/**
 * Request grounded synthesis answer from Groq with verified citations.
 */
export async function synthesizeAnswer(
  documentId: string,
  question: string,
  topK: number = 5,
  model?: string,
  temperature?: number
): Promise<SynthesisResponse> {
  const response = await apiClient.post<SynthesisResponse>(`/api/generation/${documentId}/synthesis`, {
    question,
    top_k: topK,
    model,
    temperature,
  });
  return validateSynthesisResponse(response.data, question);
}

/**
 * Fetch all evaluation runs for a document.
 */
export async function getEvaluationRuns(documentId?: string): Promise<EvaluationRunsResponse> {
  const params: Record<string, any> = {};
  if (documentId) params.document_id = documentId;

  const response = await apiClient.get<EvaluationRunsResponse>('/api/evaluation/records', { params });
  return response.data;
}

/**
 * Update relevance label for an evaluation record.
 */
export async function updateRelevanceLabel(
  recordId: string,
  relevanceLabel: number | null
): Promise<{ success: boolean; record_id: string; relevance_label: number | null }> {
  const response = await apiClient.post(`/api/evaluation/records/${recordId}/label`, {
    relevance_label: relevanceLabel,
  });
  return response.data;
}

/**
 * Fetch evaluation benchmark metrics.
 */
export async function getEvaluationMetrics(): Promise<EvaluationMetricsResponse> {
  const response = await apiClient.get<EvaluationMetricsResponse>('/api/evaluation/metrics');
  return response.data;
}

/**
 * Generate synthetic draft evaluation dataset.
 */
export async function generateDraftDataset(
  documentId: string,
  maxCases: number = 10
): Promise<DraftDatasetResponse> {
  const response = await apiClient.post<DraftDatasetResponse>(
    `/api/evaluation/draft-dataset/${documentId}`,
    { max_cases: maxCases }
  );
  return response.data;
}

/**
 * Download evaluation CSV file.
 */
export async function downloadEvaluationCsv(): Promise<string> {
  const response = await apiClient.get<string>('/api/evaluation/export', {
    responseType: 'text',
  });
  return response.data;
}

/**
 * Upload and sync evaluation CSV file.
 */
export async function importEvaluationCsv(
  file: File
): Promise<{ updated_labels_count: number; new_records_count: number; message: string }> {
  const formData = new FormData();
  formData.append('file', file);

  const response = await apiClient.post('/api/evaluation/import', formData, {
    headers: {
      'Content-Type': 'multipart/form-data',
    },
  });
  return response.data;
}

// -------------------------------------------------------------------------
// Admin Usage Analytics Interfaces & API
// -------------------------------------------------------------------------
export interface UsageOverview {
  total_requests: number;
  successful_requests: number;
  failed_requests: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_tokens: number;
  total_cached_tokens: number;
  total_uncached_tokens: number;
  cache_hit_rate: number;
  requests_with_cache_hits: number;
  request_cache_hit_rate: number;
  estimated_cost_usd: number | null;
  pricing_available: boolean;
  average_latency_ms: number;
}

export interface CacheTimelineItem {
  date: string;
  requests: number;
  prompt_tokens: number;
  cached_tokens: number;
  uncached_tokens: number;
  cache_hit_rate: number;
  requests_with_hits: number;
}

export interface CacheStats {
  total_requests: number;
  requests_with_cache_hits: number;
  total_prompt_tokens: number;
  total_cached_tokens: number;
  total_uncached_tokens: number;
  cache_hit_rate: number;
  request_cache_hit_rate: number;
  timeline: CacheTimelineItem[];
}

export interface ModelStatItem {
  model: string;
  requests: number;
  successful_requests: number;
  failed_requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cached_tokens: number;
  cache_hit_rate: number;
  estimated_cost_usd: number | null;
  average_latency_ms: number;
}

export interface ModelUsageResponse {
  models: ModelStatItem[];
}

export interface UsageRecordItem {
  id: string;
  timestamp: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cached_tokens: number;
  latency_ms: number;
  success: boolean;
  error_type: string | null;
  cost_estimate_usd: number | null;
}

export interface UsageHistoryResponse {
  page: number;
  page_size: number;
  total_records: number;
  total_pages: number;
  records: UsageRecordItem[];
}

export async function getAdminOverview(): Promise<UsageOverview> {
  const response = await apiClient.get<UsageOverview>('/api/admin/usage/overview', {
  });
  return response.data;
}

export async function getAdminCacheStats(): Promise<CacheStats> {
  const response = await apiClient.get<CacheStats>('/api/admin/usage/cache', {
  });
  return response.data;
}

export async function getAdminModelStats(): Promise<ModelUsageResponse> {
  const response = await apiClient.get<ModelUsageResponse>('/api/admin/usage/models', {
  });
  return response.data;
}

export interface UsageHistoryParams {
  page?: number;
  pageSize?: number;
  startDate?: string;
  endDate?: string;
  model?: string;
  status?: string;
}

export async function getAdminHistory(
  params: UsageHistoryParams = {}
): Promise<UsageHistoryResponse> {
  const queryParams: Record<string, any> = {};
  if (params.page) queryParams.page = params.page;
  if (params.pageSize) queryParams.page_size = params.pageSize;
  if (params.startDate) queryParams.start_date = params.startDate;
  if (params.endDate) queryParams.end_date = params.endDate;
  if (params.model) queryParams.model = params.model;
  if (params.status) queryParams.status = params.status;

  const response = await apiClient.get<UsageHistoryResponse>('/api/admin/usage/history', {
    params: queryParams,
  });
  return response.data;
}

