/**
 * Centralized API client for ResearchLens backend.
 * Uses axios with configurable base URL and typed response models.
 */

import axios from 'axios';

const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

export const apiClient = axios.create({
  baseURL: BASE_URL,
  headers: {
    'Accept': 'application/json',
  },
});

export interface SystemStatus {
  status: string;
  embedding_provider?: string;
  embedding_configured?: boolean;
  embedding_model?: string;
  embedding_rate_limit?: string;
  jina_configured?: boolean;
  jina_model?: string;
  voyage_configured: boolean;
  voyage_model: string;
  voyage_rate_limit: string;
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
  metadata: DocumentMetadata;
  element_count: number;
  page_count: number;
  table_count: number;
  figure_count: number;
  elements: DocumentElement[];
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
  chunk_id: string;
  text: string;
  score?: number;
  similarity_score?: number;
  raw_similarity?: number;
  cosine_similarity?: number;
  ranking_score?: number;
  rank?: number;
  page_no?: number;
  section_heading?: string;
  element_id?: string;
}

export interface SearchResponse {
  document_id: string;
  query: string;
  query_intent: string;
  total_results: number;
  results: RetrievedPassage[];
}

export interface GroundedCitation {
  citation_number: number;
  chunk_id: string;
  page_number?: number;
  section_heading?: string;
  text_snippet: string;
  cosine_similarity?: number;
  relevance_score?: number;
  is_valid: boolean;
  validation_notes?: string;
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
  precision_at_k: Record<string, number>;
  mrr: number;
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
export function createProgressEventSource(documentId: string): EventSource {
  return new EventSource(`${BASE_URL}/api/documents/${documentId}/progress`);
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
  return response.data;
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
  return response.data;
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
