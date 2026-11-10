import React, { useEffect, useState } from 'react';
import {
  Table as TableIcon,
  Image as ImageIcon,
  Download,
  Copy,
  Check,
  AlertCircle,
  FileSpreadsheet,
  Maximize2,
  X,
  ExternalLink,
} from 'lucide-react';
import { PrivateImage } from '../PrivateImage';
import { apiClient } from '../../api/client';
import { getDocumentTables, getFigureImageUrl } from '../../api/client';
import type { TableItem, FigureItem } from '../../api/client';
import { useAuth } from '../../auth/AuthProvider';
import { fetchFigureMetadata, getCachedFigureMetadata } from '../../cache/figureCache';

interface TablesFiguresViewProps {
  documentId: string;
  defaultSubTab?: 'tables' | 'figures';
}

export const TablesFiguresView: React.FC<TablesFiguresViewProps> = ({
  documentId,
  defaultSubTab = 'tables',
}) => {
  const { account } = useAuth();
  const userId = account?.user_id || 'anonymous';
  const [subTab, setSubTab] = useState<'tables' | 'figures'>(defaultSubTab);
  const [tables, setTables] = useState<TableItem[]>([]);
  const [figures, setFigures] = useState<FigureItem[]>(() => {
    return getCachedFigureMetadata(userId, documentId) || [];
  });
  const [isLoading, setIsLoading] = useState<boolean>(() => {
    const cachedFigs = getCachedFigureMetadata(userId, documentId);
    return !cachedFigs;
  });
  const [copiedId, setCopiedId] = useState<string | null>(null);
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

    Promise.all([
      getDocumentTables(documentId),
      fetchFigureMetadata(userId, documentId),
    ])
      .then(([tablesResp, figuresList]) => {
        if (isMounted) {
          setTables(tablesResp.tables || []);
          setFigures(figuresList || []);
          setIsLoading(false);
        }
      })
      .catch((err) => {
        if (isMounted) {
          console.error('Failed to load visual assets:', err);
          if (!cachedFigs) {
            setError(err.response?.data?.detail || err.message || 'Failed to load visual assets.');
          }
          setIsLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [documentId, userId]);

  const handleCopyMarkdown = (markdown: string, id: string) => {
    navigator.clipboard.writeText(markdown);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const handleDownloadTableCsv = (table: TableItem, index: number) => {
    const csvRows: string[] = [];
    if (table.columns && table.columns.length > 0) {
      csvRows.push(table.columns.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(','));
    }
    if (table.rows && table.rows.length > 0) {
      table.rows.forEach((row) => {
        csvRows.push(row.map((cell) => `"${String(cell ?? '').replace(/"/g, '""')}"`).join(','));
      });
    }

    const csvContent = 'data:text/csv;charset=utf-8,' + encodeURIComponent(csvRows.join('\n'));
    const link = document.createElement('a');
    link.setAttribute('href', csvContent);
    link.setAttribute('download', `table_${index + 1}_page_${table.page_no || 1}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  const handleImageError = (elementId: string) => {
    setFailedImageIds((prev) => new Set(prev).add(elementId));
  };

  return (
    <div className="flex-1 min-h-0 h-full overflow-y-auto w-full">
      <div className="p-4 sm:p-6 max-w-5xl mx-auto space-y-6">
        {/* Header & Sub-Tab Switcher */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#EAE8E0] pb-4">
        <div>
          <h1 className="text-lg sm:text-xl font-bold text-[#252821] tracking-tight flex items-center gap-2">
            <FileSpreadsheet className="w-5 h-5 text-[#626B45]" />
            Document Tables & Figures
          </h1>
          <p className="text-xs text-[#73766F] mt-0.5">
            Structured tabular datasets and rendered figures with verified page provenance.
          </p>
        </div>

        <div className="flex items-center gap-1 bg-[#F5F4EE] p-1 rounded-md border border-[#EAE8E0] text-xs">
          <button
            onClick={() => setSubTab('tables')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded font-medium transition-all cursor-pointer ${
              subTab === 'tables'
                ? 'bg-[#FFFFFF] text-[#252821] shadow-2xs font-semibold'
                : 'text-[#73766F] hover:text-[#252821]'
            }`}
          >
            <TableIcon className="w-3.5 h-3.5" />
            <span>Tables ({tables.length})</span>
          </button>
          <button
            onClick={() => setSubTab('figures')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded font-medium transition-all cursor-pointer ${
              subTab === 'figures'
                ? 'bg-[#FFFFFF] text-[#252821] shadow-2xs font-semibold'
                : 'text-[#73766F] hover:text-[#252821]'
            }`}
          >
            <ImageIcon className="w-3.5 h-3.5" />
            <span>Figures ({figures.length})</span>
          </button>
        </div>
      </div>

      {/* Loading */}
      {isLoading && (
        <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-2">
          <div className="w-6 h-6 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin mx-auto"></div>
          <div className="text-xs text-[#73766F]">Extracting tables and rendering figure images...</div>
        </div>
      )}

      {/* Error */}
      {error && (
        <div className="p-4 bg-[#FEF2F2] border border-[#FCA5A5] rounded-lg text-xs text-[#991B1B] flex items-center gap-2">
          <AlertCircle className="w-4 h-4 text-[#DC2626] shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Tables View */}
      {!isLoading && !error && subTab === 'tables' && (
        <div className="space-y-6">
          {tables.length === 0 ? (
            <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-2">
              <TableIcon className="w-8 h-8 text-[#73766F]/50 mx-auto" />
              <div className="text-sm font-semibold text-[#252821]">No tabular datasets found</div>
              <div className="text-xs text-[#73766F]">
                The document did not contain explicitly recognized structured tables in its layout tree.
              </div>
            </div>
          ) : (
            tables.map((table, idx) => (
              <div
                key={table.element_id || idx}
                className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg p-5 shadow-2xs space-y-3"
              >
                {/* Table Header Meta */}
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#EAE8E0] pb-3">
                  <div className="space-y-0.5">
                    <div className="flex items-center gap-2">
                      <span className="font-bold text-[#626B45] text-xs font-mono">
                        Table #{idx + 1}
                      </span>
                      {table.page_no && (
                        <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-[#F5F4EE] text-[#73766F] border border-[#EAE8E0]">
                          Page {table.page_no}
                        </span>
                      )}
                    </div>
                    {table.caption && (
                      <h3 className="text-xs font-semibold text-[#252821]">{table.caption}</h3>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {table.markdown && (
                      <button
                        onClick={() => handleCopyMarkdown(table.markdown, table.element_id)}
                        className="flex items-center gap-1 px-2.5 py-1 text-xs text-[#73766F] hover:text-[#252821] bg-[#F5F4EE] hover:bg-[#EAE8E0] rounded border border-[#EAE8E0] transition-colors cursor-pointer"
                        title="Copy Markdown representation"
                      >
                        {copiedId === table.element_id ? (
                          <>
                            <Check className="w-3.5 h-3.5 text-[#626B45]" />
                            <span className="text-[#626B45]">Copied</span>
                          </>
                        ) : (
                          <>
                            <Copy className="w-3.5 h-3.5" />
                            <span>Copy MD</span>
                          </>
                        )}
                      </button>
                    )}

                    <button
                      onClick={() => handleDownloadTableCsv(table, idx)}
                      className="flex items-center gap-1 px-2.5 py-1 text-xs text-[#252821] hover:text-white bg-[#FFFFFF] hover:bg-[#626B45] rounded border border-[#EAE8E0] hover:border-[#626B45] transition-all cursor-pointer shadow-2xs"
                      title="Download as CSV spreadsheet"
                    >
                      <Download className="w-3.5 h-3.5" />
                      <span>Download CSV</span>
                    </button>
                  </div>
                </div>

                {/* Rendered HTML Table */}
                <div className="overflow-x-auto rounded border border-[#EAE8E0]">
                  <table className="w-full text-xs text-left border-collapse font-sans">
                    {table.columns && table.columns.length > 0 && (
                      <thead>
                        <tr className="bg-[#F5F4EE] text-[#252821] font-semibold border-b border-[#EAE8E0]">
                          {table.columns.map((col, cIdx) => (
                            <th key={cIdx} className="px-3.5 py-2 whitespace-nowrap font-mono text-[11px]">
                              {col}
                            </th>
                          ))}
                        </tr>
                      </thead>
                    )}
                    <tbody className="divide-y divide-[#EAE8E0] bg-[#FFFFFF]">
                      {table.rows && table.rows.length > 0 ? (
                        table.rows.map((row, rIdx) => (
                          <tr
                            key={rIdx}
                            className="hover:bg-[#FDFCF8] transition-colors"
                          >
                            {row.map((cell, cellIdx) => (
                              <td
                                key={cellIdx}
                                className="px-3.5 py-2 text-[#252821] whitespace-nowrap text-xs"
                              >
                                {cell !== null && cell !== undefined ? String(cell) : '-'}
                              </td>
                            ))}
                          </tr>
                        ))
                      ) : (
                        <tr>
                          <td
                            colSpan={table.columns.length || 1}
                            className="p-4 text-center text-[#73766F] italic"
                          >
                            No tabular rows detected
                          </td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {/* Figures View (Real Rendered Images!) */}
      {!isLoading && !error && subTab === 'figures' && (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
          {figures.length === 0 ? (
            <div className="col-span-full p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-2">
              <ImageIcon className="w-8 h-8 text-[#73766F]/50 mx-auto" />
              <div className="text-sm font-semibold text-[#252821]">No figures detected in document</div>
              <div className="text-xs text-[#73766F]">
                Docling layout model did not identify figure elements in this research paper.
              </div>
            </div>
          ) : (
            figures.map((fig, idx) => {
              const imageUrl = getFigureImageUrl(documentId, fig.element_id);
              const isFailed = failedImageIds.has(fig.element_id);
              const isLoaded = loadedImageIds.has(fig.element_id);

              return (
                <div
                  key={fig.element_id || idx}
                  className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg p-4 shadow-2xs space-y-3 flex flex-col justify-between"
                >
                  <div className="flex items-center justify-between text-xs font-mono">
                    <span className="font-bold text-[#626B45] px-2 py-0.5 rounded bg-[#F5F4EE] border border-[#EAE8E0]">
                      Figure #{idx + 1}
                    </span>
                    {fig.page_no && (
                      <span className="text-[#73766F]">Page {fig.page_no}</span>
                    )}
                  </div>

                  {/* Figure Image Container */}
                  <div className="relative group bg-[#FDFCF8] rounded border border-[#EAE8E0] overflow-hidden flex items-center justify-center min-h-[180px] max-h-[300px]">
                    {!isFailed ? (
                      <>
                        {!isLoaded && (
                          <div className="absolute inset-0 flex flex-col items-center justify-center bg-[#FDFCF8] space-y-2">
                            <div className="w-5 h-5 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin"></div>
                            <span className="text-[10px] text-[#73766F]">Loading image...</span>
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
                          className={`max-h-[290px] w-auto object-contain p-2 cursor-pointer transition-transform duration-200 group-hover:scale-[1.01] ${isLoaded ? 'opacity-100' : 'opacity-0'}`}
                          onClick={() => setEnlargedFigure(fig)}
                          loading="lazy"
                        />
                        {isLoaded && (
                          <button
                            onClick={() => setEnlargedFigure(fig)}
                            className="absolute bottom-2 right-2 p-1.5 rounded bg-[#FFFFFF]/90 hover:bg-[#FFFFFF] border border-[#EAE8E0] text-[#252821] shadow-xs opacity-0 group-hover:opacity-100 transition-opacity cursor-pointer"
                            title="Enlarge figure"
                          >
                            <Maximize2 className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </>
                    ) : (
                      <div className="flex flex-col items-center justify-center p-6 text-center space-y-1.5 text-[#73766F]">
                        <ImageIcon className="w-8 h-8 text-[#73766F]/40" />
                        <span className="text-xs font-semibold text-[#252821]">Preview unavailable</span>
                        <span className="text-[10px]">Failed to render image from PDF</span>
                        <button
                          onClick={() => {
                            setFailedImageIds((prev) => {
                              const next = new Set(prev);
                              next.delete(fig.element_id);
                              return next;
                            });
                          }}
                          className="text-[10px] text-[#626B45] hover:underline cursor-pointer font-medium mt-1"
                        >
                          Retry preview
                        </button>
                      </div>
                    )}
                  </div>

                  {/* Caption */}
                  {fig.caption ? (
                    <div className="text-xs text-[#252821] italic bg-[#FDFCF8] p-2.5 rounded border border-[#EAE8E0] leading-relaxed">
                      {fig.caption}
                    </div>
                  ) : (
                    <div className="text-[11px] text-[#73766F] italic">No caption detected in layout</div>
                  )}
                </div>
              );
            })
          )}
        </div>
      )}

      {/* Enlarged Figure Modal */}
      {enlargedFigure && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-[#252821]/60 backdrop-blur-xs">
          <div className="relative max-w-4xl max-h-[90vh] w-full bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg p-5 shadow-2xl flex flex-col space-y-3 overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#EAE8E0] pb-2.5 shrink-0">
              <div className="flex items-center gap-2">
                <span className="text-xs font-bold font-mono text-[#626B45]">
                  Figure Detail
                </span>
                {enlargedFigure.page_no && (
                  <span className="text-[11px] text-[#73766F] font-mono">
                    (Page {enlargedFigure.page_no})
                  </span>
                )}
              </div>
              <div className="flex items-center gap-2">
                <a
                  href="#"
                  onClick={async e=>{e.preventDefault(); const response=await apiClient.get<Blob>(getFigureImageUrl(documentId,enlargedFigure.element_id),{responseType:'blob'}); const url=URL.createObjectURL(response.data); const link=document.createElement('a'); link.href=url;link.download='figure.png';link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);}}
                  target="_blank"
                  rel="noopener noreferrer"
                  download={`figure_${enlargedFigure.element_id}.png`}
                  className="p-1 text-[#73766F] hover:text-[#252821] rounded hover:bg-[#F5F4EE]"
                  title="Open full resolution image in new tab"
                >
                  <ExternalLink className="w-4 h-4" />
                </a>
                <button
                  onClick={() => setEnlargedFigure(null)}
                  className="p-1 text-[#73766F] hover:text-[#252821] rounded hover:bg-[#F5F4EE] cursor-pointer"
                  title="Close modal"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-auto flex items-center justify-center bg-[#FDFCF8] rounded border border-[#EAE8E0] p-4 min-h-[300px]">
              <PrivateImage
                src={getFigureImageUrl(documentId, enlargedFigure.element_id)}
                alt={enlargedFigure.caption || 'Enlarged figure'}
                documentId={documentId}
                elementId={enlargedFigure.element_id}
                className="max-h-[70vh] w-auto object-contain shadow-xs"
              />
            </div>

            {enlargedFigure.caption && (
              <p className="text-xs text-[#252821] italic bg-[#F5F4EE] p-2.5 rounded border border-[#EAE8E0] leading-relaxed shrink-0">
                {enlargedFigure.caption}
              </p>
            )}
          </div>
        </div>
      )}
      </div>
    </div>
  );
};
