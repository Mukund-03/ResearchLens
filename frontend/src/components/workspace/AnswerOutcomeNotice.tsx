import { AlertCircle } from 'lucide-react';
import type { SynthesisResponse } from '../../api/client';

export function AnswerOutcomeNotice({ answer }: { answer: SynthesisResponse }) {
  if (!answer.is_insufficient_evidence && answer.outcome !== 'partial') return null;
  const contextExhausted = answer.is_insufficient_evidence &&
    Array.isArray(answer.evidence_diagnostics?.parts) &&
    answer.evidence_diagnostics.parts.some(part => part.status === 'budget_excluded');
  return (
    <div className="p-3 bg-[#FFFBEB] border border-[#FDE68A] rounded-md text-[#92400E] text-xs flex items-center gap-2">
      <AlertCircle className="w-4 h-4 shrink-0 text-[#D97706]" />
      <span>{answer.outcome === 'partial'
        ? 'Only part of this question has retained evidence.'
        : contextExhausted
          ? 'The retrieved evidence could not fit the available context budget. Try a narrower question.'
          : 'The retrieved passages do not contain sufficient evidence to fully answer this query.'}</span>
    </div>
  );
}
