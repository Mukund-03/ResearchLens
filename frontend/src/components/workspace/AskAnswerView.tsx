import { AnswerOutcomeNotice } from './AnswerOutcomeNotice';
import React, { useState, useRef, useReducer, useEffect } from 'react';
import {
  Send,
  BookOpen,
  AlertCircle,
  HelpCircle,
  Info,
  FileText,
} from 'lucide-react';
import {
  searchEvidence,
  synthesizeAnswer,
} from '../../api/client';
import { userError } from '../../api/errors';
import type { GroundedCitation } from '../../api/client';

import { CitationChips } from './CitationChips';
import { answerReducer, initialAnswerState } from './answerState';
import { useAuth } from '../../auth/AuthProvider';
import { getCachedRagState, setCachedRagState } from '../../cache/documentCache';

interface AskAnswerViewProps {
  documentId: string;
  documentFilename: string;
  revisionId?: string;
}

export const AskAnswerView: React.FC<AskAnswerViewProps> = (props) => {
  const { session, account } = useAuth();
  const userId = account?.user_id || session?.user?.id || 'anonymous';
  return <AskAnswerSession key={JSON.stringify([userId, props.documentId, props.revisionId || 'active'])} {...props} />;
};

const AskAnswerSession: React.FC<AskAnswerViewProps> = ({
  documentId,
  documentFilename,
  revisionId,
}) => {
  const { session, account } = useAuth();
  const effectiveUserId = account?.user_id || session?.user?.id || 'anonymous';
  const effectiveRevisionId = revisionId || 'active';

  const cachedRag = getCachedRagState(effectiveUserId, documentId, effectiveRevisionId);

  const [selectedPane, setSelectedPane] = useState<'answer' | 'sources'>('answer');
  const [question, setQuestion] = useState(() => cachedRag?.question ?? '');
  const [topK, setTopK] = useState(() => cachedRag?.topK ?? 5);
  const initialAnswer = cachedRag?.answerState
    ? {
        ...initialAnswerState,
        ...cachedRag.answerState,
        isLoading: false,
        evidencePassages: Array.isArray(cachedRag.answerState.evidencePassages)
          ? cachedRag.answerState.evidencePassages
          : [],
      }
    : initialAnswerState;
  const [answerState, dispatch] = useReducer(answerReducer, initialAnswer);
  const {
    isLoading = false,
    synthesis = null,
    evidencePassages = [],
    activeCitationId = null,
    error = null,
    notice = null,
  } = answerState || {};
  const requestSequence = useRef(0);
  const pending = useRef(false);
  useEffect(() => () => { requestSequence.current += 1; pending.current = false; }, []);

  // Synchronize state changes to cache whenever question, topK, or answer changes
  useEffect(() => {
    setCachedRagState(effectiveUserId, documentId, effectiveRevisionId, {
      question,
      topK,
      answerState: {
        synthesis,
        evidencePassages,
        activeCitationId,
        error,
        notice,
      },
    });
  }, [effectiveUserId, documentId, effectiveRevisionId, question, topK, synthesis, evidencePassages, activeCitationId, error, notice]);

  const evidenceContainerRef = useRef<HTMLDivElement>(null);

  const sampleQuestions = [
    'What is the primary contribution of this research?',
    'What methodology or algorithm is proposed?',
    'What are the key experimental results and metrics?',
    'What baseline models or benchmarks were evaluated?',
  ];

  const scrollToEvidence = (chunkId: string) => {
    setSelectedPane('sources');
    dispatch({ type: 'update', requestId: requestSequence.current, values: { activeCitationId: chunkId } });
    setTimeout(() => {
      try {
        const el = document.getElementById(`evidence-${chunkId}`);
        if (el) {
          el.scrollIntoView({ behavior: 'smooth', block: 'center' });
          el.classList.add('ring-2', 'ring-[#626B45]', 'bg-[#E9DFC0]/70');
          setTimeout(() => {
            try {
              el.classList.remove('bg-[#E9DFC0]/70');
            } catch {
              // ignore
            }
          }, 1800);
        }
      } catch {
        // ignore scroll error
      }
    }, 50);
  };

  const handleAsk = async (queryToSubmit?: string) => {
    const q = (queryToSubmit ?? question).trim();
    if (!q || pending.current) return;
    pending.current = true;
    const requestId = ++requestSequence.current;
    const current = () => requestSequence.current === requestId;
    const update = (values: Partial<typeof answerState>) => {
      if (current()) dispatch({ type: 'update', requestId, values });
    };
    const finish = () => { if (current()) { pending.current = false; update({ isLoading: false }); } };
    dispatch({ type: 'begin', requestId });

    setSelectedPane('answer');
    try {
      const resp = await synthesizeAnswer(documentId, q, topK);
      update({ synthesis: resp, evidencePassages: resp.retrieved_passages });
    } catch (failure: unknown) {
      if (!current()) return;
      update({ error: userError(failure, "We couldn't prepare an answer. Try a more specific question.") });
      try {
        const sources = await searchEvidence(documentId, q, topK);
        update({ synthesis: null, evidencePassages: sources.results, notice: sources.retrieval_diagnostics?.degraded
          ? 'Some search capabilities are temporarily unavailable. You can still review these passages.'
          : 'You can still explore the supporting passages below.' });
        if (current() && sources.results.length) setSelectedPane('sources');
      } catch { /* Preserve the original error and the failed outcome. */ }
    } finally { finish(); }

  };

  return (
    <div className="flex flex-col h-full p-4 sm:p-6 space-y-4 overflow-hidden">
      {/* Compact Query Bar Header */}
      <div className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg p-3.5 shadow-2xs space-y-2.5 shrink-0">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            handleAsk();
          }}
          className="flex flex-col sm:flex-row items-center gap-2"
        >
          <div className="relative flex-1 w-full">
            <input
              type="text"
              value={question}
              onChange={(e) => {
                const nextQ = e.target.value;
                setQuestion(nextQ);
                setCachedRagState(effectiveUserId, documentId, effectiveRevisionId, {
                  question: nextQ,
                  topK,
                  answerState: {
                    synthesis,
                    evidencePassages,
                    activeCitationId,
                    error,
                    notice,
                  },
                });
              }}
              aria-label="Question about this paper" placeholder="Ask about the methods, results, or limitations…"
              className="w-full bg-[#FDFCF8] border border-[#EAE8E0] focus:border-[#626B45] rounded-md py-2 px-3 text-xs text-[#252821] placeholder-[#73766F] focus:outline-none focus:ring-1 focus:ring-[#626B45]"
              disabled={isLoading}
            />
          </div>

          <div className="flex items-center gap-2 w-full sm:w-auto">
            <details className="text-xs text-academic-secondary"><summary className="cursor-pointer py-2">Advanced settings</summary>            <div className="flex items-center gap-1.5 bg-[#FDFCF8] border border-[#EAE8E0] px-2.5 py-1.5 rounded-md text-xs text-[#73766F]">
              <label htmlFor="passage-count">Passages to consider</label>
              <select id="passage-count"
                disabled={isLoading}
                value={topK}
                onChange={(e) => {
                  const nextTopK = Number(e.target.value);
                  setTopK(nextTopK);
                  setCachedRagState(effectiveUserId, documentId, effectiveRevisionId, {
                    question,
                    topK: nextTopK,
                    answerState: {
                      synthesis,
                      evidencePassages,
                      activeCitationId,
                      error,
                      notice,
                    },
                  });
                }}
                className="bg-transparent text-[#252821]  text-xs focus:outline-none cursor-pointer"
              >
                <option value={3}>3</option>
                <option value={5}>5</option>
                <option value={8}>8</option>
                <option value={10}>10</option>
              </select>
            </div></details>

            <button
              type="submit"
              disabled={isLoading || !question.trim()}
              className="flex items-center justify-center gap-1.5 px-4 py-2 bg-[#626B45] hover:bg-[#505738] disabled:bg-[#F5F4EE] disabled:text-[#73766F] disabled:cursor-not-allowed text-white text-xs font-semibold rounded-md shadow-2xs transition-all whitespace-nowrap cursor-pointer"
            >
              {isLoading ? (
                <>
                  <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
                  <span>Preparing answer…</span>
                </>
              ) : (
                <>
                  <Send className="w-3.5 h-3.5" />
                  <span>Ask question</span>
                </>
              )}
            </button>
          </div>
        </form>

        {/* Suggested Questions */}
        <details className="sm:hidden text-xs text-academic-secondary"><summary className="cursor-pointer py-2">Suggested questions</summary><div className="flex flex-col gap-2 pt-2">{sampleQuestions.map(sq => <button key={sq} disabled={isLoading} className="text-left rounded-md border border-academic-border bg-academic-muted px-3 py-2" onClick={event => { event.currentTarget.closest('details')?.removeAttribute('open'); setQuestion(sq); void handleAsk(sq); }}>{sq}</button>)}</div></details>
        <div className="hidden sm:flex items-center gap-1.5 flex-wrap pt-0.5">
          <span className="text-[11px] text-[#73766F] font-medium">Suggested:</span>
          {sampleQuestions.map((sq, idx) => (
            <button
              key={idx}
              disabled={isLoading}
              onClick={() => {
                setQuestion(sq);
                setCachedRagState(effectiveUserId, documentId, effectiveRevisionId, {
                  question: sq,
                  topK,
                  answerState: {
                    synthesis,
                    evidencePassages,
                    activeCitationId,
                    error,
                    notice,
                  },
                });
                handleAsk(sq);
              }}
              className="text-[11px] px-2 py-0.5 rounded bg-[#F5F4EE] hover:bg-[#E9DFC0]/60 text-[#252821] border border-[#EAE8E0] transition-colors cursor-pointer"
            >
              {sq}
            </button>
          ))}
        </div>
      </div>

      {/* Notices & Banners */}
      {notice && (
        <div className="flex items-start gap-2 p-2.5 bg-[#FFFBEB] border border-[#FDE68A] rounded-md text-[#92400E] text-xs shrink-0">
          <Info className="w-4 h-4 text-[#D97706] shrink-0 mt-0.5" />
          <div>{notice}</div>
        </div>
      )}

      {error && (
        <div className="flex items-start gap-2 p-2.5 bg-[#FEF2F2] border border-[#FCA5A5] rounded-md text-[#991B1B] text-xs shrink-0">
          <AlertCircle className="w-4 h-4 text-[#DC2626] shrink-0 mt-0.5" />
          <div className="space-y-0.5">
            <div className="font-semibold">Notice</div>
            <div>{error}</div>
          </div>
        </div>
      )}

      <div className="flex lg:hidden gap-2" role="tablist" aria-label="Answer and sources">
        {(['answer', 'sources'] as const).map(pane => <button key={pane} role="tab" aria-selected={selectedPane === pane} onClick={() => setSelectedPane(pane)} className={selectedPane === pane ? 'primary-button flex-1' : 'product-link flex-1'}>{pane === 'answer' ? 'Answer' : `Sources (${evidencePassages.length})`}</button>)}
      </div>
      {/* Genuine Desktop Split Layout (45% Evidence Left, 55% Synthesis Right) */}
      <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-5 min-h-0 overflow-hidden">
        
        {/* Left Column (~42-45%): Supporting Evidence Passages */}
        <div className={`lg:col-span-5 min-h-0 lg:flex flex-col h-full overflow-hidden bg-white border border-academic-border rounded-xl ${selectedPane === 'sources' ? 'flex' : 'hidden'}`}>
          {/* Column Header */}
          <div className="p-3 border-b border-[#EAE8E0] bg-[#FDFCF8] flex items-center justify-between shrink-0">
            <div className="flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-[#626B45]" />
              <h2 className="text-xs font-bold uppercase tracking-wider text-[#252821]">
                Sources & Passages ({evidencePassages?.length ?? 0})
              </h2>
            </div>

          </div>

          {/* Passages Scroll Stream */}
          <div
            ref={evidenceContainerRef}
            className="flex-1 overflow-y-auto p-3.5 space-y-3"
          >
            {(!evidencePassages || evidencePassages.length === 0) ? (
              <div className="p-8 text-center text-[#73766F] space-y-2">
                <FileText className="w-7 h-7 text-[#73766F]/50 mx-auto" />
                <p className="text-xs font-medium text-[#252821]">Your sources will appear here</p>
                <p className="text-[11px] text-[#73766F]">
                  Ask a question to find supporting passages and their locations in this paper.
                </p>
              </div>
            ) : (
              evidencePassages.map((passage, idx) => {
                const isSelected = activeCitationId === passage.chunk_id;
                return (
                  <div
                    key={passage.chunk_id || idx}
                    id={`evidence-${passage.chunk_id}`}
                    role="button" tabIndex={0} aria-label={`Inspect source on page ${passage.page_no || 'unknown'}`}
                    onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); scrollToEvidence(passage.chunk_id); } }}
                    onClick={() => dispatch({ type: 'update', requestId: requestSequence.current, values: { activeCitationId: passage.chunk_id } })}
                    className={`p-3.5 rounded-md border text-xs transition-all cursor-pointer ${
                      isSelected
                        ? 'border-[#626B45] bg-[#F7F3E8] ring-1 ring-[#626B45]'
                        : 'border-[#EAE8E0] bg-[#FFFFFF] hover:border-[#626B45]/50'
                    }`}
                  >
                    <div className="flex items-center justify-between text-[11px] text-[#73766F] mb-1.5 ">
                      <div className="flex items-center gap-1.5 truncate">

                        {(
                          <span className="text-[#252821] font-medium">{passage.page_numbers?.length ? `Pages ${passage.page_numbers.join(', ')}` : passage.page_no ? `Page ${passage.page_no}` : 'Location unknown'}</span>
                        )}
                        {passage.section_heading && (
                          <span className="text-[#73766F] truncate max-w-[130px]" title={passage.section_heading}>
                            · {passage.section_heading}
                          </span>
                        )}
                      </div>

                    </div>

                    <p className="text-[#252821] text-sm leading-relaxed whitespace-pre-wrap font-sans break-words">
                      {passage.text}
                    </p>

                    <div className="mt-2.5 pt-2 border-t border-[#EAE8E0]/70 flex items-center justify-between text-[10px] text-[#73766F] ">
                      <span className="truncate max-w-44" title={documentFilename}>{documentFilename}</span>
                      {isSelected ? (
                        <span className="px-1.5 py-0.5 rounded bg-[#626B45] text-white font-semibold text-[10px]">
                          Active Citation
                        </span>
                      ) : (
                        <span className="text-[#73766F]/60 text-[10px]">Click to inspect</span>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Right Column (~55-58%): Answer */}
        <div className={`lg:col-span-7 min-h-0 lg:flex flex-col h-full overflow-hidden bg-white border border-academic-border rounded-xl ${selectedPane === 'answer' ? 'flex' : 'hidden'}`}>
          {/* Column Header */}
          <div className="p-3 border-b border-[#EAE8E0] bg-[#FDFCF8] flex items-center justify-between shrink-0">
            <div className="flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-[#626B45]"></span>
              <h2 className="text-xs font-bold uppercase tracking-wider text-[#252821]">
                Answer
              </h2>
            </div>
            <div className="flex items-center gap-2 text-[11px] text-[#73766F] ">

              {synthesis?.citations && synthesis.citations.length > 0 && (
                <span className="bg-[#E9DFC0]/60 text-[#252821] border border-[#EAE8E0] px-2 py-0.5 rounded font-medium">
                  {synthesis.citations.length} sources cited
                </span>
              )}
            </div>
          </div>

          {/* Answer Scroll Stream */}
          <div className="flex-1 overflow-y-auto p-4 sm:p-5 space-y-4">
            {isLoading ? (
              <div className="h-full flex flex-col items-center justify-center text-center space-y-3 py-16">
                <div className="w-8 h-8 rounded-full border-2 border-[#626B45] border-t-transparent animate-spin"></div>
                <div className="space-y-1">
                  <p className="text-xs font-semibold text-[#252821]">
                    Preparing your answer
                  </p>
                  <p className="text-[11px] text-[#73766F]">
                    Finding relevant passages and checking their references…
                  </p>
                </div>
              </div>
            ) : synthesis ? (
              <div className="space-y-4">
                {/* Insufficient Evidence Warning */}
                <AnswerOutcomeNotice answer={synthesis} />

                {/* Synthesis Answer Text */}
                <div className="text-[#252821] text-sm leading-relaxed whitespace-pre-wrap font-sans">
                  {synthesis.answer_text.split(/(\[\d+\])/g).map((part: string,index: number) => {
                    const citation = synthesis.citations.find((item: GroundedCitation) => part === `[${item.citation_id}]`);
                    return citation ? <button key={index} aria-label={`Open source ${citation.citation_id}`} className="inline text-academic-olive underline font-semibold" onClick={() => scrollToEvidence(citation.chunk_id)}>{part}</button> : part;
                  })}
                </div>

                {/* Interactive Citation Chips */}
                {Boolean(synthesis?.citations && synthesis.citations.length > 0) && (
                  <div className="pt-3 border-t border-[#EAE8E0] space-y-2">
                    <div className="text-[10px] font-semibold text-[#73766F] uppercase tracking-wider ">
                      Select a citation to open its passage:
                    </div>
                    <CitationChips citations={synthesis.citations} activeCitationId={activeCitationId} onSelect={scrollToEvidence} />
                  </div>
                )}
              </div>
            ) : (
              <div className="h-full flex flex-col items-center justify-center text-center p-8 space-y-3">
                <div className="w-10 h-10 rounded-full bg-[#F5F4EE] flex items-center justify-center text-[#626B45]">
                  <HelpCircle className="w-5 h-5" />
                </div>
                <div className="space-y-1 max-w-sm">
                  <h4 className="text-xs font-semibold text-[#252821]">
                    {error ? 'No answer available yet' : 'What would you like to understand?'}
                  </h4>
                  <p className="text-[11px] text-[#73766F] leading-relaxed">
                    {error ? 'Please try again. You can review any available sources while the answer is unavailable.' : 'Ask about the methods, findings, or limitations. Read the answer and check its sources in the paper.'}
                  </p>
                </div>
              </div>
            )}
          </div>
        </div>

      </div>
    </div>
  );
};
