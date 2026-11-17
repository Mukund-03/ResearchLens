import React, { useState, useMemo, useRef, useEffect } from 'react';
import {
  FileText,
  Search,
  ListTree,
  ChevronDown,
  ChevronUp,
  Maximize2,
  X,
  Table,
} from 'lucide-react';
import { PrivateImage } from '../PrivateImage';
import { getFigureImageUrl } from '../../api/client';
import type { DocumentDetail, DocumentElement } from '../../api/client';

interface StructuredReaderViewProps {
  doc: DocumentDetail;
}

export const StructuredReaderView: React.FC<StructuredReaderViewProps> = ({ doc }) => {
  const [selectedType, setSelectedType] = useState<string>('all');
  const [selectedPage, setSelectedPage] = useState<string>('all');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [currentMatchIndex, setCurrentMatchIndex] = useState<number>(0);
  const [showOutlineSidebar, setShowOutlineSidebar] = useState<boolean>(true);
  const [activeSectionId, setActiveSectionId] = useState<string | null>(null);
  const [enlargedFigure, setEnlargedFigure] = useState<{ id: string; caption?: string } | null>(null);

  const elements = useMemo(() => doc.elements || [], [doc.elements]);
  const readerScrollContainerRef = useRef<HTMLDivElement>(null);

  // Extract section headings for outline jumper
  const headings = useMemo(() => {
    return elements.filter((el) => {
      const t = (el.element_type || '').toLowerCase();
      return (t.includes('heading') || t.includes('section')) && el.text && el.text.trim().length > 0;
    });
  }, [elements]);

  // Filter elements by type and page (instant in-memory, no API refetch)
  const filteredElements = useMemo(() => {
    return elements.filter((el: DocumentElement) => {
      // Filter by type
      if (selectedType !== 'all') {
        const elType = (el.element_type || '').toLowerCase();
        if (selectedType === 'heading' && !elType.includes('heading') && !elType.includes('section')) {
          return false;
        }
        if (selectedType === 'paragraph' && !elType.includes('paragraph') && !elType.includes('text')) {
          return false;
        }
        if (selectedType === 'table' && !elType.includes('table')) {
          return false;
        }
        if (selectedType === 'figure' && !elType.includes('figure') && !elType.includes('picture')) {
          return false;
        }
        if (selectedType === 'formula' && !elType.includes('formula') && !elType.includes('math')) {
          return false;
        }
      }

      // Filter by page
      if (selectedPage !== 'all') {
        const pageNum = Number(selectedPage);
        if (el.page_no !== pageNum) {
          return false;
        }
      }

      return true;
    });
  }, [elements, selectedType, selectedPage]);

  // Find search matches
  const searchMatches = useMemo(() => {
    if (!searchTerm.trim()) return [];
    const term = searchTerm.toLowerCase();
    const matches: string[] = [];
    filteredElements.forEach((el) => {
      const textMatch = (el.text || '').toLowerCase().includes(term);
      const captionMatch = (el.caption || '').toLowerCase().includes(term);
      if (textMatch || captionMatch) {
        matches.push(el.id);
      }
    });
    return matches;
  }, [filteredElements, searchTerm]);

  // Reset match index on search change
  useEffect(() => {
    setCurrentMatchIndex(0);
    if (searchMatches.length > 0) {
      scrollToElement(searchMatches[0]);
    }
  }, [searchMatches]);

  const handleNextMatch = () => {
    if (searchMatches.length === 0) return;
    const nextIdx = (currentMatchIndex + 1) % searchMatches.length;
    setCurrentMatchIndex(nextIdx);
    scrollToElement(searchMatches[nextIdx]);
  };

  const handlePrevMatch = () => {
    if (searchMatches.length === 0) return;
    const prevIdx = (currentMatchIndex - 1 + searchMatches.length) % searchMatches.length;
    setCurrentMatchIndex(prevIdx);
    scrollToElement(searchMatches[prevIdx]);
  };

  const scrollToElement = (id: string) => {
    if (!id) return;
    try {
      const el = document.getElementById(id);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'start' });
        el.classList.add('bg-[#E9DFC0]/60');
        setTimeout(() => {
          try {
            el.classList.remove('bg-[#E9DFC0]/60');
          } catch {
            // ignore
          }
        }, 1800);
        setActiveSectionId(id);
      }
    } catch {
      // ignore DOM scroll errors
    }
  };

  // Scroll listener to highlight active section in outline
  useEffect(() => {
    const container = readerScrollContainerRef.current;
    if (!container || headings.length === 0) return;

    let timeoutId: ReturnType<typeof setTimeout> | null = null;
    const handleScroll = () => {
      if (timeoutId) clearTimeout(timeoutId);
      timeoutId = setTimeout(() => {
        try {
          const containerTop = container.scrollTop;
          let currentActive: string | null = null;
          for (const h of headings) {
            if (!h.id) continue;
            const el = document.getElementById(h.id);
            if (el) {
              const offsetTop = el.offsetTop - container.offsetTop;
              if (offsetTop <= containerTop + 150) {
                currentActive = h.id;
              } else {
                break;
              }
            }
          }
          if (currentActive) {
            setActiveSectionId(currentActive);
          }
        } catch {
          // ignore layout measurement errors
        }
      }, 100);
    };

    container.addEventListener('scroll', handleScroll, { passive: true });
    return () => {
      container.removeEventListener('scroll', handleScroll);
      if (timeoutId) clearTimeout(timeoutId);
    };
  }, [headings]);

  // Highlight helper
  const renderHighlightedText = (text: string | null | undefined, term: string) => {
    const safeText = String(text ?? '');
    if (!safeText || !term.trim()) return safeText;
    try {
      const regex = new RegExp(`(${term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')})`, 'gi');
      const parts = safeText.split(regex);
      return parts.map((part, i) =>
        part.toLowerCase() === term.toLowerCase() ? (
          <mark key={i} className="bg-[#E9DFC0] text-[#252821] px-0.5 rounded font-medium">
            {part}
          </mark>
        ) : (
          part
        )
      );
    } catch {
      return safeText;
    }
  };

  return (
    <div className="flex h-full overflow-hidden bg-[#FDFCF8] font-sans">
      {/* Mini Outline Navigation on Left */}
      {showOutlineSidebar && headings.length > 0 && (
        <aside className="w-64 shrink-0 border-r border-[#EAE8E0] bg-[#FFFFFF] flex flex-col h-full overflow-hidden hidden xl:flex">
          <div className="p-3 border-b border-[#EAE8E0] flex items-center justify-between text-xs font-semibold text-[#252821]">
            <div className="flex items-center gap-1.5">
              <ListTree className="w-4 h-4 text-[#626B45]" />
              <span>Section Outline</span>
            </div>
            <button
              onClick={() => setShowOutlineSidebar(false)}
              className="text-[#73766F] hover:text-[#252821] text-[10px] px-1.5 py-0.5 rounded hover:bg-[#F5F4EE] cursor-pointer"
              title="Hide outline sidebar"
            >
              Hide
            </button>
          </div>
          <div className="flex-1 overflow-y-auto p-2 space-y-0.5">
            {headings.map((h, i) => {
              const level = h.level || 2;
              const isActive = activeSectionId === h.id;
              return (
                <button
                  key={h.id || i}
                  onClick={() => scrollToElement(h.id)}
                  className={`w-full text-left text-[11px] py-1.5 px-2 rounded transition-colors block cursor-pointer group ${
                    isActive
                      ? 'bg-[#E9DFC0]/60 text-[#252821] font-bold border-l-2 border-[#626B45]'
                      : 'hover:bg-[#F5F4EE] text-[#57534E] border-l-2 border-transparent'
                  } ${
                    level === 1
                      ? 'font-bold text-[#252821]'
                      : level === 2
                      ? 'pl-3 font-medium'
                      : 'pl-5 text-[#73766F]'
                  }`}
                  title={h.text}
                >
                  <span className="line-clamp-2 leading-snug">{h.text}</span>
                </button>
              );
            })}
          </div>
        </aside>
      )}

      {/* Main Reader View */}
      <div className="flex-1 min-w-0 flex flex-col h-full overflow-hidden">
        {/* Controls Bar */}
        <div className="p-3 border-b border-[#EAE8E0] bg-[#FFFFFF] shrink-0 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2 flex-1 max-w-lg">
            {!showOutlineSidebar && headings.length > 0 && (
              <button
                onClick={() => setShowOutlineSidebar(true)}
                className="flex items-center gap-1 px-2 py-1 rounded bg-[#F5F4EE] text-[#252821] border border-[#EAE8E0] text-xs hover:bg-[#EAE8E0] transition-colors cursor-pointer"
              >
                <ListTree className="w-3.5 h-3.5 text-[#626B45]" />
                <span>Outline</span>
              </button>
            )}

            {/* Search Input with Match Navigation */}
            <div className="relative flex-1 flex items-center">
              <Search className="w-3.5 h-3.5 text-[#73766F] absolute left-2.5" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search text in document..."
                className="w-full bg-[#FDFCF8] border border-[#EAE8E0] focus:border-[#626B45] rounded-md pl-8 pr-16 py-1 text-xs text-[#252821] placeholder-[#73766F] focus:outline-none"
              />
              {searchTerm.trim() && (
                <div className="absolute right-1.5 flex items-center gap-1 text-[11px] font-mono text-[#73766F]">
                  <span>
                    {searchMatches.length > 0 ? `${currentMatchIndex + 1}/${searchMatches.length}` : '0/0'}
                  </span>
                  <button
                    onClick={handlePrevMatch}
                    disabled={searchMatches.length === 0}
                    className="p-0.5 hover:text-[#252821] disabled:opacity-40 cursor-pointer"
                    title="Previous match"
                  >
                    <ChevronUp className="w-3.5 h-3.5" />
                  </button>
                  <button
                    onClick={handleNextMatch}
                    disabled={searchMatches.length === 0}
                    className="p-0.5 hover:text-[#252821] disabled:opacity-40 cursor-pointer"
                    title="Next match"
                  >
                    <ChevronDown className="w-3.5 h-3.5" />
                  </button>
                </div>
              )}
            </div>
          </div>

          <div className="flex items-center gap-2">
            {/* Type Filter */}
            <select
              aria-label="Content type"
              value={selectedType}
              onChange={(e) => setSelectedType(e.target.value)}
              className="bg-[#FDFCF8] border border-[#EAE8E0] rounded-md px-2 py-1 text-xs text-[#252821] focus:outline-none focus:border-[#626B45]"
            >
              <option value="all">All content</option>
              <option value="heading">Headings Only</option>
              <option value="paragraph">Prose Only</option>
              <option value="table">Tables</option>
              <option value="figure">Figures</option>
              <option value="formula">Formulas</option>
            </select>

            {/* Page Filter */}
            <select
              aria-label="Page"
              value={selectedPage}
              onChange={(e) => setSelectedPage(e.target.value)}
              className="bg-[#FDFCF8] border border-[#EAE8E0] rounded-md px-2 py-1 text-xs text-[#252821] focus:outline-none focus:border-[#626B45]"
            >
              <option value="all">All Pages ({doc.page_count})</option>
              {Array.from({ length: doc.page_count }, (_, i) => i + 1).map((p) => (
                <option key={p} value={p}>
                  Page {p}
                </option>
              ))}
            </select>
          </div>
        </div>

        {/* Academic Article Flow */}
        <div ref={readerScrollContainerRef} className="flex-1 overflow-y-auto px-4 py-8 sm:px-12 lg:px-16">
          <div className="max-w-3xl mx-auto bg-[#FFFFFF] p-6 sm:p-10 border border-[#EAE8E0] rounded-xl shadow-2xs [overflow-wrap:anywhere]">
            {/* Document Title Header */}
            <div className="border-b border-[#EAE8E0] pb-6 mb-8 text-center space-y-2">
              <h1 className="text-xl sm:text-2xl font-bold text-[#252821] tracking-tight font-sans">
                {(doc.metadata && (doc.metadata.title || doc.metadata.filename)) || 'Research Paper'}
              </h1>
              {doc.metadata?.authors && doc.metadata.authors.length > 0 && (
                <p className="text-xs text-[#73766F] font-serif">
                  {doc.metadata.authors.join(', ')}
                </p>
              )}
              <div className="flex flex-wrap items-center justify-center gap-3 text-[11px] text-[#73766F] pt-2">
                <span>{doc.page_count} Pages</span>
                <span>·</span>
                <span>{doc.table_count} Tables</span>
                <span>·</span>
                <span>{doc.figure_count} Figures</span>
              </div>
            </div>

            {/* Elements Stream */}
            {filteredElements.length === 0 ? (
              <div className="py-12 text-center text-[#73766F] space-y-1">
                <FileText className="w-8 h-8 text-[#73766F]/40 mx-auto" />
                <p className="text-xs font-semibold text-[#252821]">No elements match filter criteria</p>
                <p className="text-[11px]">Adjust your search query or type filter above.</p>
              </div>
            ) : (
              <div className="space-y-4">
                {filteredElements.map((el: DocumentElement, idx: number) => {
                  const t = (el.element_type || '').toLowerCase();
                  const isHeading = t.includes('heading') || t.includes('section');
                  const isFormula = t.includes('formula') || t.includes('math');
                  const isTable = t.includes('table');
                  const isPicture = t.includes('figure') || t.includes('picture');

                  // Page transition marker
                  const prevPage = idx > 0 ? filteredElements[idx - 1].page_no : null;
                  const isNewPage = prevPage !== null && el.page_no && el.page_no !== prevPage;

                  return (
                    <React.Fragment key={el.id || idx}>
                      {isNewPage && (
                        <div className="flex items-center gap-3 py-6 my-6 text-[10px] font-mono text-[#73766F]">
                          <div className="flex-1 border-t border-[#EAE8E0]" />
                          <span className="px-2 py-0.5 rounded bg-[#F5F4EE] border border-[#EAE8E0]">
                            Page {el.page_no}
                          </span>
                          <div className="flex-1 border-t border-[#EAE8E0]" />
                        </div>
                      )}

                      <div id={el.id} className="transition-colors rounded px-2 py-1">
                        {isHeading ? (
                          <div className="mt-8 mb-3">
                            {el.level === 1 ? (
                              <h2 className="text-lg sm:text-xl font-bold text-[#252821] tracking-tight pb-1.5 border-b border-[#EAE8E0]">
                                {renderHighlightedText(el.text, searchTerm)}
                              </h2>
                            ) : el.level === 2 ? (
                              <h3 className="text-base font-semibold text-[#252821] tracking-tight">
                                {renderHighlightedText(el.text, searchTerm)}
                              </h3>
                            ) : (
                              <h4 className="text-sm font-semibold text-[#626B45]">
                                {renderHighlightedText(el.text, searchTerm)}
                              </h4>
                            )}
                          </div>
                        ) : isFormula ? (
                          <div className="my-4 p-3.5 bg-[#FAF9F5] rounded-lg border border-[#EAE8E0] font-mono text-xs text-[#252821] overflow-x-auto text-center">
                            {renderHighlightedText(el.text, searchTerm)}
                          </div>
                        ) : isTable ? (
                          <div className="my-5 p-4 bg-[#FFFFFF] rounded-xl border border-[#EAE8E0] shadow-2xs space-y-3">
                            <div className="flex items-center justify-between text-[11px] font-mono text-[#73766F]">
                              <span className="font-semibold text-[#626B45] flex items-center gap-1.5">
                                <Table className="w-3.5 h-3.5" />
                                <span>Table</span>
                              </span>
                              {el.page_no && <span>Page {el.page_no}</span>}
                            </div>
                            {el.table_data && el.table_data.columns && (
                              <div className="overflow-x-auto max-h-[300px]">
                                <table className="w-full text-left text-xs border-collapse">
                                  <thead>
                                    <tr className="border-b border-[#EAE8E0] bg-[#FAF9F5]">
                                      {el.table_data.columns.map((col, cIdx) => (
                                        <th key={cIdx} className="py-1.5 px-2.5 font-semibold text-[#252821] font-mono text-[11px]">
                                          {String(col)}
                                        </th>
                                      ))}
                                    </tr>
                                  </thead>
                                  <tbody className="divide-y divide-[#EAE8E0]/60 font-mono text-[11px]">
                                    {el.table_data.rows?.map((row, rIdx) => {
                                      const cells: any[] = Array.isArray(row)
                                        ? row
                                        : (row && typeof row === 'object')
                                        ? el.table_data!.columns.map((col) => (row as Record<string, any>)[col])
                                        : [];
                                      return (
                                        <tr key={rIdx} className="hover:bg-[#FAF9F5]/60">
                                          {cells.map((cell, cIdx) => (
                                            <td key={cIdx} className="py-1.5 px-2.5 text-[#252821] whitespace-nowrap">
                                              {String(cell ?? '')}
                                            </td>
                                          ))}
                                        </tr>
                                      );
                                    })}
                                  </tbody>
                                </table>
                              </div>
                            )}
                            {el.caption && (
                              <p className="text-xs text-[#252821] italic bg-[#FAF9F5] p-2 rounded border border-[#EAE8E0]">
                                {renderHighlightedText(el.caption, searchTerm)}
                              </p>
                            )}
                          </div>
                        ) : isPicture ? (
                          <div className="my-5 p-4 bg-[#FFFFFF] rounded-xl border border-[#EAE8E0] shadow-2xs space-y-3">
                            <div className="flex items-center justify-between text-[11px] font-mono text-[#73766F]">
                              <span className="font-semibold text-[#626B45]">Figure</span>
                              <div className="flex items-center gap-2">
                                {el.page_no && <span>Page {el.page_no}</span>}
                                <button
                                  onClick={() => setEnlargedFigure({ id: el.id, caption: el.caption || el.text })}
                                  className="p-1 hover:text-[#252821] hover:bg-[#F5F4EE] rounded cursor-pointer"
                                  title="Enlarge figure"
                                >
                                  <Maximize2 className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </div>
                            <div className="flex justify-center p-3 bg-[#FDFCF8] rounded-lg border border-[#EAE8E0] overflow-hidden">
                              <PrivateImage
                                src={getFigureImageUrl(doc.document_id, el.id)}
                                alt={el.caption || el.text || 'Figure'}
                                documentId={doc.document_id}
                                revisionId={doc.active_revision_id || 'active'}
                                elementId={el.id}
                                className="max-h-80 w-auto object-contain cursor-pointer transition-transform hover:scale-[1.01]"
                                onClick={() => setEnlargedFigure({ id: el.id, caption: el.caption || el.text })}
                                loading="lazy"
                              />
                            </div>
                            {el.caption && (
                              <p className="text-xs text-[#252821] italic leading-relaxed">
                                {renderHighlightedText(el.caption, searchTerm)}
                              </p>
                            )}
                          </div>
                        ) : (
                          /* Continuous academic prose */
                          <p className="text-xs sm:text-sm text-[#252821] leading-relaxed mb-3.5 font-sans">
                            {renderHighlightedText(el.text, searchTerm)}
                          </p>
                        )}
                      </div>
                    </React.Fragment>
                  );
                })}
              </div>
            )}
          </div>
        </div>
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
              <span className="font-bold text-sm text-[#252821] font-mono">Figure Preview</span>
              <button
                onClick={() => setEnlargedFigure(null)}
                className="p-1.5 text-[#73766F] hover:text-[#252821] rounded-md hover:bg-[#F5F4EE] transition-colors cursor-pointer"
                title="Close modal"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="flex-1 overflow-auto flex items-center justify-center bg-[#FDFCF8] rounded-lg border border-[#EAE8E0] p-4 min-h-[300px]">
              <PrivateImage
                src={getFigureImageUrl(doc.document_id, enlargedFigure.id)}
                alt={enlargedFigure.caption || 'Enlarged figure'}
                documentId={doc.document_id}
                                revisionId={doc.active_revision_id || 'active'}
                elementId={enlargedFigure.id}
                expanded
                loading="eager"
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
export default StructuredReaderView;
