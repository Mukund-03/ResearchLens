import React, { useEffect, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { AlertCircle, FileUp } from 'lucide-react';
import { getDocumentDetail, getSystemStatus } from '../api/client';
import type { DocumentDetail, SystemStatus } from '../api/client';
import { WorkspaceSidebar } from '../components/workspace/WorkspaceSidebar';
import type { WorkspaceTab } from '../components/workspace/WorkspaceSidebar';
import { AskAnswerView } from '../components/workspace/AskAnswerView';
import { StructuredReaderView } from '../components/workspace/StructuredReaderView';
import { OutlineView } from '../components/workspace/OutlineView';
import { TablesView } from '../components/workspace/TablesView';
import { FiguresView } from '../components/workspace/FiguresView';
import { EvaluationView } from '../components/workspace/EvaluationView';
import { ExportView } from '../components/workspace/ExportView';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { useAuth } from '../auth/AuthProvider';
import { prefetchDocumentAssets } from '../cache/documentCache';

// Module-level document cache to avoid losing document state and showing loading spinners
// during tab switches, background re-validations, or route revisits.
const documentCache = new Map<string, DocumentDetail>();

export const WorkspacePage: React.FC = () => {
  const { account } = useAuth();
  const userId = account?.user_id;
  const { documentId } = useParams<{ documentId: string }>();
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('ask');
  const [doc, setDoc] = useState<DocumentDetail | null>(() => (documentId ? documentCache.get(`${userId}:${documentId}`) ?? null : null));
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(() => (documentId ? !documentCache.has(`${userId}:${documentId}`) : true));
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!documentId || !userId) return;

    let isMounted = true;
    const cached = documentCache.get(`${userId}:${documentId}`);
    if (cached) {
      setDoc(cached);
      setIsLoading(false);
    } else {
      setDoc(null);
      setIsLoading(true);
    }
    setError(null);

    Promise.all([
      getDocumentDetail(documentId),
      getSystemStatus().catch(() => null),
    ])
      .then(([docResp, statusResp]) => {
        if (isMounted) {
          documentCache.set(`${userId}:${documentId}`, docResp);
          setDoc(docResp);
          if (statusResp) setSystemStatus(statusResp);
          setIsLoading(false);
          // Prefetch document assets (figures, tables, outline) in background once ready
          if (userId) {
            prefetchDocumentAssets(userId, documentId, docResp.active_revision_id || 'active');
          }
        }
      })
      .catch((err) => {
        if (isMounted) {
          console.error('Failed to load document workspace:', err);
          // Only show fatal error page if we don't already have cached doc
          if (!cached) {
            setError(
              err.response?.data?.detail ||
                err.message ||
                `Could not load document with ID '${documentId}'.`
            );
          }
          setIsLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [documentId, userId]);

  const handleNavigateToSection = (elementId: string) => {
    setActiveTab('reader');
    setTimeout(() => {
      try {
        const el = document.getElementById(elementId);
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'start' });
          el.classList.add('bg-[#E9DFC0]/40', 'transition-all');
          setTimeout(() => {
            try {
              el.classList.remove('bg-[#E9DFC0]/40');
            } catch {
              // ignore
            }
          }, 2000);
        }
      } catch {
        // ignore navigation scroll errors
      }
    }, 150);
  };

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#FDFCF8] text-[#252821] flex items-center justify-center">
        <div className="flex flex-col items-center gap-3 text-center">
          <div className="w-8 h-8 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin"></div>
          <div className="space-y-1">
            <h2 className="text-sm font-semibold text-[#252821]">Loading Research Workspace</h2>
            <p className="text-xs text-[#73766F] font-mono">Document ID: {documentId}</p>
          </div>
        </div>
      </div>
    );
  }

  if (error || !doc) {
    return (
      <div className="min-h-screen bg-[#FDFCF8] text-[#252821] flex items-center justify-center p-6">
        <div className="max-w-md w-full bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg p-6 text-center space-y-4 shadow-sm">
          <div className="w-10 h-10 rounded-full bg-[#FEF2F2] border border-[#FCA5A5] flex items-center justify-center text-[#DC2626] mx-auto">
            <AlertCircle className="w-5 h-5" />
          </div>
          <div className="space-y-1.5">
            <h2 className="text-sm font-bold text-[#252821]">Document Not Found or Inaccessible</h2>
            <p className="text-xs text-[#73766F] leading-relaxed">
              {error || `Document with identifier '${documentId}' could not be located on the server.`}
            </p>
          </div>
          <div className="pt-2">
            <Link
              to="/"
              className="inline-flex items-center gap-2 px-3.5 py-1.5 rounded-md bg-[#626B45] hover:bg-[#505738] text-white text-xs font-semibold shadow-2xs transition-all"
            >
              <FileUp className="w-3.5 h-3.5" />
              <span>Analyze Another Paper</span>
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-screen bg-[#FDFCF8] text-[#252821] overflow-hidden font-sans">
      {/* Persistent Left Sidebar */}
      <WorkspaceSidebar
        activeTab={activeTab}
        onTabChange={setActiveTab}
        doc={doc}
        systemStatus={systemStatus}
      />

      {/* Main Active Tab Content Area */}
      <main className="flex-1 flex flex-col h-screen overflow-hidden bg-[#FDFCF8]">
        {/* Top Mini Header */}
        <header className="h-12 border-b border-[#EAE8E0] bg-[#FFFFFF] px-6 flex items-center justify-between shrink-0">
          <div className="flex items-center gap-2 text-xs text-[#73766F] min-w-0">
            <span className="font-semibold text-[#252821] truncate max-w-md" title={doc.metadata.title || doc.metadata.filename}>
              {doc.metadata.title || doc.metadata.filename}
            </span>
            {doc.metadata.title && doc.metadata.title !== doc.metadata.filename && (
              <span className="text-[#73766F] text-[11px] font-mono truncate hidden md:inline" title={doc.metadata.filename}>
                ({doc.metadata.filename})
              </span>
            )}
          </div>

          <div className="flex items-center gap-2 text-xs">
            <span className="px-2.5 py-0.5 rounded-md bg-[#F5F4EE] text-[#626B45] border border-[#EAE8E0] text-[11px] font-mono font-medium">
              {activeTab === 'ask'
                ? 'Ask & Answer'
                : activeTab === 'reader'
                ? 'Structured Reader'
                : activeTab === 'outline'
                ? 'Paper Outline'
                : activeTab === 'tables'
                ? 'Extracted Tables'
                : activeTab === 'figures'
                ? 'Extracted Figures'
                : activeTab === 'evaluation'
                ? 'Retrieval Evaluation'
                : 'Document Export'}
            </span>
          </div>
        </header>

        {/* Tab View Container */}
        <div className="flex-1 min-h-0 overflow-hidden flex flex-col">
          <ErrorBoundary key={activeTab} fallbackTitle={`Failed to display ${activeTab} section`}>
            {activeTab === 'ask' && (
              <AskAnswerView
                documentId={doc.document_id}
                documentFilename={doc.metadata.filename}
                systemStatus={systemStatus}
                revisionId={doc.active_revision_id || 'active'}
              />
            )}

            {activeTab === 'reader' && <StructuredReaderView doc={doc} />}

            {activeTab === 'outline' && (
              <OutlineView
                documentId={doc.document_id}
                onNavigateToSection={handleNavigateToSection}
              />
            )}

            {activeTab === 'tables' && (
              <TablesView documentId={doc.document_id} />
            )}

            {activeTab === 'figures' && (
              <FiguresView
                key={`${userId}:${doc.document_id}:${doc.active_revision_id}`}
                documentId={doc.document_id}
                revisionId={doc.active_revision_id || 'active'}
                onNavigateToSection={handleNavigateToSection}
              />
            )}

            {activeTab === 'evaluation' && (
              <EvaluationView
                documentId={doc.document_id}
                documentFilename={doc.metadata.filename}
              />
            )}

            {activeTab === 'export' && (
              <ExportView
                documentId={doc.document_id}
                documentFilename={doc.metadata.filename}
              />
            )}
          </ErrorBoundary>
        </div>
      </main>
    </div>
  );
};
