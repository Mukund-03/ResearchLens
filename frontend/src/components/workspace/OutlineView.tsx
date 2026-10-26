import React, { useEffect, useState } from 'react';
import { ListTree, BookOpen, AlertCircle, ExternalLink } from 'lucide-react';
import { getDocumentOutline } from '../../api/client';
import type { OutlineItem } from '../../api/client';

interface OutlineViewProps {
  documentId: string;
  onNavigateToSection?: (elementId: string) => void;
}

export const OutlineView: React.FC<OutlineViewProps> = ({
  documentId,
  onNavigateToSection,
}) => {
  const [outline, setOutline] = useState<OutlineItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    setIsLoading(true);
    getDocumentOutline(documentId)
      .then((resp) => {
        if (isMounted) {
          setOutline(resp.outline || []);
          setIsLoading(false);
        }
      })
      .catch((err) => {
        if (isMounted) {
          console.error('Failed to load outline:', err);
          setError(err.response?.data?.detail || err.message || 'Failed to load outline.');
          setIsLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [documentId]);

  return (
    <div className="flex-1 min-h-0 h-full overflow-y-auto w-full">
      <div className="p-4 sm:p-6 max-w-4xl mx-auto space-y-6">
        {/* Header */}
      <div className="border-b border-[#EAE8E0] pb-4">
        <h1 className="text-lg sm:text-xl font-bold text-[#252821] tracking-tight flex items-center gap-2">
          <ListTree className="w-5 h-5 text-[#626B45]" />
          Paper Outline & Section Hierarchy
        </h1>
        <p className="text-xs text-[#73766F] mt-0.5">
          Hierarchical structure of sections extracted directly from document layout analysis.
        </p>
      </div>

      {/* Loading */}
      {isLoading && (
        <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-2">
          <div className="w-6 h-6 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin mx-auto"></div>
          <div className="text-xs text-[#73766F]">Loading document outline...</div>
        </div>
      )}

      {/* Error */}
      {error && (
        <div className="p-4 bg-[#FEF2F2] border border-[#FCA5A5] rounded-lg text-xs text-[#991B1B] flex items-center gap-2">
          <AlertCircle className="w-4 h-4 text-[#DC2626] shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Empty State */}
      {!isLoading && !error && outline.length === 0 && (
        <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-2">
          <BookOpen className="w-8 h-8 text-[#73766F]/50 mx-auto" />
          <div className="text-sm font-semibold text-[#252821]">No outline headings detected</div>
          <div className="text-xs text-[#73766F]">
            The document did not contain explicitly recognized section headings in its layout tree.
          </div>
        </div>
      )}

      {/* Outline Tree */}
      {!isLoading && !error && outline.length > 0 && (
        <div className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg p-3 sm:p-4 divide-y divide-[#EAE8E0] shadow-2xs">
          {outline.map((item, idx) => {
            const level = item.level || 2;
            const indentClass =
              level === 1
                ? 'pl-2 font-bold text-[#252821] text-sm'
                : level === 2
                ? 'pl-6 font-semibold text-[#252821] text-xs'
                : 'pl-10 font-normal text-[#73766F] text-xs';

            return (
              <div
                key={item.element_id || idx}
                className="py-2.5 flex items-center justify-between hover:bg-[#FDFCF8] px-2 rounded-md transition-colors group"
              >
                <div className={`flex items-center gap-2.5 truncate ${indentClass}`}>
                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#F5F4EE] text-[#73766F] border border-[#EAE8E0]">
                    H{level}
                  </span>
                  <span className="truncate group-hover:text-[#626B45] transition-colors">
                    {item.text}
                  </span>
                </div>

                <div className="flex items-center gap-2 shrink-0">
                  {item.page_no && (
                    <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#F5F4EE] text-[#73766F] border border-[#EAE8E0]">
                      Page {item.page_no}
                    </span>
                  )}
                  {onNavigateToSection && (
                    <button
                      onClick={() => onNavigateToSection(item.element_id)}
                      className="p-1 text-[#73766F] hover:text-[#626B45] rounded hover:bg-[#F5F4EE] transition-colors cursor-pointer"
                      title="Read section in structured reader"
                    >
                      <ExternalLink className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
      </div>
    </div>
  );
};
