import React, { useState, useMemo } from 'react';
import {
  FileText,
  Search,
  ListTree,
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
  const [showOutlineSidebar, setShowOutlineSidebar] = useState<boolean>(true);

  const elements = useMemo(() => doc.elements || [], [doc.elements]);

  // Extract section headings for quick jumper
  const headings = useMemo(() => {
    return elements.filter((el) => {
      const t = (el.element_type || '').toLowerCase();
      return t.includes('heading') || t.includes('section');
    });
  }, [elements]);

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

      // Filter by search text
      if (searchTerm.trim()) {
        const term = searchTerm.toLowerCase();
        const textMatch = (el.text || '').toLowerCase().includes(term);
        const captionMatch = (el.caption || '').toLowerCase().includes(term);
        if (!textMatch && !captionMatch) return false;
      }

      return true;
    });
  }, [elements, selectedType, selectedPage, searchTerm]);

  const scrollToElement = (id: string) => {
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: 'smooth', block: 'start' });
      el.classList.add('bg-[#E9DFC0]/50');
      setTimeout(() => {
        el.classList.remove('bg-[#E9DFC0]/50');
      }, 1500);
    }
  };

  return (
    <div className="flex h-full overflow-hidden bg-[#FDFCF8]">
      {/* Mini Outline Navigation on Left */}
      {showOutlineSidebar && headings.length > 0 && (
        <aside className="w-56 shrink-0 border-r border-[#EAE8E0] bg-[#FFFFFF] flex flex-col h-full overflow-hidden hidden md:flex">
          <div className="p-3 border-b border-[#EAE8E0] flex items-center justify-between text-xs font-semibold text-[#252821]">
            <div className="flex items-center gap-1.5">
              <ListTree className="w-4 h-4 text-[#626B45]" />
              <span>Section Outline</span>
            </div>
            <button
              onClick={() => setShowOutlineSidebar(false)}
              className="text-[#73766F] hover:text-[#252821] text-[10px] px-1 rounded hover:bg-[#F5F4EE]"
              title="Hide outline sidebar"
            >
              Hide
            </button>
          </div>
          <div className="flex-1 overflow-y-auto p-2 space-y-0.5">
            {headings.map((h, i) => {
              const level = h.level || 2;
              return (
                <button
                  key={h.id || i}
                  onClick={() => scrollToElement(h.id)}
                  className={`w-full text-left text-[11px] py-1 px-2 rounded hover:bg-[#F5F4EE] transition-colors truncate block ${
                    level === 1
                      ? 'font-bold text-[#252821]'
                      : level === 2
                      ? 'pl-3 font-medium text-[#252821]'
                      : 'pl-5 text-[#73766F]'
                  }`}
                  title={h.text}
                >
                  {h.text}
                </button>
              );
            })}
          </div>
        </aside>
      )}

      {/* Main Reader View */}
      <div className="flex-1 flex flex-col h-full overflow-hidden">
        {/* Controls Bar */}
        <div className="p-3 border-b border-[#EAE8E0] bg-[#FFFFFF] shrink-0 flex flex-wrap items-center justify-between gap-3 text-xs">
          <div className="flex items-center gap-2 flex-1 max-w-md">
            {!showOutlineSidebar && headings.length > 0 && (
              <button
                onClick={() => setShowOutlineSidebar(true)}
                className="flex items-center gap-1 px-2 py-1 rounded bg-[#F5F4EE] text-[#252821] border border-[#EAE8E0] text-xs hover:bg-[#EAE8E0] transition-colors"
              >
                <ListTree className="w-3.5 h-3.5 text-[#626B45]" />
                <span>Outline</span>
              </button>
            )}

            {/* Search Input */}
            <div className="relative flex-1">
              <Search className="w-3.5 h-3.5 text-[#73766F] absolute left-2.5 top-2" />
              <input
                type="text"
                value={searchTerm}
                onChange={(e) => setSearchTerm(e.target.value)}
                placeholder="Search text in document..."
                className="w-full bg-[#FDFCF8] border border-[#EAE8E0] focus:border-[#626B45] rounded-md pl-8 pr-2.5 py-1 text-xs text-[#252821] placeholder-[#73766F] focus:outline-none"
              />
            </div>
          </div>

          <div className="flex items-center gap-2">
            {/* Type Filter */}
            <select
              value={selectedType}
              onChange={(e) => setSelectedType(e.target.value)}
              className="bg-[#FDFCF8] border border-[#EAE8E0] rounded-md px-2 py-1 text-xs text-[#252821] focus:outline-none focus:border-[#626B45]"
            >
              <option value="all">All Elements</option>
              <option value="heading">Headings Only</option>
              <option value="paragraph">Prose Only</option>
              <option value="table">Tables</option>
              <option value="figure">Figures</option>
              <option value="formula">Formulas</option>
            </select>

            {/* Page Filter */}
            <select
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

        {/* Academic Article Flow (Clean Continuous Reading Column) */}
        <div className="flex-1 overflow-y-auto px-4 py-8 sm:px-12 lg:px-16">
          <div className="max-w-3xl mx-auto bg-[#FFFFFF] p-6 sm:p-10 border border-[#EAE8E0] rounded-lg shadow-2xs">
            {/* Document Title Header */}
            <div className="border-b border-[#EAE8E0] pb-6 mb-8 text-center space-y-2">
              <h1 className="text-xl sm:text-2xl font-bold text-[#252821] tracking-tight font-sans">
                {doc.metadata.title || doc.metadata.filename}
              </h1>
              {doc.metadata.authors && doc.metadata.authors.length > 0 && (
                <p className="text-xs text-[#73766F] font-serif">
                  {doc.metadata.authors.join(', ')}
                </p>
              )}
              <div className="flex items-center justify-center gap-3 text-[11px] text-[#73766F] font-mono pt-2">
                <span>{doc.page_count} Pages</span>
                <span>•</span>
                <span>{doc.element_count} Elements</span>
                <span>•</span>
                <span>{doc.table_count} Tables</span>
                <span>•</span>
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
              <div className="prose max-w-none">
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

                      <div id={el.id} className="transition-colors rounded px-1.5 py-0.5">
                        {isHeading ? (
                          <div className="mt-7 mb-3">
                            {el.level === 1 ? (
                              <h2 className="text-lg font-bold text-[#252821] tracking-tight pb-1 border-b border-[#EAE8E0]">
                                {el.text}
                              </h2>
                            ) : el.level === 2 ? (
                              <h3 className="text-base font-semibold text-[#252821] tracking-tight">
                                {el.text}
                              </h3>
                            ) : (
                              <h4 className="text-sm font-semibold text-[#626B45]">
                                {el.text}
                              </h4>
                            )}
                          </div>
                        ) : isFormula ? (
                          <div className="my-4 p-3 bg-[#F5F4EE] rounded border border-[#EAE8E0] font-mono text-xs text-[#252821] overflow-x-auto text-center">
                            {el.text}
                          </div>
                        ) : isTable ? (
                          <div className="my-4 p-3.5 bg-[#FDFCF8] rounded-md border border-[#EAE8E0] space-y-2">
                            <div className="flex items-center justify-between text-[11px] font-mono text-[#73766F]">
                              <span className="font-semibold text-[#626B45]">Table Element</span>
                              {el.page_no && <span>Page {el.page_no}</span>}
                            </div>
                            <p className="text-xs text-[#252821]">{el.caption || el.text}</p>
                          </div>
                        ) : isPicture ? (
                          <div className="my-4 p-3.5 bg-[#FDFCF8] rounded-md border border-[#EAE8E0] space-y-2">
                            <div className="flex items-center justify-between text-[11px] font-mono text-[#73766F]">
                              <span className="font-semibold text-[#626B45]">Figure Element</span>
                              {el.page_no && <span>Page {el.page_no}</span>}
                            </div>
                            {el.has_image && (
                              <div className="flex justify-center p-2 bg-[#FFFFFF] rounded border border-[#EAE8E0] overflow-hidden">
                                <PrivateImage
                                  src={getFigureImageUrl(doc.document_id, el.id)}
                                  alt={el.caption || el.text || 'Figure'}
                                  className="max-h-72 object-contain"
                                  loading="lazy"
                                />
                              </div>
                            )}
                            <p className="text-xs text-[#252821] italic">{el.caption || el.text}</p>
                          </div>
                        ) : (
                          /* Normal academic prose paragraph (NO card, clean flow) */
                          <p className="text-xs sm:text-sm text-[#252821] leading-relaxed mb-3.5 font-sans">
                            {el.text}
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
    </div>
  );
};
