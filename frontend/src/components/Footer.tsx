import React from 'react';
import { Layers, ExternalLink } from 'lucide-react';

export const Footer: React.FC = () => {
  return (
    <footer className="border-t border-[#EAE8E0] bg-[#F5F4EE] py-12 text-[#73766F] text-xs">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <div className="flex flex-col sm:flex-row items-center justify-between gap-6">
          {/* Brand info */}
          <div className="flex items-center gap-3">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-[#626B45]/15 text-[#626B45] border border-[#626B45]/30">
              <Layers className="h-4 w-4" />
            </div>
            <div>
              <p className="font-semibold text-[#252821] text-sm">
                Research<span className="text-[#626B45]">Lens</span>
              </p>
              <p className="text-[11px] text-[#73766F]">
                Academic Document Reader & Grounded RAG Platform
              </p>
            </div>
          </div>

          {/* Architecture badges */}
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="rounded bg-[#FFFFFF] px-2.5 py-1 border border-[#EAE8E0] text-[#252821] font-mono text-[11px]">
              Docling Layout Analysis
            </span>
            <span className="rounded bg-[#FFFFFF] px-2.5 py-1 border border-[#EAE8E0] text-[#252821] font-mono text-[11px]">
              Voyage AI (1024-dim)
            </span>
            <span className="rounded bg-[#FFFFFF] px-2.5 py-1 border border-[#EAE8E0] text-[#252821] font-mono text-[11px]">
              Groq Synthesis
            </span>
            <span className="rounded bg-[#FFFFFF] px-2.5 py-1 border border-[#EAE8E0] text-[#252821] font-mono text-[11px]">
              FastAPI + React
            </span>
          </div>

          {/* Companion Link */}
          <div className="flex items-center gap-4">
            <a
              href="http://localhost:8501"
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-1.5 text-[#252821] hover:text-[#626B45] transition-colors"
            >
              <span>Streamlit UI (Port 8501)</span>
              <ExternalLink className="h-3 w-3 text-[#73766F]" />
            </a>
          </div>
        </div>

        <div className="mt-8 border-t border-[#EAE8E0] pt-6 text-center text-[#73766F] text-[11px]">
          ResearchLens — Grounded academic paper analysis with verified citation provenance. All rights reserved.
        </div>
      </div>
    </footer>
  );
};
