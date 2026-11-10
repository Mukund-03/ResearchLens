import React, { useEffect, useState } from 'react';
import {
  Image as ImageIcon,
  AlertCircle,
  Maximize2,
  X,
  BookOpen,
} from 'lucide-react';
import { PrivateImage } from '../PrivateImage';
import { getFigureImageUrl } from '../../api/client';
import type { FigureItem } from '../../api/client';
import { useAuth } from '../../auth/AuthProvider';
import { fetchFigureMetadata, getCachedFigureMetadata } from '../../cache/figureCache';

interface FiguresViewProps {
  documentId: string;
  onNavigateToSection?: (elementId: string) => void;
}

export const FiguresView: React.FC<FiguresViewProps> = ({
  documentId,
  onNavigateToSection,
}) => {
  const { account } = useAuth();
  const userId = account?.user_id || 'anonymous';
  const [figures, setFigures] = useState<FigureItem[]>(() => {
    return getCachedFigureMetadata(userId, documentId) || [];
  });
  const [isLoading, setIsLoading] = useState<boolean>(() => {
    const cachedFigs = getCachedFigureMetadata(userId, documentId);
    return !cachedFigs;
  });
  const [error, setError] = useState<string | null>(null);
  const [enlargedFigure, setEnlargedFigure] = useState<FigureItem | null>(null);
  const [failedImageIds, setFailedImageIds] = useState<Set<string>>(new Set());
  const [loadedImageIds, setLoadedImageIds] = useState<Set<string>>(new Set());

  useEffect(() => {
    let isMounted = true;
    const cachedFigs = getCachedFigureMetadata(userId, documentId);
    if (cachedFigs) {
      setFigures(cachedFigs);
      setIsLoading(false);
    }

    fetchFigureMetadata(userId, documentId)
      .then((figuresList) => {
        if (isMounted) {
          setFigures(figuresList || []);
          setIsLoading(false);
        }
      })
      .catch((err) => {
        if (isMounted) {
          console.error('Failed to load figures:', err);
          if (!cachedFigs) {
            setError(err.response?.data?.detail || err.message || 'Failed to load figures.');
          }
          setIsLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [documentId, userId]);

  const handleImageError = (id: string) => {
    setFailedImageIds((prev) => new Set(prev).add(id));
  };

  return (
    <div className="flex-1 min-h-0 h-full overflow-y-auto w-full bg-[#FDFCF8]">
      <div className="p-4 sm:p-6 max-w-6xl mx-auto space-y-6">
        {/* Header */}
        <div className="border-b border-[#EAE8E0] pb-4">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-md bg-[#626B45] flex items-center justify-center text-white shadow-2xs">
              <ImageIcon className="w-4 h-4 text-[#FDFCF8]" />
            </div>
            <div>
              <h1 className="text-lg sm:text-xl font-bold text-[#252821] tracking-tight">
                Extracted Document Figures
              </h1>
              <p className="text-xs text-[#73766F] mt-0.5">
                Diagrams, plots, and visual assets extracted directly with page numbers and captions.
              </p>
            </div>
          </div>
        </div>

        {/* Loading State */}
        {isLoading && (
          <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl space-y-3">
            <div className="w-7 h-7 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin mx-auto"></div>
            <div className="text-xs text-[#73766F] font-mono">Loading extracted figures…</div>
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
        {!isLoading && !error && figures.length === 0 && (
          <div className="p-16 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl space-y-3 max-w-md mx-auto shadow-2xs">
            <div className="w-12 h-12 rounded-full bg-[#F5F4EE] flex items-center justify-center mx-auto text-[#73766F]">
              <ImageIcon className="w-6 h-6 text-[#626B45]" />
            </div>
            <div className="space-y-1">
              <h3 className="text-sm font-semibold text-[#252821]">No figures detected in document</h3>
              <p className="text-xs text-[#73766F] leading-relaxed">
                The layout parser did not find picture or diagram elements in this research paper.
              </p>
            </div>
          </div>
        )}

        {/* Figures Grid */}
        {!isLoading && !error && figures.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {figures.map((fig, idx) => {
              const imageUrl = fig.image_url || getFigureImageUrl(documentId, fig.element_id);
              const isLoaded = loadedImageIds.has(fig.element_id);
              const isFailed = failedImageIds.has(fig.element_id);

              return (
                <div
                  key={fig.element_id || idx}
                  className="bg-[#FFFFFF] rounded-xl border border-[#EAE8E0] shadow-2xs overflow-hidden flex flex-col hover:border-[#626B45]/40 transition-colors"
                >
                  {/* Card Header with Provenance */}
                  <div className="px-4 py-2.5 bg-[#FAF9F5] border-b border-[#EAE8E0] flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-[#252821] font-mono text-[11px] px-2 py-0.5 bg-[#EAE8E0]/70 rounded">
                        Figure #{idx + 1}
                      </span>
                      {fig.page_no && (
                        <span className="text-[#73766F] font-mono text-[11px]">
                          Page {fig.page_no}
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-1.5">
                      {onNavigateToSection && fig.element_id && (
                        <button
                          onClick={() => onNavigateToSection(fig.element_id)}
                          className="flex items-center gap-1 px-2 py-1 text-[11px] font-medium text-[#73766F] hover:text-[#252821] hover:bg-[#EAE8E0]/60 rounded transition-colors cursor-pointer"
                          title="View on original page in Structured Reader"
                        >
                          <BookOpen className="w-3 h-3 text-[#626B45]" />
                          <span>View in Reader</span>
                        </button>
                      )}
                      <button
                        onClick={() => setEnlargedFigure(fig)}
                        className="p-1 text-[#73766F] hover:text-[#252821] hover:bg-[#EAE8E0]/60 rounded transition-colors cursor-pointer"
                        title="Enlarge figure"
                      >
                        <Maximize2 className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>

                  {/* Figure Image Container */}
                  <div className="relative group bg-[#FDFCF8] flex items-center justify-center min-h-[220px] max-h-[340px] p-3 overflow-hidden">
                    {!isFailed ? (
                      <>
                        {!isLoaded && (
                          <div className="absolute inset-0 flex flex-col items-center justify-center bg-[#FDFCF8] space-y-2">
                            <div className="w-6 h-6 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin"></div>
                            <span className="text-[10px] text-[#73766F] font-mono">Loading asset…</span>
                          </div>
                        )}
                        <PrivateImage
                          src={imageUrl}
                          alt={fig.caption || `Figure ${idx + 1}`}
                          documentId={documentId}
                          elementId={fig.element_id}
                          onLoad={() => setLoadedImageIds((prev) => new Set(prev).add(fig.element_id))}
                          onError={() => handleImageError(fig.element_id)}
                          onFetchError={() => handleImageError(fig.element_id)}
                          className={`max-h-[320px] w-auto max-w-full object-contain cursor-pointer transition-transform duration-200 group-hover:scale-[1.01] ${
                            isLoaded ? 'opacity-100' : 'opacity-0'
                          }`}
                          onClick={() => setEnlargedFigure(fig)}
                          loading="lazy"
                        />
                      </>
                    ) : (
                      <div className="flex flex-col items-center justify-center p-6 text-center text-[#73766F] space-y-1">
                        <AlertCircle className="w-6 h-6 text-[#A8A29E]" />
                        <span className="text-xs font-medium">Image asset unavailable</span>
                        <span className="text-[10px] font-mono">Page {fig.page_no || 'unknown'}</span>
                      </div>
                    )}
                  </div>

                  {/* Caption Section: Only show if caption exists */}
                  {fig.caption ? (
                    <div className="px-4 py-2.5 bg-[#FAF9F5] border-t border-[#EAE8E0] text-xs text-[#252821] italic leading-relaxed">
                      {fig.caption}
                    </div>
                  ) : null}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Enlarged Figure Modal */}
      {enlargedFigure && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-xs p-4 sm:p-6"
          onClick={() => setEnlargedFigure(null)}
        >
          <div
            className="bg-[#FFFFFF] rounded-xl max-w-4xl max-h-[90vh] w-full p-4 sm:p-5 flex flex-col gap-4 shadow-xl border border-[#EAE8E0] overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-[#EAE8E0] pb-3 shrink-0">
              <div className="flex items-center gap-2">
                <span className="font-bold text-sm text-[#252821] font-mono">
                  Figure #{Math.max(1, figures.findIndex((f) => f.element_id === enlargedFigure.element_id) + 1)}
                </span>
                {enlargedFigure.page_no && (
                  <span className="text-xs text-[#73766F] font-mono">
                    • Page {enlargedFigure.page_no}
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                {onNavigateToSection && enlargedFigure.element_id && (
                  <button
                    onClick={() => {
                      onNavigateToSection(enlargedFigure.element_id);
                      setEnlargedFigure(null);
                    }}
                    className="flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold text-[#626B45] hover:text-[#41472D] bg-[#F5F4EE] hover:bg-[#EAE8E0] rounded-md transition-colors"
                  >
                    <BookOpen className="w-3.5 h-3.5" />
                    <span>View in Reader</span>
                  </button>
                )}
                <button
                  onClick={() => setEnlargedFigure(null)}
                  className="p-1.5 text-[#73766F] hover:text-[#252821] rounded-md hover:bg-[#F5F4EE] transition-colors cursor-pointer"
                  title="Close modal"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-auto flex items-center justify-center bg-[#FDFCF8] rounded-lg border border-[#EAE8E0] p-4 min-h-[300px]">
              <PrivateImage
                src={enlargedFigure.image_url || getFigureImageUrl(documentId, enlargedFigure.element_id)}
                alt={enlargedFigure.caption || 'Enlarged figure'}
                documentId={documentId}
                elementId={enlargedFigure.element_id}
                className="max-h-[70vh] w-auto object-contain shadow-xs"
              />
            </div>

            {enlargedFigure.caption && (
              <p className="text-xs text-[#252821] italic bg-[#FAF9F5] p-3 rounded-md border border-[#EAE8E0] leading-relaxed shrink-0">
                {enlargedFigure.caption}
              </p>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
export default FiguresView;
