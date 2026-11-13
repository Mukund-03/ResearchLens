import React from 'react';
import { 
  MessageSquareQuote, 
  Table2, 
  BarChart3,
  BookmarkCheck,
  Compass
} from 'lucide-react';

export const FeatureSections: React.FC = () => {
  return (
    <section className="relative z-10 py-20 bg-[#FDFCF8] border-t border-[#EAE8E0]">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 space-y-20">
        
        {/* Section Header */}
        <div className="text-center max-w-3xl mx-auto space-y-3">
          <h2 className="text-xs font-semibold uppercase tracking-widest text-[#626B45] font-mono">
            Scientific Document Architecture
          </h2>
          <p className="text-2xl sm:text-3xl font-bold tracking-tight text-[#252821]">
            Beyond simple text dumps: layout-aware parsing and rigorous provenance.
          </p>
          <p className="text-sm text-[#73766F] leading-relaxed">
            Engineered specifically to solve multi-column reading order, section hierarchy, complex tables, and citation verification in IEEE, ACM, Springer, and arXiv publications.
          </p>
        </div>

        {/* Feature Grid: 4 Core Pillars */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
          
          {/* Pillar 1: Evidence-Grounded Research Q&A */}
          <div className="rounded-lg border border-[#EAE8E0] bg-[#FFFFFF] p-7 hover:border-[#626B45]/50 transition-colors shadow-2xs">
            <div className="flex h-11 w-11 items-center justify-center rounded-md bg-[#F5F4EE] text-[#626B45] border border-[#EAE8E0] mb-5">
              <MessageSquareQuote className="h-5 w-5" />
            </div>
            <h3 className="text-base font-bold text-[#252821] mb-2">
              1. Evidence-Grounded Research Q&A
            </h3>
            <p className="text-xs text-[#73766F] mb-5 leading-relaxed">
              Synthesize factual answers to complex research queries strictly anchored to retrieved evidence passages. Uses application-verified numeric bracket citations with provenance.
            </p>
            <ul className="space-y-2 text-xs text-[#252821]">
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Strict factual grounding with explicit refusal when evidence is absent</span>
              </li>
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Application-resolved citations linking claims to exact page & section coordinates</span>
              </li>
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>High-dimensional Jina AI vector retrieval with cosine similarity scoring</span>
              </li>
            </ul>
          </div>

          {/* Pillar 2: Structured Reading & Navigation */}
          <div className="rounded-lg border border-[#EAE8E0] bg-[#FFFFFF] p-7 hover:border-[#626B45]/50 transition-colors shadow-2xs">
            <div className="flex h-11 w-11 items-center justify-center rounded-md bg-[#F5F4EE] text-[#626B45] border border-[#EAE8E0] mb-5">
              <Compass className="h-5 w-5" />
            </div>
            <h3 className="text-base font-bold text-[#252821] mb-2">
              2. Structured Paper Reading & Navigation
            </h3>
            <p className="text-xs text-[#73766F] mb-5 leading-relaxed">
              Docling layout analysis distinguishes multi-column prose, front-matter abstracts, headers, footnotes, and formulas, preserving human reading sequence.
            </p>
            <ul className="space-y-2 text-xs text-[#252821]">
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Page 1 multi-column title, authors, and abstract reading order normalization</span>
              </li>
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Hierarchical document outline tree generated directly from headings</span>
              </li>
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Clean continuous academic typography without artificial borders around paragraphs</span>
              </li>
            </ul>
          </div>

          {/* Pillar 3: Tables, Figures & Insights */}
          <div className="rounded-lg border border-[#EAE8E0] bg-[#FFFFFF] p-7 hover:border-[#626B45]/50 transition-colors shadow-2xs">
            <div className="flex h-11 w-11 items-center justify-center rounded-md bg-[#F5F4EE] text-[#626B45] border border-[#EAE8E0] mb-5">
              <Table2 className="h-5 w-5" />
            </div>
            <h3 className="text-base font-bold text-[#252821] mb-2">
              3. Tables, Figures & Document Insights
            </h3>
            <p className="text-xs text-[#73766F] mb-5 leading-relaxed">
              Extract tabular datasets into structured schemas and inspect extracted figures with their genuine captions and page locations.
            </p>
            <ul className="space-y-2 text-xs text-[#252821]">
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Tabular grid extraction into structured Pandas DataFrames with CSV downloads</span>
              </li>
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Extracted figures rendered directly with zoom modal and coordinate provenance</span>
              </li>
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Markdown table representations formatted for easy copying into notes</span>
              </li>
            </ul>
          </div>

          {/* Pillar 4: Retrieval Evaluation Benchmark */}
          <div className="rounded-lg border border-[#EAE8E0] bg-[#FFFFFF] p-7 hover:border-[#626B45]/50 transition-colors shadow-2xs">
            <div className="flex h-11 w-11 items-center justify-center rounded-md bg-[#F5F4EE] text-[#626B45] border border-[#EAE8E0] mb-5">
              <BarChart3 className="h-5 w-5" />
            </div>
            <h3 className="text-base font-bold text-[#252821] mb-2">
              4. Empirical Retrieval Evaluation
            </h3>
            <p className="text-xs text-[#73766F] mb-5 leading-relaxed">
              Review passage relevance and judgment coverage, with precision and reciprocal rank calculated from fully judged candidates.
            </p>
            <ul className="space-y-2 text-xs text-[#252821]">
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Automated generation of draft evaluation queries from document sections</span>
              </li>
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Precision@K and MRR, with complete gold judgments required for offline recall and NDCG benchmarks</span>
              </li>
              <li className="flex items-start gap-2">
                <BookmarkCheck className="h-4 w-4 text-[#626B45] shrink-0 mt-0.5" />
                <span>Dataset import and export via standard CSV format</span>
              </li>
            </ul>
          </div>

        </div>
      </div>
    </section>
  );
};
