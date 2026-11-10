import React, { useEffect, useState } from 'react';
import { 
  CheckCircle2, 
  CircleDashed, 
  AlertTriangle, 
  FileSearch, 
  RotateCcw, 
  ArrowRight,
  Shield,
  Binary,
  Layers,
  Database
} from 'lucide-react';
import type { ProgressSource } from '../api/client';
import { createProgressEventSource, getDocumentStatus } from '../api/client';
import type { ProgressStatus } from '../api/client';

interface ProcessingModalProps {
  documentId: string;
  filename: string;
  onComplete: (documentId: string) => void;
  onRetry: () => void;
  onCancel: () => void;
}

const STAGES = [
  { id: 1, name: 'Validate & Hash', desc: 'SHA-256 integrity and PDF header check', icon: Shield },
  { id: 2, name: 'Docling Layout Analysis', desc: 'Two-column detection, tables, formulas & figures', icon: FileSearch },
  { id: 3, name: 'Structure Normalization', desc: 'Canonical reading order & element classification', icon: Layers },
  { id: 4, name: 'Semantic Chunking', desc: 'Section-aware passage segmentation', icon: Binary },
  { id: 5, name: 'Vector Indexing', desc: 'Jina AI embedding & local cache persistence', icon: Database },
];

export const ProcessingModal: React.FC<ProcessingModalProps> = ({
  documentId,
  filename,
  onComplete,
  onRetry,
  onCancel,
}) => {
  const [taskStatus, setTaskStatus] = useState<ProgressStatus>({
    task_id: '',
    document_id: documentId,
    stage: 1,
    total_stages: 5,
    stage_name: 'Validate & Hash',
    progress: 0.05,
    status: 'processing',
    error: null,
    details: 'Connecting to processing pipeline...',
  });

  useEffect(() => {
    let alive = true;
    let completionTimer: ReturnType<typeof setTimeout> | null = null;
    let eventSource: ProgressSource | null = null;
    let pollInterval: ReturnType<typeof setInterval> | null = null;

    try {
      eventSource = createProgressEventSource(documentId);

      eventSource.onmessage = (event) => {
        try {
          const data: ProgressStatus = JSON.parse(event.data);
          if (!alive || data.document_id !== documentId) return;
          setTaskStatus(data);

          if (data.status === 'ready') {
            eventSource?.close();
            completionTimer = setTimeout(() => { if (alive) onComplete(documentId); }, 600);
          } else if (data.status === 'error') {
            eventSource?.close();
          }
        } catch {
          // ignore parsing error
        }
      };

      eventSource.onerror = () => {
        if (eventSource) {
          eventSource.close();
          eventSource = null;
        }

        if (!pollInterval) {
          pollInterval = setInterval(async () => {
            try {
              const data = await getDocumentStatus(documentId);
              if (!alive || data.document_id !== documentId) return;
          setTaskStatus(data);
              if (data.status === 'ready') {
                if (pollInterval) clearInterval(pollInterval);
                completionTimer = setTimeout(() => { if (alive) onComplete(documentId); }, 600);
              } else if (data.status === 'error') {
                if (pollInterval) clearInterval(pollInterval);
              }
            } catch {
              // keep polling
            }
          }, 1500);
        }
      };
    } catch {
      pollInterval = setInterval(async () => {
        try {
          const data = await getDocumentStatus(documentId);
          if (!alive || data.document_id !== documentId) return;
          setTaskStatus(data);
          if (data.status === 'ready') {
            if (pollInterval) clearInterval(pollInterval);
            completionTimer = setTimeout(() => { if (alive) onComplete(documentId); }, 600);
          } else if (data.status === 'error') {
            if (pollInterval) clearInterval(pollInterval);
          }
        } catch {
          // ignore
        }
      }, 1500);
    }

    return () => {
      alive = false;
      if (completionTimer) clearTimeout(completionTimer);
      if (eventSource) eventSource.close();
      if (pollInterval) clearInterval(pollInterval);
    };
  }, [documentId, onComplete]);

  const percent = Math.min(100, Math.max(5, Math.round(taskStatus.progress * 100)));

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#252821]/40 backdrop-blur-xs">
      <div className="relative w-full max-w-lg rounded-lg border border-[#EAE8E0] bg-[#FFFFFF] p-6 sm:p-8 shadow-xl overflow-hidden">
        {/* Header */}
        <div className="text-center space-y-1.5 mb-6">
          <div className="inline-flex items-center gap-1.5 rounded-full bg-[#F5F4EE] px-3 py-1 text-[11px] font-medium text-[#626B45] border border-[#EAE8E0]">
            <Layers className="h-3.5 w-3.5" />
            <span>Document Pipeline</span>
          </div>

          <h2 className="text-xl font-bold text-[#252821] tracking-tight">
            {taskStatus.status === 'ready'
              ? 'Analysis Complete'
              : taskStatus.status === 'error'
              ? 'Processing Interrupted'
              : 'Analyzing Research Paper'}
          </h2>

          <p className="text-xs text-[#73766F] truncate max-w-sm mx-auto font-mono">
            {filename}
          </p>
        </div>

        {/* Progress Bar & Stage Indicator */}
        <div className="space-y-2 mb-6">
          <div className="flex justify-between items-center text-xs font-medium">
            <span className="text-[#626B45] font-semibold">{taskStatus.stage_name}</span>
            <span className="text-[#73766F] font-mono">{percent}%</span>
          </div>

          <div className="h-2 w-full overflow-hidden rounded-full bg-[#EAE8E0]">
            <div
              className={`h-full transition-all duration-500 ease-out ${
                taskStatus.status === 'error'
                  ? 'bg-[#DC2626]'
                  : 'bg-[#626B45]'
              }`}
              style={{ width: `${percent}%` }}
            />
          </div>

          {taskStatus.details && (
            <p className="text-[11px] text-[#73766F] italic text-center font-mono">
              {taskStatus.details}
            </p>
          )}
        </div>

        {/* Stage List */}
        <div className="space-y-2.5 mb-6 rounded-md bg-[#F5F4EE] p-3.5 border border-[#EAE8E0]">
          {STAGES.map((s) => {
            const isCompleted = taskStatus.stage > s.id || taskStatus.status === 'ready';
            const isCurrent = taskStatus.stage === s.id && taskStatus.status === 'processing';
            const isFailed = taskStatus.stage === s.id && taskStatus.status === 'error';

            return (
              <div
                key={s.id}
                className={`flex items-start gap-3 rounded p-1.5 transition-colors ${
                  isCurrent ? 'bg-[#FFFFFF] border border-[#EAE8E0]' : ''
                }`}
              >
                <div className="mt-0.5 shrink-0">
                  {isCompleted ? (
                    <CheckCircle2 className="h-4 w-4 text-[#626B45]" />
                  ) : isFailed ? (
                    <AlertTriangle className="h-4 w-4 text-[#DC2626]" />
                  ) : isCurrent ? (
                    <CircleDashed className="h-4 w-4 animate-spin text-[#626B45]" />
                  ) : (
                    <div className="h-4 w-4 rounded-full border border-[#D8D5CB] bg-[#FFFFFF]" />
                  )}
                </div>

                <div className="flex-1 min-w-0">
                  <p
                    className={`text-xs font-semibold ${
                      isCompleted
                        ? 'text-[#252821]'
                        : isCurrent
                        ? 'text-[#626B45]'
                        : isFailed
                        ? 'text-[#DC2626]'
                        : 'text-[#73766F]'
                    }`}
                  >
                    {s.name}
                  </p>
                  <p className="text-[11px] text-[#73766F] truncate">{s.desc}</p>
                </div>
              </div>
            );
          })}
        </div>

        {/* Actions */}
        {taskStatus.status === 'error' ? (
          <div className="space-y-3">
            <div className="rounded bg-[#FEF2F2] p-3 border border-[#FCA5A5] text-xs text-[#991B1B]">
              <p className="font-semibold mb-1">Pipeline Error Details:</p>
              <p className="font-mono break-words">{taskStatus.error || 'Unknown error occurred during processing.'}</p>
            </div>

            <div className="flex gap-3">
              <button
                type="button"
                onClick={onCancel}
                className="flex-1 rounded-md border border-[#EAE8E0] bg-[#FFFFFF] px-4 py-2 text-xs font-medium text-[#252821] hover:bg-[#F5F4EE] transition-colors"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={onRetry}
                className="flex-1 flex items-center justify-center gap-1.5 rounded-md bg-[#626B45] px-4 py-2 text-xs font-semibold text-white hover:bg-[#505738] transition-colors"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                <span>Retry Analysis</span>
              </button>
            </div>
          </div>
        ) : taskStatus.status === 'ready' ? (
          <button
            type="button"
            onClick={() => onComplete(documentId)}
            className="flex w-full items-center justify-center gap-2 rounded-md bg-[#626B45] py-2.5 text-xs font-semibold text-white hover:bg-[#505738] transition-all cursor-pointer shadow-xs"
          >
            <span>Open Document Workspace</span>
            <ArrowRight className="h-4 w-4" />
          </button>
        ) : (
          <p className="text-center text-[11px] text-[#73766F]">
            Extracting layout, structured tables, and generating Jina AI vector embeddings...
          </p>
        )}
      </div>
    </div>
  );
};
