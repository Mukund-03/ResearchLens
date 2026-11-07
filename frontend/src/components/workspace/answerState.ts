import type { RetrievedPassage, SynthesisResponse } from '../../api/client';

export interface AnswerState {
  requestId: number;
  isLoading: boolean;
  synthesis: SynthesisResponse | null;
  evidencePassages: RetrievedPassage[];
  activeCitationId: string | null;
  error: string | null;
  notice: string | null;
}
export const initialAnswerState: AnswerState = {
  requestId: 0, isLoading: false, synthesis: null, evidencePassages: [], activeCitationId: null, error: null, notice: null,
};
export type AnswerAction =
  | { type: 'begin'; requestId: number }
  | { type: 'update'; requestId: number; values: Partial<Omit<AnswerState, 'requestId'>> };

export function answerReducer(state: AnswerState, action: AnswerAction): AnswerState {
  if (action.type === 'begin') return { ...initialAnswerState, requestId: action.requestId, isLoading: true };
  if (action.requestId !== state.requestId) return state;
  return { ...state, ...action.values };
}
