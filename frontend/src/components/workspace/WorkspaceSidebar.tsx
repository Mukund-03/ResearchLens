import React from 'react';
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
  ExternalLink,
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
      {/* Brand & New Paper Header */}
      <div className="p-4 border-b border-[#EAE8E0]">
        <div className="flex items-center justify-between mb-3">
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
          <a
            href="http://localhost:8501"
            target="_blank"
            rel="noopener noreferrer"
            title="Open Streamlit Companion on port 8501"
            className="text-[#73766F] hover:text-[#252821] p-1.5 rounded hover:bg-[#F5F4EE] transition-colors"
          >
            <ExternalLink className="w-3.5 h-3.5" />
          </a>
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
        <div className="pt-2 border-t border-[#EAE8E0] space-y-1 text-[11px] font-mono">
          <div className="flex items-center justify-between text-[#73766F]">
            <span>FastAPI:</span>
            <span className="flex items-center gap-1 text-[#626B45] font-semibold">
              <span className="w-1.5 h-1.5 rounded-full bg-[#626B45]"></span>
              Port 8000
            </span>
          </div>
          <div className="flex items-center justify-between text-[#73766F]">
            <span>{systemStatus?.embedding_provider === 'voyage' ? 'Voyage AI:' : 'Jina AI:'}</span>
            {systemStatus?.embedding_configured ?? systemStatus?.voyage_configured ? (
              <span className="text-[#626B45]">
                {systemStatus?.embedding_model || (systemStatus?.embedding_provider === 'voyage' ? 'voyage-4-large' : 'v5-text-small')}
              </span>
            ) : (
              <span className="text-[#B45309]">Key missing</span>
            )}
          </div>
          <div className="flex items-center justify-between text-[#73766F]">
            <span>Groq RAG:</span>
            {systemStatus?.groq_configured ? (
              <span className="text-[#626B45]">gpt-oss-20b</span>
            ) : (
              <span className="text-[#73766F]">Not set</span>
            )}
          </div>
        </div>
      </div>
    </aside>
  );
};
