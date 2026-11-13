import React, { useEffect, useState, useRef } from 'react';
import {
  CheckSquare,
  BarChart3,
  Download,
  Upload,
  Sparkles,
  AlertCircle,
  CheckCircle2,
} from 'lucide-react';
import {
  getEvaluationRuns,
  getEvaluationMetrics,
  updateRelevanceLabel,
  generateDraftDataset,
  downloadEvaluationCsv,
  importEvaluationCsv,
} from '../../api/client';
import type {
  EvaluationRun,
  EvaluationMetricsResponse,
  EvaluationRecord,
} from '../../api/client';

interface EvaluationViewProps {
  documentId: string;
  documentFilename: string;
}

export const EvaluationView: React.FC<EvaluationViewProps> = ({
  documentId,
  documentFilename,
}) => {
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [metrics, setMetrics] = useState<EvaluationMetricsResponse | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<string>('');
  const [isLoading, setIsLoading] = useState(true);
  const [isGeneratingDraft, setIsGeneratingDraft] = useState(false);
  const [notification, setNotification] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadData = async () => {
    try {
      const [runsResp, metricsResp] = await Promise.all([
        getEvaluationRuns(documentId),
        getEvaluationMetrics(),
      ]);
      setRuns(runsResp.runs || []);
      setMetrics(metricsResp);
      if (runsResp.runs && runsResp.runs.length > 0 && !selectedRunId) {
        setSelectedRunId(runsResp.runs[0].run_id);
      }
    } catch (err: any) {
      console.error('Failed to load evaluation data:', err);
      setError(err.response?.data?.detail || err.message || 'Failed to load evaluation dataset.');
    } finally {
      setIsLoading(false);
    }
  };

  useEffect(() => {
    loadData();
  }, [documentId]);

  const handleLabelChange = async (recordId: string, label: number | null) => {
    try {
      await updateRelevanceLabel(recordId, label);
      setRuns((prevRuns) =>
        prevRuns.map((r) => ({
          ...r,
          records: r.records.map((rec) =>
            rec.record_id === recordId ? { ...rec, relevance_label: label } : rec
          ),
        }))
      );
      const updatedMetrics = await getEvaluationMetrics();
      setMetrics(updatedMetrics);
    } catch (err: any) {
      console.error('Failed to update label:', err);
      setError('Failed to update relevance label.');
    }
  };

  const handleGenerateDraft = async () => {
    setIsGeneratingDraft(true);
    setNotification(null);
    setError(null);
    try {
      const res = await generateDraftDataset(documentId, 10);
      setNotification(
        `Generated ${res.created_count} new draft query case(s) from document sections (${res.skipped_count} skipped).`
      );
      await loadData();
    } catch (err: any) {
      console.error('Draft generation failed:', err);
      setError(err.response?.data?.detail || err.message || 'Failed to generate draft dataset.');
    } finally {
      setIsGeneratingDraft(false);
    }
  };

  const handleExportCsv = async () => {
    try {
      const csvData = await downloadEvaluationCsv();
      const blob = new Blob([csvData], { type: 'text/csv;charset=utf-8;' });
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.setAttribute('href', url);
      link.setAttribute('download', 'researchlens_evaluations.csv');
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
    } catch (err: any) {
      console.error('Export CSV failed:', err);
      setError('Failed to download evaluation CSV.');
    }
  };

  const handleImportCsv = async (event: React.ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (!file) return;

    try {
      const res = await importEvaluationCsv(file);
      setNotification(res.message);
      await loadData();
    } catch (err: any) {
      console.error('Import CSV failed:', err);
      setError(err.response?.data?.detail || err.message || 'Failed to import CSV.');
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const activeRun = runs.find((r) => r.run_id === selectedRunId) || runs[0];

  return (
    <div className="flex-1 min-h-0 h-full overflow-y-auto w-full">
      <div className="p-4 sm:p-6 max-w-5xl mx-auto space-y-6">
        {/* Title & Action Bar */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#EAE8E0] pb-4">
        <div>
          <h1 className="text-lg sm:text-xl font-bold text-[#252821] tracking-tight flex items-center gap-2">
            <CheckSquare className="w-5 h-5 text-[#626B45]" />
            Retrieval Evaluation & Benchmarking
          </h1>
          <p className="text-xs text-[#73766F] mt-0.5">
            Empirical relevance labeling and quantitative retrieval quality metrics (Precision@K, MRR).
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={handleGenerateDraft}
            disabled={isGeneratingDraft}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#626B45] hover:bg-[#505738] text-white text-xs font-semibold transition-all disabled:opacity-50 cursor-pointer shadow-2xs"
            title="Generate draft queries from section headers and text without external API cost"
          >
            <Sparkles className="w-3.5 h-3.5" />
            <span>{isGeneratingDraft ? 'Generating...' : 'Auto-Generate Draft'}</span>
          </button>

          <button
            onClick={handleExportCsv}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#FFFFFF] hover:bg-[#F5F4EE] text-[#252821] text-xs font-semibold transition-all border border-[#EAE8E0] cursor-pointer shadow-2xs"
            title="Download CSV dataset"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Export CSV</span>
          </button>

          <label className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#FFFFFF] hover:bg-[#F5F4EE] text-[#252821] text-xs font-semibold transition-all border border-[#EAE8E0] cursor-pointer shadow-2xs">
            <Upload className="w-3.5 h-3.5" />
            <span>Import CSV</span>
            <input
              ref={fileInputRef}
              type="file"
              accept=".csv"
              onChange={handleImportCsv}
              className="hidden"
            />
          </label>
        </div>
      </div>

      {/* Notifications */}
      {notification && (
        <div className="p-3 bg-[#F5F4EE] border border-[#EAE8E0] rounded-md text-[#252821] text-xs flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-[#626B45] shrink-0" />
          <span>{notification}</span>
        </div>
      )}

      {error && (
        <div className="p-3 bg-[#FEF2F2] border border-[#FCA5A5] rounded-md text-[#991B1B] text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 text-[#DC2626] shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Loading State */}
      {isLoading && (
        <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-2">
          <div className="w-6 h-6 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin mx-auto"></div>
          <div className="text-xs text-[#73766F]">Loading evaluation runs and benchmark metrics...</div>
        </div>
      )}

      {/* Metrics Cards */}
      {!isLoading && metrics && (
        <div className="space-y-3">
          <div className="flex items-center gap-2 text-xs font-bold text-[#73766F] uppercase tracking-wider font-mono">
            <BarChart3 className="w-4 h-4 text-[#626B45]" />
            <span>Benchmark Retrieval Metrics</span>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="bg-[#FFFFFF] border border-[#EAE8E0] p-3.5 rounded-lg shadow-2xs">
              <div className="text-[11px] text-[#73766F]">Total Runs / Queries</div>
              <div className="text-xl font-bold text-[#252821] font-mono mt-1">
                {metrics.total_runs}
              </div>
            </div>

            <div className="bg-[#FFFFFF] border border-[#EAE8E0] p-3.5 rounded-lg shadow-2xs">
              <div className="text-[11px] text-[#73766F]">Labeled Records</div>
              <div className="text-xl font-bold text-[#626B45] font-mono mt-1">
                {metrics.labeled_records} <span className="text-xs text-[#73766F] font-normal">/ {metrics.total_records}</span>
              </div>
            </div>

            <div className="bg-[#FFFFFF] border border-[#EAE8E0] p-3.5 rounded-lg shadow-2xs">
              <div className="text-[11px] text-[#73766F]">Precision @ 1 / 3 / 5</div>
              <div className="text-xs font-bold text-[#252821] font-mono mt-2 flex gap-2">
                <span>P@1: <span className="text-[#626B45]">{metrics.precision_at_k['P@1'] ?? 'Not judged'}</span></span>
                <span>P@3: <span className="text-[#626B45]">{metrics.precision_at_k['P@3'] ?? 'Not judged'}</span></span>
                <span>P@5: <span className="text-[#626B45]">{metrics.precision_at_k['P@5'] ?? 'Not judged'}</span></span>
              </div>
            </div>

            <div className="bg-[#FFFFFF] border border-[#EAE8E0] p-3.5 rounded-lg shadow-2xs">
              <div className="text-[11px] text-[#73766F]">Mean Reciprocal Rank</div>
              <div className="text-xl font-bold text-[#626B45] font-mono mt-1">
                {metrics.mrr?.toFixed(4) ?? 'Not fully judged'}
              </div>
              <p className="text-xs text-[#73766F]">Judged: {Math.round(metrics.judgment_coverage * 100)}%. Complete runs: {metrics.complete_runs}; incomplete: {metrics.incomplete_runs}. Metrics use fully judged returned candidates.</p>
            </div>
          </div>

          {/* Breakdown Pills */}
          <div className="flex flex-wrap items-center gap-2 text-xs font-mono bg-[#FFFFFF] p-2.5 rounded-md border border-[#EAE8E0]">
            <span className="text-[#73766F] text-[11px]">Breakdown:</span>
            <span className="px-2 py-0.5 rounded bg-[#F5F4EE] text-[#626B45] border border-[#EAE8E0] font-semibold">
              Direct Answer (2): {metrics.label_breakdown.directly_relevant_2}
            </span>
            <span className="px-2 py-0.5 rounded bg-[#F5F4EE] text-[#2563EB] border border-[#EAE8E0] font-semibold">
              Supporting (1): {metrics.label_breakdown.partially_relevant_1}
            </span>
            <span className="px-2 py-0.5 rounded bg-[#F5F4EE] text-[#DC2626] border border-[#EAE8E0] font-semibold">
              Irrelevant (0): {metrics.label_breakdown.irrelevant_0}
            </span>
            <span className="px-2 py-0.5 rounded bg-[#F5F4EE] text-[#73766F] border border-[#EAE8E0]">
              Unlabeled: {metrics.label_breakdown.unlabeled}
            </span>
          </div>
        </div>
      )}

      {/* Question Selector & Passage Labeling */}
      {!isLoading && runs.length === 0 ? (
        <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-2">
          <CheckSquare className="w-8 h-8 text-[#73766F]/50 mx-auto" />
          <div className="text-sm font-semibold text-[#252821]">No evaluation runs saved yet</div>
          <div className="text-xs text-[#73766F] max-w-md mx-auto">
            Click &quot;Auto-Generate Draft&quot; above to create candidate benchmark questions grounded in
            this paper, or ask questions in the Ask &amp; Answer view.
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {/* Active Question Dropdown */}
          <div className="bg-[#FFFFFF] border border-[#EAE8E0] p-4 rounded-lg space-y-2 shadow-2xs">
            <label className="text-xs font-bold text-[#252821] uppercase tracking-wider block font-mono">
              Active Evaluation Question ({runs.length} available):
            </label>
            <select
              value={activeRun?.run_id || ''}
              onChange={(e) => setSelectedRunId(e.target.value)}
              className="w-full bg-[#FDFCF8] border border-[#EAE8E0] rounded-md p-2 text-xs text-[#252821] focus:outline-none focus:border-[#626B45]"
            >
              {runs.map((r, idx) => {
                const labeledCount = r.records.filter((rec) => rec.relevance_label !== null).length;
                return (
                  <option key={r.run_id} value={r.run_id}>
                    #{idx + 1}: {r.query_text} [{labeledCount}/5 labeled] ({r.origin})
                  </option>
                );
              })}
            </select>
            {activeRun && (
              <div className="flex items-center gap-3 text-[11px] text-[#73766F] font-mono pt-1">
                <span>Origin: <span className="text-[#252821] font-semibold">{activeRun.origin}</span></span>
                <span>Intent: <span className="text-[#626B45] font-semibold">{activeRun.query_intent}</span></span>
                <span>Document: <span className="text-[#252821]">{activeRun.document_filename || documentFilename}</span></span>
              </div>
            )}
          </div>

          {/* Passages for Active Run */}
          {activeRun && (
            <div className="space-y-3">
              <div className="text-xs font-bold uppercase tracking-wider text-[#73766F] font-mono">
                Retrieved Passages &amp; Relevance Labels ({activeRun.records.length})
              </div>

              {activeRun.records.map((rec: EvaluationRecord, pIdx: number) => {
                const currentLabel = rec.relevance_label;
                return (
                  <div
                    key={rec.record_id || pIdx}
                    className="p-4 bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-3 shadow-2xs"
                  >
                    {/* Header */}
                    <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 text-xs font-mono">
                      <div className="flex items-center gap-2">
                        <span className="px-2 py-0.5 rounded bg-[#F5F4EE] text-[#626B45] font-semibold text-[11px] border border-[#EAE8E0]">
                          Rank #{rec.rank}
                        </span>
                        {rec.page_no && (
                          <span className="text-[#252821] text-[11px]">Page {rec.page_no}</span>
                        )}
                        {rec.section_heading && (
                          <span className="text-[#73766F] truncate max-w-xs text-[11px]">
                            • {rec.section_heading}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1.5 text-[11px] text-[#73766F]">
                        <span>Cosine:</span>
                        <span className="text-[#626B45] font-bold">
                          {(() => {
                            const val = rec.raw_similarity ?? rec.cosine_similarity;
                            return typeof val === 'number' && !isNaN(val) ? val.toFixed(4) : 'N/A';
                          })()}
                        </span>
                      </div>
                    </div>

                    {/* Passage text */}
                    <p className="text-xs text-[#252821] leading-relaxed font-sans whitespace-pre-wrap">
                      {rec.passage_text}
                    </p>

                    {/* Interactive Label Buttons */}
                    <div className="pt-2 border-t border-[#EAE8E0] flex flex-wrap items-center justify-between gap-2">
                      <span className="text-[11px] text-[#73766F] font-medium">Assign Ground Truth Relevance:</span>
                      <div className="flex items-center gap-1.5 text-xs">
                        <button
                          onClick={() => handleLabelChange(rec.record_id, 2)}
                          className={`px-2.5 py-1 rounded text-[11px] font-semibold transition-all border cursor-pointer ${
                            currentLabel === 2
                              ? 'bg-[#626B45] text-white border-[#626B45] shadow-2xs'
                              : 'bg-[#F5F4EE] text-[#252821] border-[#EAE8E0] hover:bg-[#EAE8E0]'
                          }`}
                        >
                          Direct Answer (2)
                        </button>
                        <button
                          onClick={() => handleLabelChange(rec.record_id, 1)}
                          className={`px-2.5 py-1 rounded text-[11px] font-semibold transition-all border cursor-pointer ${
                            currentLabel === 1
                              ? 'bg-[#2563EB] text-white border-[#2563EB] shadow-2xs'
                              : 'bg-[#F5F4EE] text-[#252821] border-[#EAE8E0] hover:bg-[#EAE8E0]'
                          }`}
                        >
                          Supporting (1)
                        </button>
                        <button
                          onClick={() => handleLabelChange(rec.record_id, 0)}
                          className={`px-2.5 py-1 rounded text-[11px] font-semibold transition-all border cursor-pointer ${
                            currentLabel === 0
                              ? 'bg-[#DC2626] text-white border-[#DC2626] shadow-2xs'
                              : 'bg-[#F5F4EE] text-[#252821] border-[#EAE8E0] hover:bg-[#EAE8E0]'
                          }`}
                        >
                          Irrelevant (0)
                        </button>
                        {currentLabel !== null && (
                          <button
                            onClick={() => handleLabelChange(rec.record_id, null)}
                            className="px-2 py-1 rounded text-[10px] text-[#73766F] hover:text-[#252821] underline cursor-pointer"
                          >
                            Clear
                          </button>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}
      </div>
    </div>
  );
};
