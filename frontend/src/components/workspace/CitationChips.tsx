import type { GroundedCitation } from '../../api/client';

interface CitationChipsProps {
  citations: GroundedCitation[];
  activeCitationId: string | null;
  onSelect: (chunkId: string) => void;
}

export function CitationChips({ citations = [], activeCitationId, onSelect }: CitationChipsProps) {
  return (
    <div className="flex flex-wrap gap-2">
      {(citations || []).map((c) => {
        const isSelected = activeCitationId === c.chunk_id;
        return (
          <button
            key={c.citation_id}
            onClick={() => onSelect(c.chunk_id)}
            className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs border transition-all cursor-pointer ${
              isSelected
                ? 'bg-[#626B45] text-white border-[#626B45] font-semibold shadow-2xs'
                : 'bg-[#F5F4EE] border-[#EAE8E0] text-[#252821] hover:border-[#626B45]'
            }`}
          >
            <span className="font-mono font-bold">[{c.citation_id}]</span>
            <span>Page {Array.isArray(c.page_numbers) ? c.page_numbers.join(', ') : (c.page_numbers || 'N/A')}</span>
            {c.section_heading && <span className="opacity-80 max-w-[130px] truncate">• {c.section_heading}</span>}
          </button>
        );
      })}
    </div>
  );
}
