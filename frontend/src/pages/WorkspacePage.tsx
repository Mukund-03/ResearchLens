import { useCallback, useEffect, useState } from 'react';
import { useParams, Link, useNavigate, useSearchParams } from 'react-router-dom';
import { AlertCircle, Menu } from 'lucide-react';
import { getDocumentDetail, getDocumentStatus, getLibraryDocuments } from '../api/client';
import type { DocumentDetail } from '../api/client';
import { WorkspaceSidebar, workspaceTabs } from '../components/workspace/WorkspaceSidebar';
import type { WorkspaceTab } from '../components/workspace/WorkspaceSidebar';
import { AskAnswerView } from '../components/workspace/AskAnswerView';
import { StructuredReaderView } from '../components/workspace/StructuredReaderView';
import { OutlineView } from '../components/workspace/OutlineView';
import { TablesView } from '../components/workspace/TablesView';
import { FiguresView } from '../components/workspace/FiguresView';
import { ExportView } from '../components/workspace/ExportView';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { ProcessingModal } from '../components/ProcessingModal';
import { useAuth } from '../auth/AuthProvider';
import { prefetchDocumentAssets } from '../cache/documentCache';
import { userError } from '../api/errors';
import { useDialog } from '../components/useDialog';
const documentCache = new Map<string, DocumentDetail>();
function MobileNavigation(props: React.ComponentProps<typeof WorkspaceSidebar> & { onClose: () => void }) {
  const dialog = useDialog(props.onClose);
  return <div className="fixed inset-0 z-50 bg-academic-primary/40 lg:hidden" onClick={props.onClose}><section ref={dialog} role="dialog" aria-modal="true" aria-label="Document navigation" className="h-full w-64" onClick={event => event.stopPropagation()}><WorkspaceSidebar {...props}/></section></div>;
}
export function WorkspacePage() {
  const { account } = useAuth(); const userId = account?.user_id;
  const { documentId } = useParams(); const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const requested = params.get('view') || params.get('tab') || 'ask';
  const activeTab: WorkspaceTab = workspaceTabs.some(tab => tab.id === requested) ? requested as WorkspaceTab : 'ask';
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [pending, setPending] = useState(false); const [filename, setFilename] = useState('Your research paper');
  const [loading, setLoading] = useState(true); const [error, setError] = useState('');
  const [drawer, setDrawer] = useState(false); const [revision, setRevision] = useState(0);
  const complete = useCallback(() => { setPending(false); setRevision(value => value + 1); }, []);
  const onTabChange = (tab: WorkspaceTab) => { setParams({ view: tab }); setDrawer(false); };
  useEffect(() => {
    if (requested === 'evaluation') setParams({}, { replace: true });
  }, [requested, setParams]);
  useEffect(() => {
    if (!documentId || !userId) return;
    let alive = true; const key = userId + ':' + documentId; const cached = documentCache.get(key);
    setDoc(cached || null); setLoading(!cached); setError(''); setPending(false);
    void (async () => {
      try {
        const status = await getDocumentStatus(documentId);
        if (!alive) return;
        if (status.status !== 'ready') {
          const papers = await getLibraryDocuments(); if (!alive) return;
          setFilename(papers.find(paper => paper.id === documentId)?.original_filename || 'Your research paper');
          setPending(true); setLoading(false); return;
        }
        const detail = await getDocumentDetail(documentId);
        if (!alive) return;
        if (documentCache.size >= 12) documentCache.delete(documentCache.keys().next().value!);
        documentCache.set(key, detail); setDoc(detail); setLoading(false);
        void prefetchDocumentAssets(userId, documentId, detail.active_revision_id || 'active');
      } catch (failure) { if (alive) { setError(userError(failure, "We couldn't open this paper. Please try again.")); setLoading(false); } }
    })();
    return () => { alive = false; };
  }, [documentId, userId, revision]);
  const navigateToSection = (id: string) => {
    onTabChange('reader'); setTimeout(() => { const element = document.getElementById(id); element?.scrollIntoView({ behavior: 'smooth', block: 'start' }); }, 150);
  };
  if (pending && documentId) return <ProcessingModal documentId={documentId} filename={filename} onComplete={complete} onCancel={() => navigate('/library')}/>;
  if (loading) return <div className="min-h-screen bg-academic-bg flex items-center justify-center"><p role="status">Opening your paper…</p></div>;
  if (error || !doc) return <div className="min-h-screen flex items-center justify-center bg-academic-bg p-6"><section className="product-card p-6 max-w-md space-y-4" role="alert"><AlertCircle className="text-academic-olive"/><h1 className="font-semibold">Unable to open this paper</h1><p className="text-sm text-academic-secondary">{error}</p><button className="primary-button" onClick={() => setRevision(value => value + 1)}>Try again</button><Link className="product-link ml-2" to="/library">Library</Link></section></div>;
  const sidebar = { activeTab, onTabChange, doc };
  return <div className="flex h-dvh bg-academic-bg text-academic-primary overflow-hidden">
    <div className="hidden lg:flex h-full"><WorkspaceSidebar {...sidebar}/></div>
    {drawer && <MobileNavigation {...sidebar} onClose={() => setDrawer(false)}/>}
    <main className="flex-1 min-w-0 flex flex-col h-full overflow-hidden">
      <header className="min-h-16 border-b border-academic-border bg-white px-3 sm:px-6 flex items-center gap-3 shrink-0">
        <button aria-label="Open navigation" className="lg:hidden shrink-0" onClick={() => setDrawer(true)}><Menu size={22}/></button>
        <div className="flex-1 min-w-0"><h1 className="text-sm font-semibold truncate" title={doc.metadata.title || doc.metadata.filename}>{doc.metadata.title || doc.metadata.filename}</h1><p className="text-xs text-academic-secondary">{workspaceTabs.find(tab => tab.id === activeTab)?.label}</p></div>
        <Link to="/library" className="product-link text-xs shrink-0">Library</Link>
      </header>
      <div className="flex-1 min-h-0 min-w-0 overflow-hidden flex flex-col">
        <ErrorBoundary key={activeTab} fallbackTitle="Unable to display this view">
          {activeTab === 'ask' && <AskAnswerView documentId={doc.document_id} documentFilename={doc.metadata.filename} revisionId={doc.active_revision_id || 'active'}/>}
          {activeTab === 'reader' && <StructuredReaderView doc={doc}/>}
          {activeTab === 'outline' && <OutlineView documentId={doc.document_id} onNavigateToSection={navigateToSection}/>}
          {activeTab === 'tables' && <TablesView documentId={doc.document_id}/>}
          {activeTab === 'figures' && <FiguresView key={`${userId}:${doc.document_id}:${doc.active_revision_id}`} documentId={doc.document_id} revisionId={doc.active_revision_id || 'active'} onNavigateToSection={navigateToSection}/>}
          {activeTab === 'export' && <ExportView documentId={doc.document_id} documentFilename={doc.metadata.filename}/>}
        </ErrorBoundary>
      </div>
    </main>
  </div>;
}
