import React, { useEffect, useState } from 'react';
import {
  ListTree,
  BookOpen,
  AlertCircle,
  ExternalLink,
} from 'lucide-react';
import type { OutlineItem } from '../../api/client';
import { useAuth } from '../../auth/AuthProvider';
import { fetchOutlineData, getCachedOutlineData } from '../../cache/documentCache';

interface OutlineViewProps {
  documentId: string;
  onNavigateToSection?: (elementId: string) => void;
}

export const OutlineView: React.FC<OutlineViewProps> = ({
  documentId,
  onNavigateToSection,
}) => {
  const { account } = useAuth();
  const userId = account?.user_id || 'anonymous';

  const [outline, setOutline] = useState<OutlineItem[]>(() => {
    const cached = getCachedOutlineData(userId, documentId);
    return cached ? cached.outline : [];
  });
  const [isLoading, setIsLoading] = useState<boolean>(() => {
    const cached = getCachedOutlineData(userId, documentId);
    return !cached;
  });
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    const cached = getCachedOutlineData(userId, documentId);
    if (cached) {
      setOutline(cached.outline);
      setIsLoading(false);
    }

    fetchOutlineData(userId, documentId)
      .then((items) => {
        if (isMounted) {
          setOutline(items || []);
          setIsLoading(false);
        }
      })
      .catch((err) => {
        if (isMounted) {
          console.error('Failed to load outline:', err);
          if (!cached) {
            setError(
              err.response?.data?.detail ||
                err.message ||
                'Failed to load document outline. Please retry.'
            );
          }
          setIsLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [documentId, userId]);

  return (
    <div className="flex-1 min-h-0 h-full overflow-y-auto w-full bg-[#FDFCF8]">
      <div className="p-4 sm:p-6 max-w-4xl mx-auto space-y-6">
        {/* Header */}
        <div className="border-b border-[#EAE8E0] pb-4">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-md bg-[#626B45] flex items-center justify-center text-white shadow-2xs">
              <ListTree className="w-4 h-4 text-[#FDFCF8]" />
            </div>
            <div>
              <h1 className="text-lg sm:text-xl font-bold text-[#252821] tracking-tight">
                Paper Outline & Section Hierarchy
              </h1>
              <p className="text-xs text-[#73766F] mt-0.5">
                Hierarchical structure of sections extracted directly from document layout analysis.
              </p>
            </div>
          </div>
        </div>

        {/* Loading */}
        {isLoading && (
          <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl space-y-3">
            <div className="w-7 h-7 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin mx-auto"></div>
            <div className="text-xs text-[#73766F] font-mono">Loading document outline…</div>
          </div>
        )}

        {/* Error Alert */}
        {error && (
          <div className="p-4 bg-red-50 text-red-800 border border-red-200 rounded-lg text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-red-600 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Empty State */}
        {!isLoading && !error && outline.length === 0 && (
          <div className="p-16 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl space-y-3 max-w-md mx-auto shadow-2xs">
            <div className="w-12 h-12 rounded-full bg-[#F5F4EE] flex items-center justify-center mx-auto text-[#73766F]">
              <BookOpen className="w-6 h-6 text-[#626B45]" />
            </div>
            <div className="space-y-1">
              <h3 className="text-sm font-semibold text-[#252821]">No outline headings detected</h3>
              <p className="text-xs text-[#73766F] leading-relaxed">
                The document layout parser did not detect explicit section headers in this research paper.
              </p>
            </div>
          </div>
        )}

        {/* Outline Hierarchy Card */}
        {!isLoading && !error && outline.length > 0 && (
          <div className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl p-3 sm:p-5 shadow-2xs divide-y divide-[#EAE8E0]">
            {outline.map((item, idx) => {
              const level = item.level || 2;

              return (
                <div
                  key={item.element_id || idx}
                  className="py-3 px-3 hover:bg-[#FAF9F5] rounded-lg transition-colors flex items-start justify-between gap-3 group"
                  style={{ paddingLeft: `${Math.max(12, (level - 1) * 20 + 12)}px` }}
                >
                  <div className="flex items-start gap-2.5 min-w-0 flex-1">
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#F5F4EE] text-[#626B45] font-semibold border border-[#EAE8E0] shrink-0 mt-0.5">
                      H{level}
                    </span>
                    <span
                      onClick={() => onNavigateToSection?.(item.element_id)}
                      className={`text-xs sm:text-sm leading-snug cursor-pointer group-hover:text-[#626B45] transition-colors break-words ${
                        level === 1 ? 'font-bold text-[#252821]' : level === 2 ? 'font-semibold text-[#252821]' : 'text-[#57534E]'
                      }`}
                      title={item.text}
                    >
                      {item.text}
                    </span>
                  </div>

                  <div className="flex items-center gap-2 shrink-0 pt-0.5">
                    {item.page_no && (
                      <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#FAF9F5] text-[#73766F] border border-[#EAE8E0]">
                        Page {item.page_no}
                      </span>
                    )}
                    {onNavigateToSection && (
                      <button
                        onClick={() => onNavigateToSection(item.element_id)}
                        className="inline-flex items-center gap-1 px-2 py-1 text-[11px] font-medium text-[#626B45] hover:text-[#41472D] hover:bg-[#EAE8E0]/60 rounded transition-colors cursor-pointer"
                        title="Read section in Structured Reader"
                      >
                        <ExternalLink className="w-3.5 h-3.5" />
                        <span className="hidden sm:inline">Read</span>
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
export default OutlineView;
