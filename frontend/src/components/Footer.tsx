import React from 'react';
import { Layers } from 'lucide-react';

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
                A focused workspace for research
              </p>
            </div>
          </div>

          {/* Architecture badges */}
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <span className="rounded bg-[#FFFFFF] px-2.5 py-1 border border-[#EAE8E0] text-[#252821] font-mono text-[11px]">
              Structured reading
            </span>
            <span className="rounded bg-[#FFFFFF] px-2.5 py-1 border border-[#EAE8E0] text-[#252821] font-mono text-[11px]">
              Tables & figures
            </span>
            <span className="rounded bg-[#FFFFFF] px-2.5 py-1 border border-[#EAE8E0] text-[#252821] font-mono text-[11px]">
              Answers with sources
            </span>
            <span className="rounded bg-[#FFFFFF] px-2.5 py-1 border border-[#EAE8E0] text-[#252821] font-mono text-[11px]">
              Private paper library
            </span>
          </div>

        </div>

        <div className="mt-8 border-t border-[#EAE8E0] pt-6 text-center text-[#73766F] text-[11px]">
          ResearchLens — Research understanding, supported by original sources. All rights reserved.
        </div>
      </div>
    </footer>
  );
};
