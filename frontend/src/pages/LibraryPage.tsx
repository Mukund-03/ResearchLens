import { useCallback, useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  FileText,
  FileUp,
  RefreshCw,
  Trash2,
  CheckCircle2,
  AlertCircle,
  Clock,
  Layers,
  ArrowRight,
} from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { getLibraryDocuments, deleteDocument, retryDocument } from '../api/client';
import type { LibraryDocument } from '../api/client';
import { invalidateDocumentCache } from '../cache/documentCache';
import { useAuth } from '../auth/AuthProvider';

export function LibraryPage() {
  const { account } = useAuth();
  const userId = account?.user_id;
  const [documents, setDocuments] = useState<LibraryDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionSuccess, setActionSuccess] = useState<string | null>(null);
  const [actionInProgress, setActionInProgress] = useState<Record<string, string>>({});

  const isMountedRef = useRef(true);

  const load = useCallback(async (isPolling = false): Promise<LibraryDocument[]> => {
    if (!isPolling) setLoading(true);
    try {
      const docs = await getLibraryDocuments();
      if (isMountedRef.current) {
        setDocuments(docs);
        setError(null);
      }
      return docs;
    } catch (e: unknown) {
      if (isMountedRef.current) {
        setError(e instanceof Error ? e.message : 'Library unavailable');
      }
      return [];
    } finally {
      if (isMountedRef.current && !isPolling) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    isMountedRef.current = true;
    let timerId: ReturnType<typeof setTimeout> | null = null;

    const poll = async () => {
      const docs = await load(true);
      if (!isMountedRef.current) return;

      // Check if any document is in a non-terminal state
      const hasActive = docs.some(
        (d) =>
          d.ingestion_status === 'pending_upload' ||
          d.ingestion_status === 'queued' ||
          d.ingestion_status === 'processing' ||
          d.ingestion_status === 'deleting'
      );

      // Only continue polling if there are non-terminal jobs; otherwise stop polling
      if (hasActive) {
        timerId = setTimeout(poll, 3000);
      }
    };

    // Initial load
    void load(false).then((docs) => {
      if (!isMountedRef.current) return;
      const hasActive = docs.some(
        (d) =>
          d.ingestion_status === 'pending_upload' ||
          d.ingestion_status === 'queued' ||
          d.ingestion_status === 'processing' ||
          d.ingestion_status === 'deleting'
      );
      if (hasActive) {
        timerId = setTimeout(poll, 3000);
      }
    });

    return () => {
      isMountedRef.current = false;
      if (timerId) clearTimeout(timerId);
    };
  }, [load]);

  const handleDelete = async (docId: string, filename: string) => {
    if (!window.confirm(`Delete "${filename}" and its extracted content? This action cannot be undone.`)) {
      return;
    }
    setActionInProgress((prev) => ({ ...prev, [docId]: 'deleting' }));
    setActionError(null);
    setActionSuccess(null);
    try {
      await deleteDocument(docId);
      // Immediately remove from local Library list
      setDocuments((prev) => prev.filter((d) => d.id !== docId));
      if (userId) {
        invalidateDocumentCache(userId, docId);
      }
      setActionSuccess(`"${filename}" has been deleted from your library.`);
      setTimeout(() => {
        setActionSuccess((curr) => (curr?.includes(filename) ? null : curr));
      }, 4000);
      void load(true);
    } catch (e: unknown) {
      setActionError(e instanceof Error ? e.message : 'Deletion failed');
    } finally {
      setActionInProgress((prev) => {
        const next = { ...prev };
        delete next[docId];
        return next;
      });
    }
  };

  const handleRetry = async (docId: string) => {
    setActionInProgress((prev) => ({ ...prev, [docId]: 'retrying' }));
    setActionError(null);
    try {
      await retryDocument(docId);
      await load(true);
    } catch (e: unknown) {
      setActionError(e instanceof Error ? e.message : 'Retry failed');
    } finally {
      setActionInProgress((prev) => {
        const next = { ...prev };
        delete next[docId];
        return next;
      });
    }
  };

  const renderStatusBadge = (doc: LibraryDocument) => {
    const status = doc.ingestion_status;
    switch (status) {
      case 'ready':
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-[#E9DFC0]/60 text-[#41472D] border border-[#626B45]/20 font-mono">
            <CheckCircle2 className="w-3.5 h-3.5 text-[#626B45]" />
            Ready
          </span>
        );
      case 'failed':
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold bg-[#FEE2E2] text-[#991B1B] border border-[#FCA5A5] font-mono">
            <AlertCircle className="w-3.5 h-3.5 text-[#DC2626]" />
            Failed
          </span>
        );
      case 'queued':
      case 'pending_upload':
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-[#F5F4EE] text-[#73766F] border border-[#EAE8E0] font-mono">
            <Clock className="w-3.5 h-3.5 text-[#73766F]" />
            Queued
          </span>
        );
      case 'processing': {
        const stageName = doc.progress_stage_name || 'Processing';
        const percent = doc.progress_value ? Math.round(doc.progress_value * 100) : null;
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-[#E9DFC0]/40 text-[#41472D] border border-[#626B45]/30 font-mono">
            <div className="w-2.5 h-2.5 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin shrink-0"></div>
            <span>{stageName}</span>
            {percent !== null && <span className="text-[10px] text-[#626B45] font-bold">{percent}%</span>}
          </span>
        );
      }
      case 'deleting':
        return (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-[#F5F4EE] text-[#73766F] border border-[#EAE8E0] font-mono">
            Deleting...
          </span>
        );
      default:
        return (
          <span className="inline-flex items-center px-2 py-0.5 rounded text-xs font-medium bg-[#F5F4EE] text-[#73766F] font-mono">
            {status}
          </span>
        );
    }
  };

  return (
    <div className="min-h-screen bg-[#FDFCF8] text-[#252821] flex flex-col font-sans">
      <Navbar />

      <main className="flex-1 max-w-6xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        {/* Header Section */}
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-[#EAE8E0] pb-6">
          <div className="space-y-1">
            <div className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-md bg-[#626B45] flex items-center justify-center text-white shadow-2xs">
                <Layers className="w-4 h-4 text-[#FDFCF8]" />
              </div>
              <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-[#252821]">
                Your Research Library
              </h1>
            </div>
            <p className="text-xs sm:text-sm text-[#73766F]">
              Manage ingested scientific papers, track real-time layout analysis, and open structured workspaces.
            </p>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => void load(false)}
              className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium text-[#73766F] hover:text-[#252821] bg-[#FFFFFF] hover:bg-[#F5F4EE] rounded-md border border-[#EAE8E0] transition-colors shadow-2xs cursor-pointer"
              title="Refresh library"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span className="hidden sm:inline">Refresh</span>
            </button>
            <Link
              to="/"
              className="inline-flex items-center gap-2 px-3.5 py-2 text-xs font-semibold text-white bg-[#626B45] hover:bg-[#41472D] rounded-md transition-colors shadow-2xs group"
            >
              <FileUp className="w-3.5 h-3.5 group-hover:-translate-y-0.5 transition-transform" />
              <span>Upload New Paper</span>
            </Link>
          </div>
        </div>

        {/* Action Success Alert */}
        {actionSuccess && (
          <div className="p-3 bg-[#F0FDF4] text-[#166534] border border-[#BBF7D0] rounded-md text-xs flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-[#16A34A] shrink-0" />
            <span>{actionSuccess}</span>
          </div>
        )}

        {/* Action Error Alert */}
        {actionError && (
          <div className="p-3 bg-red-50 text-red-800 border border-red-200 rounded-md text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-red-600 shrink-0" />
            <span>{actionError}</span>
          </div>
        )}

        {/* Global Error Alert */}
        {error && (
          <div className="p-4 bg-red-50 text-red-800 border border-red-200 rounded-md text-sm flex items-center gap-3">
            <AlertCircle className="w-5 h-5 text-red-600 shrink-0" />
            <div className="space-y-1">
              <div className="font-semibold">Unable to load library</div>
              <p className="text-xs">{error}</p>
            </div>
          </div>
        )}

        {/* Document List */}
        {loading && documents.length === 0 ? (
          <div className="py-16 text-center space-y-3">
            <div className="w-8 h-8 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin mx-auto"></div>
            <p className="text-xs text-[#73766F] font-mono">Loading library papers…</p>
          </div>
        ) : documents.length === 0 ? (
          <div className="py-16 px-6 text-center bg-[#FFFFFF] rounded-xl border border-[#EAE8E0] shadow-xs space-y-4 max-w-md mx-auto">
            <div className="w-12 h-12 rounded-full bg-[#F5F4EE] flex items-center justify-center mx-auto text-[#626B45]">
              <FileText className="w-6 h-6" />
            </div>
            <div className="space-y-1">
              <h3 className="text-sm font-semibold text-[#252821]">Your library is empty</h3>
              <p className="text-xs text-[#73766F] leading-relaxed">
                Upload your first scientific PDF to parse structured elements, extract tables & figures, and generate dense vector embeddings.
              </p>
            </div>
            <Link
              to="/"
              className="inline-flex items-center gap-2 px-4 py-2 text-xs font-semibold text-white bg-[#626B45] hover:bg-[#41472D] rounded-md transition-colors shadow-2xs"
            >
              <FileUp className="w-4 h-4" />
              <span>Upload your first paper</span>
            </Link>
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3.5">
            {documents.map((d) => {
              const isDeleting = actionInProgress[d.id] === 'deleting';
              const isRetrying = actionInProgress[d.id] === 'retrying';
              const isReady = d.ingestion_status === 'ready';
              const isFailed = d.ingestion_status === 'failed';
              const isProcessing =
                d.ingestion_status === 'processing' ||
                d.ingestion_status === 'queued' ||
                d.ingestion_status === 'pending_upload';

              return (
                <div
                  key={d.id}
                  className="bg-[#FFFFFF] border border-[#EAE8E0] hover:border-[#626B45]/40 rounded-lg p-4 sm:p-5 transition-all shadow-2xs hover:shadow-xs flex flex-col sm:flex-row sm:items-center justify-between gap-4"
                >
                  {/* Left: Document Info */}
                  <div className="space-y-1.5 min-w-0 flex-1">
                    <div className="flex items-start sm:items-center gap-2.5">
                      <FileText className="w-4 h-4 text-[#626B45] shrink-0 mt-0.5 sm:mt-0" />
                      <h2
                        className="text-sm font-semibold text-[#252821] truncate max-w-xl"
                        title={d.original_filename}
                      >
                        {d.original_filename}
                      </h2>
                    </div>

                    <div className="flex flex-wrap items-center gap-3 text-xs text-[#73766F]">
                      <span className="font-mono text-[11px]">
                        ID: <span className="text-[#252821]">{d.id.slice(0, 8)}…</span>
                      </span>
                      <span>•</span>
                      <span className="text-[11px]">
                        Uploaded {new Date(d.created_at).toLocaleDateString(undefined, {
                          month: 'short',
                          day: 'numeric',
                          year: 'numeric',
                        })}
                      </span>
                    </div>

                    {/* Processing Details / Error Message */}
                    {isProcessing && d.progress_stage_name && (
                      <div className="pt-1 text-xs text-[#626B45] flex items-center gap-2 font-mono">
                        <span className="w-1.5 h-1.5 rounded-full bg-[#626B45] animate-ping"></span>
                        <span>Stage: {d.progress_stage_name}</span>
                      </div>
                    )}
                    {isFailed && d.last_error && (
                      <p className="pt-1 text-xs text-red-600 leading-snug line-clamp-2">
                        {d.last_error}
                      </p>
                    )}
                  </div>

                  {/* Right: Status Badge & Actions */}
                  <div className="flex items-center justify-between sm:justify-end gap-3 shrink-0 pt-2 sm:pt-0 border-t sm:border-t-0 border-[#EAE8E0]">
                    {renderStatusBadge(d)}

                    <div className="flex items-center gap-2">
                      {isReady && (
                        <Link
                          to={`/workspace/${d.id}`}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-md bg-[#626B45] text-white hover:bg-[#41472D] transition-colors shadow-2xs"
                        >
                          <span>Open Workspace</span>
                          <ArrowRight className="w-3.5 h-3.5" />
                        </Link>
                      )}

                      {isFailed && (
                        <button
                          onClick={() => void handleRetry(d.id)}
                          disabled={isRetrying}
                          className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold rounded-md bg-[#F5F4EE] hover:bg-[#EAE8E0] text-[#252821] border border-[#EAE8E0] transition-colors shadow-2xs cursor-pointer disabled:opacity-50"
                        >
                          <RefreshCw className={`w-3.5 h-3.5 ${isRetrying ? 'animate-spin' : ''}`} />
                          <span>{isRetrying ? 'Retrying…' : 'Retry analysis'}</span>
                        </button>
                      )}

                      <button
                        onClick={() => void handleDelete(d.id, d.original_filename)}
                        disabled={isDeleting}
                        className="p-1.5 rounded text-[#73766F] hover:text-red-700 hover:bg-red-50 border border-transparent hover:border-red-200 transition-colors cursor-pointer disabled:opacity-50"
                        title="Delete paper"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </main>
    </div>
  );
}
export default LibraryPage;
