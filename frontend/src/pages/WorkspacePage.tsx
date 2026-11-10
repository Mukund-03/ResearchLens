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
import { TablesFiguresView } from '../components/workspace/TablesFiguresView';
import { EvaluationView } from '../components/workspace/EvaluationView';
import { ExportView } from '../components/workspace/ExportView';

export const WorkspacePage: React.FC = () => {
  const { documentId } = useParams<{ documentId: string }>();
  const [activeTab, setActiveTab] = useState<WorkspaceTab>('ask');
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [systemStatus, setSystemStatus] = useState<SystemStatus | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!documentId) return;

    let isMounted = true;
    setDoc(null); setSystemStatus(null); setActiveTab('ask');
    setIsLoading(true);
    setError(null);

    Promise.all([
      getDocumentDetail(documentId),
      getSystemStatus().catch(() => null),
    ])
      .then(([docResp, statusResp]) => {
        if (isMounted) {
          setDoc(docResp);
          if (statusResp) setSystemStatus(statusResp);
          setIsLoading(false);
        }
      })
      .catch((err) => {
        if (isMounted) {
          console.error('Failed to load document workspace:', err);
          setError(
            err.response?.data?.detail ||
              err.message ||
              `Could not load document with ID '${documentId}'.`
          );
          setIsLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [documentId]);

  const handleNavigateToSection = (elementId: string) => {
    setActiveTab('reader');
    setTimeout(() => {
      const el = document.getElementById(elementId);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'start' });
        el.classList.add('bg-[#E9DFC0]/40', 'transition-all');
        setTimeout(() => {
          el.classList.remove('bg-[#E9DFC0]/40');
        }, 2000);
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
          <div className="flex items-center gap-2 text-xs text-[#73766F] truncate">
            <span className="font-semibold text-[#252821] truncate max-w-sm" title={doc.metadata.filename}>
              {doc.metadata.filename}
            </span>
            <span className="text-[#73766F] font-mono text-[10px] hidden sm:inline">({doc.document_id})</span>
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
          {activeTab === 'ask' && (
            <AskAnswerView
              documentId={doc.document_id}
              documentFilename={doc.metadata.filename}
              systemStatus={systemStatus}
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
            <TablesFiguresView documentId={doc.document_id} defaultSubTab="tables" />
          )}

          {activeTab === 'figures' && (
            <TablesFiguresView documentId={doc.document_id} defaultSubTab="figures" />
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
        </div>
      </main>
    </div>
  );
};
