import React, { useState } from 'react';
import { Link } from 'react-router-dom';
import {
  MessageSquare,
  BookOpen,
  ListTree,
  Table,
  Image as ImageIcon,
  CheckSquare,
  Download,
  FileUp,
  FileText,
  Layers,
  Library,
  Activity,
  X,
  Copy,
  Check,
  Cpu,
  Server,
  Zap,
} from 'lucide-react';
import type { DocumentDetail, SystemStatus } from '../../api/client';

export type WorkspaceTab =
  | 'ask'
  | 'reader'
  | 'outline'
  | 'tables'
  | 'figures'
  | 'evaluation'
  | 'export';

interface WorkspaceSidebarProps {
  activeTab: WorkspaceTab;
  onTabChange: (tab: WorkspaceTab) => void;
  doc: DocumentDetail | null;
  systemStatus: SystemStatus | null;
}

export const WorkspaceSidebar: React.FC<WorkspaceSidebarProps> = ({
  activeTab,
  onTabChange,
  doc,
  systemStatus,
}) => {
  const [showDiagnostics, setShowDiagnostics] = useState(false);
  const [copiedId, setCopiedId] = useState(false);

  const handleCopyDocId = () => {
    if (doc?.document_id) {
      navigator.clipboard.writeText(doc.document_id);
      setCopiedId(true);
      setTimeout(() => setCopiedId(false), 2000);
    }
  };
  const navItems = [
    { id: 'ask' as WorkspaceTab, label: 'Ask & Answer', icon: MessageSquare, badge: null },
    {
      id: 'reader' as WorkspaceTab,
      label: 'Structured Reader',
      icon: BookOpen,
      badge: doc ? `${doc.element_count}` : null,
    },
    { id: 'outline' as WorkspaceTab, label: 'Paper Outline', icon: ListTree, badge: null },
    {
      id: 'tables' as WorkspaceTab,
      label: 'Tables',
      icon: Table,
      badge: doc && doc.table_count > 0 ? `${doc.table_count}` : null,
    },
    {
      id: 'figures' as WorkspaceTab,
      label: 'Figures',
      icon: ImageIcon,
      badge: doc && doc.figure_count > 0 ? `${doc.figure_count}` : null,
    },
    { id: 'evaluation' as WorkspaceTab, label: 'Evaluation', icon: CheckSquare, badge: null },
    { id: 'export' as WorkspaceTab, label: 'Export', icon: Download, badge: null },
  ];

  return (
    <aside className="w-64 bg-[#FDFCF8] border-r border-[#EAE8E0] flex flex-col h-screen select-none shrink-0 sticky top-0">
      {/* Brand & Library / New Paper Header */}
      <div className="p-4 border-b border-[#EAE8E0] space-y-2.5">
        <div className="flex items-center justify-between">
          <Link to="/" className="flex items-center gap-2 group">
            <div className="w-7 h-7 rounded-md bg-[#626B45] flex items-center justify-center text-white shadow-2xs">
              <Layers className="w-4 h-4 text-[#FDFCF8]" />
            </div>
            <div>
              <span className="font-bold text-sm tracking-tight text-[#252821] group-hover:text-[#626B45] transition-colors">
                ResearchLens
              </span>
              <span className="block text-[10px] text-[#73766F] font-mono">Workspace</span>
            </div>
          </Link>
          <Link
            to="/library"
            title="Return to Research Library"
            className="flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold text-[#626B45] hover:text-[#41472D] bg-[#F5F4EE] hover:bg-[#EAE8E0] rounded-md transition-colors border border-[#EAE8E0] shadow-2xs"
          >
            <Library className="w-3.5 h-3.5" />
            <span className="text-[11px]">Library</span>
          </Link>
        </div>

        <Link
          to="/"
          className="flex items-center justify-center gap-2 w-full py-1.5 px-3 text-xs font-semibold rounded-md bg-[#FFFFFF] hover:bg-[#F5F4EE] text-[#252821] border border-[#EAE8E0] transition-all shadow-2xs group"
        >
          <FileUp className="w-3.5 h-3.5 text-[#626B45] group-hover:-translate-y-0.5 transition-transform" />
          <span>Analyze New Paper</span>
        </Link>
      </div>

      {/* Navigation List */}
      <nav className="flex-1 py-3 px-2 space-y-0.5 overflow-y-auto">
        <div className="px-3 pb-1.5 text-[10px] font-semibold tracking-wider uppercase text-[#73766F] font-mono">
          Document Views
        </div>
        {navItems.map((item) => {
          const Icon = item.icon;
          const isActive = activeTab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => onTabChange(item.id)}
              className={`w-full flex items-center justify-between px-3 py-2 text-xs font-medium rounded-md transition-all ${isActive
                  ? 'bg-[#F5F4EE] text-[#252821] font-semibold border-l-3 border-[#626B45]'
                  : 'text-[#73766F] hover:text-[#252821] hover:bg-[#F5F4EE]/60 border-l-3 border-transparent'
                }`}
            >
              <div className="flex items-center gap-2.5">
                <Icon
                  className={`w-4 h-4 ${isActive ? 'text-[#626B45]' : 'text-[#73766F]'
                    }`}
                />
                <span>{item.label}</span>
              </div>
              {item.badge && (
                <span
                  className={`text-[10px] px-1.5 py-0.5 rounded font-mono ${isActive
                      ? 'bg-[#E9DFC0] text-[#252821] font-semibold'
                      : 'bg-[#F5F4EE] text-[#73766F] border border-[#EAE8E0]'
                    }`}
                >
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </nav>

      {/* Pinned Document Info & System Status */}
      <div className="p-3 border-t border-[#EAE8E0] bg-[#FDFCF8] text-xs space-y-3">
        {doc ? (
          <div>
            <div className="flex items-center gap-2 mb-1">
              <FileText className="w-3.5 h-3.5 text-[#626B45] shrink-0" />
              <div className="truncate font-semibold text-[#252821] text-xs" title={doc.metadata.filename}>
                {doc.metadata.filename}
              </div>
            </div>
            <div className="grid grid-cols-2 gap-1 text-[11px] text-[#73766F] mt-2 bg-[#FFFFFF] p-2 rounded-md border border-[#EAE8E0] font-mono">
              <div>Pages: <span className="text-[#252821] font-semibold">{doc.page_count}</span></div>
              <div>Elements: <span className="text-[#252821] font-semibold">{doc.element_count}</span></div>
              <div>Tables: <span className="text-[#252821] font-semibold">{doc.table_count}</span></div>
              <div>Figures: <span className="text-[#252821] font-semibold">{doc.figure_count}</span></div>
            </div>
          </div>
        ) : (
          <div className="text-[#73766F] text-[11px] italic">Loading document metadata...</div>
        )}

        {/* Backend & Model Service Status */}
        <div className="pt-2 border-t border-[#EAE8E0] flex items-center justify-between text-[11px]">
          <div className="flex items-center gap-1.5 text-[#626B45]">
            <span className="w-2 h-2 rounded-full bg-[#626B45]"></span>
            <span className="font-semibold text-[11px] font-mono">System Online</span>
          </div>
          <button
            type="button"
            onClick={() => setShowDiagnostics(true)}
            className="flex items-center gap-1 text-[11px] font-mono text-[#73766F] hover:text-[#252821] hover:underline cursor-pointer"
            title="Open technical diagnostics & engine status"
          >
            <Activity className="w-3 h-3 text-[#626B45]" />
            <span>Diagnostics</span>
          </button>
        </div>
      </div>

      {/* Advanced Technical Diagnostics Modal */}
      {showDiagnostics && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4"
          onClick={() => setShowDiagnostics(false)}
        >
          <div
            className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl max-w-lg w-full p-5 shadow-xl space-y-4"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-[#EAE8E0] pb-3">
              <div className="flex items-center gap-2">
                <div className="w-6 h-6 rounded bg-[#626B45] text-white flex items-center justify-center shadow-2xs">
                  <Activity className="w-3.5 h-3.5 text-[#FDFCF8]" />
                </div>
                <h3 className="text-sm font-bold text-[#252821] font-mono">
                  Technical Diagnostics & Engine Status
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setShowDiagnostics(false)}
                className="p-1 text-[#73766F] hover:text-[#252821] rounded hover:bg-[#F5F4EE] transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-3 text-xs">
              {/* Document Identity */}
              <div className="p-3 bg-[#FAF9F5] border border-[#EAE8E0] rounded-lg space-y-1.5">
                <span className="text-[10px] font-mono text-[#73766F] uppercase tracking-wider">Document Provenance</span>
                <div className="flex items-center justify-between font-mono text-[11px] text-[#252821]">
                  <span className="truncate max-w-xs">{doc?.metadata.filename}</span>
                  <span>{doc?.page_count} pages • {doc?.element_count} elements</span>
                </div>
                {doc?.document_id && (
                  <div className="flex items-center justify-between gap-1 pt-1 border-t border-[#EAE8E0]/70 font-mono text-[10px] text-[#73766F]">
                    <span className="truncate">UUID: {doc.document_id}</span>
                    <button
                      type="button"
                      onClick={handleCopyDocId}
                      className="inline-flex items-center gap-1 hover:text-[#626B45] cursor-pointer"
                      title="Copy Document UUID"
                    >
                      {copiedId ? <Check className="w-3 h-3 text-emerald-600" /> : <Copy className="w-3 h-3" />}
                      <span>{copiedId ? 'Copied' : 'Copy'}</span>
                    </button>
                  </div>
                )}
              </div>

              {/* Service Health Grid */}
              <div className="grid grid-cols-2 gap-2.5 font-mono text-[11px]">
                <div className="p-2.5 bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-1">
                  <div className="flex items-center gap-1.5 text-[#73766F]">
                    <Server className="w-3.5 h-3.5 text-[#626B45]" />
                    <span>FastAPI Server</span>
                  </div>
                  <div className="font-semibold text-[#626B45] flex items-center gap-1">
                    <span className="w-1.5 h-1.5 rounded-full bg-[#626B45]"></span>
                    <span>Port 8000 • Live</span>
                  </div>
                </div>

                <div className="p-2.5 bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-1">
                  <div className="flex items-center gap-1.5 text-[#73766F]">
                    <Cpu className="w-3.5 h-3.5 text-[#626B45]" />
                    <span>Layout Engine</span>
                  </div>
                  <div className="font-semibold text-[#252821]">Docling v2 + PyPDFium2</div>
                </div>

                <div className="p-2.5 bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-1">
                  <div className="flex items-center gap-1.5 text-[#73766F]">
                    <Zap className="w-3.5 h-3.5 text-[#626B45]" />
                    <span>Embeddings</span>
                  </div>
                  <div className="font-semibold text-[#626B45] truncate">
                    {systemStatus?.embedding_model || 'jina-embeddings-v5'} (1024d)
                  </div>
                </div>

                <div className="p-2.5 bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-1">
                  <div className="flex items-center gap-1.5 text-[#73766F]">
                    <Activity className="w-3.5 h-3.5 text-[#626B45]" />
                    <span>Grounded LLM</span>
                  </div>
                  <div className="font-semibold text-[#626B45] truncate">
                    {systemStatus?.groq_model || 'openai/gpt-oss-20b'}
                  </div>
                </div>
              </div>
            </div>

            <div className="pt-2 border-t border-[#EAE8E0] flex justify-end">
              <button
                type="button"
                onClick={() => setShowDiagnostics(false)}
                className="px-3.5 py-1.5 bg-[#F5F4EE] hover:bg-[#EAE8E0] text-[#252821] text-xs font-semibold rounded-md border border-[#EAE8E0] transition-colors cursor-pointer"
              >
                Close Diagnostics
              </button>
            </div>
          </div>
        </div>
      )}
    </aside>
  );
};
