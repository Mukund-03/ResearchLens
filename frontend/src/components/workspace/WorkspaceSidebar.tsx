import { Link } from 'react-router-dom';
import { MessageSquare, BookOpen, ListTree, Table, Image, Download, Layers, Library, X } from 'lucide-react';
import type { DocumentDetail } from '../../api/client';
import { AccountMenu } from '../AccountMenu';
export type WorkspaceTab = 'ask' | 'reader' | 'outline' | 'tables' | 'figures' | 'export';
export const workspaceTabs = [
  { id: 'ask', label: 'Ask & Answer', icon: MessageSquare }, { id: 'reader', label: 'Structured Reader', icon: BookOpen },
  { id: 'outline', label: 'Paper Outline', icon: ListTree }, { id: 'tables', label: 'Tables', icon: Table },
  { id: 'figures', label: 'Figures', icon: Image }, { id: 'export', label: 'Export', icon: Download },
] as const;
export function WorkspaceSidebar({ activeTab, onTabChange, doc, onClose }: {
  activeTab: WorkspaceTab; onTabChange: (tab: WorkspaceTab) => void; doc: DocumentDetail | null; onClose?: () => void;
}) {
  return <aside className="workspace-sidebar flex w-64 flex-col bg-academic-bg border-r border-academic-border h-full shrink-0">
    <div className="p-4 space-y-4 border-b border-academic-border">
      <div className="flex justify-between items-center"><Link to="/" className="font-bold flex gap-2 items-center"><Layers className="text-academic-olive" size={21}/>ResearchLens</Link>
        {onClose && <button aria-label="Close navigation" className="lg:hidden" onClick={onClose}><X size={22}/></button>}</div>
      <Link to="/library" className="product-link flex gap-2 items-center"><Library size={18}/>Research library</Link>
    </div>
    <nav aria-label="Document views" className="flex-1 overflow-y-auto p-3 space-y-1">
      {workspaceTabs.map(({ id, label, icon: Icon }) => <button key={id} onClick={() => { onTabChange(id); onClose?.(); }}
        aria-current={activeTab === id ? 'page' : undefined}
        className={`w-full flex items-center gap-3 rounded-lg px-3 py-3 text-sm text-left ${activeTab === id ? 'bg-academic-gold-light text-academic-olive font-semibold' : 'hover:bg-academic-muted text-academic-secondary'}`}><Icon size={18}/>{label}</button>)}
    </nav>
    <div className="p-4 border-t border-academic-border space-y-4">
      {doc && <div className="text-xs text-academic-secondary"><p className="font-medium text-academic-primary truncate" title={doc.metadata.filename}>{doc.metadata.filename}</p><p className="mt-1">{doc.page_count} pages · {doc.table_count} tables · {doc.figure_count} figures</p></div>}
      <AccountMenu/>
    </div>
  </aside>;
}
