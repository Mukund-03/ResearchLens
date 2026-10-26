import React, { useState, useRef } from 'react';
import {
  Send,
  BookOpen,
  AlertCircle,
  HelpCircle,
  Hash,
  Info,
  FileText,
} from 'lucide-react';
import {
  searchEvidence,
  synthesizeAnswer,
} from '../../api/client';
import type {
  SynthesisResponse,
  RetrievedPassage,
  GroundedCitation,
  SystemStatus,
} from '../../api/client';

interface AskAnswerViewProps {
  documentId: string;
  documentFilename: string;
  systemStatus: SystemStatus | null;
}

export const AskAnswerView: React.FC<AskAnswerViewProps> = ({
  documentId,
  documentFilename,
  systemStatus,
}) => {
  const [question, setQuestion] = useState('');
  const [topK, setTopK] = useState(5);
  const [isLoading, setIsLoading] = useState(false);
  const [synthesis, setSynthesis] = useState<SynthesisResponse | null>(null);
  const [evidencePassages, setEvidencePassages] = useState<RetrievedPassage[]>([]);
  const [activeCitationId, setActiveCitationId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const evidenceContainerRef = useRef<HTMLDivElement>(null);

  const sampleQuestions = [
    'What is the primary contribution of this research?',
    'What methodology or algorithm is proposed?',
    'What are the key experimental results and metrics?',
    'What baseline models or benchmarks were evaluated?',
  ];

  const scrollToEvidence = (chunkId: string) => {
    setActiveCitationId(chunkId);
    setTimeout(() => {
      const el = document.getElementById(`evidence-${chunkId}`);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }, 50);
  };

  const handleAsk = async (queryToSubmit?: string) => {
    const q = (queryToSubmit ?? question).trim();
    if (!q || isLoading) return;

    setIsLoading(true);
    setError(null);
    setNotice(null);
    setActiveCitationId(null);

    const isGroqReady = Boolean(systemStatus?.groq_configured);

    if (isGroqReady) {
      try {
        const resp = await synthesizeAnswer(documentId, q, topK);
        setSynthesis(resp);
        setEvidencePassages(resp.retrieved_passages || []);
      } catch (err: any) {
        console.error('Synthesis failed:', err);
        const errMsg = err.response?.data?.detail || err.message || 'Grounded answer generation failed.';
        setError(`Synthesis error: ${errMsg}`);
        try {
          const fallbackResp = await searchEvidence(documentId, q, topK);
          setEvidencePassages(fallbackResp.results || []);
          setNotice('Displaying retrieved evidence passages from vector index.');
        } catch (searchErr: any) {
          console.error('Evidence search failed:', searchErr);
        }
      } finally {
        setIsLoading(false);
      }
    } else {
      setNotice('Groq API is not configured on the backend. Displaying retrieved evidence passages from Voyage AI vector index.');
      try {
        const searchResp = await searchEvidence(documentId, q, topK);
        setSynthesis(null);
        setEvidencePassages(searchResp.results || []);
      } catch (err: any) {
        console.error('Evidence search failed:', err);
        setError(err.response?.data?.detail || err.message || 'Evidence retrieval failed.');
      } finally {
        setIsLoading(false);
      }
    }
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
              onChange={(e) => setQuestion(e.target.value)}
              placeholder={`Ask a scientific question about ${documentFilename}...`}
              className="w-full bg-[#FDFCF8] border border-[#EAE8E0] focus:border-[#626B45] rounded-md py-2 px-3 text-xs text-[#252821] placeholder-[#73766F] focus:outline-none focus:ring-1 focus:ring-[#626B45]"
              disabled={isLoading}
            />
          </div>

          <div className="flex items-center gap-2 w-full sm:w-auto">
            <div className="flex items-center gap-1.5 bg-[#FDFCF8] border border-[#EAE8E0] px-2.5 py-1.5 rounded-md text-xs text-[#73766F]">
              <span className="font-mono text-[11px]">Top-K:</span>
              <select
                value={topK}
                onChange={(e) => setTopK(Number(e.target.value))}
                className="bg-transparent text-[#252821] font-mono text-xs focus:outline-none cursor-pointer"
              >
                <option value={3}>3</option>
                <option value={5}>5</option>
                <option value={8}>8</option>
                <option value={10}>10</option>
              </select>
            </div>

            <button
              type="submit"
              disabled={isLoading || !question.trim()}
              className="flex items-center justify-center gap-1.5 px-4 py-2 bg-[#626B45] hover:bg-[#505738] disabled:bg-[#F5F4EE] disabled:text-[#73766F] disabled:cursor-not-allowed text-white text-xs font-semibold rounded-md shadow-2xs transition-all whitespace-nowrap cursor-pointer"
            >
              {isLoading ? (
                <>
                  <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin"></div>
                  <span>Synthesizing...</span>
                </>
              ) : (
                <>
                  <Send className="w-3.5 h-3.5" />
                  <span>Ask Paper</span>
                </>
              )}
            </button>
          </div>
        </form>

        {/* Suggested Questions */}
        <div className="flex items-center gap-1.5 flex-wrap pt-0.5">
          <span className="text-[11px] text-[#73766F] font-medium">Suggested:</span>
          {sampleQuestions.map((sq, idx) => (
            <button
              key={idx}
              onClick={() => {
                setQuestion(sq);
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

      {/* Genuine Desktop Split Layout (45% Evidence Left, 55% Synthesis Right) */}
      <div className="flex-1 grid grid-cols-1 lg:grid-cols-12 gap-5 min-h-0 overflow-hidden">
        
        {/* Left Column (~42-45%): Supporting Evidence Passages */}
        <div className="lg:col-span-5 flex flex-col h-full overflow-hidden bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg shadow-2xs">
          {/* Column Header */}
          <div className="p-3 border-b border-[#EAE8E0] bg-[#FDFCF8] flex items-center justify-between shrink-0">
            <div className="flex items-center gap-2">
              <BookOpen className="w-4 h-4 text-[#626B45]" />
              <h2 className="text-xs font-bold uppercase tracking-wider text-[#252821]">
                Retrieved Evidence ({evidencePassages.length})
              </h2>
            </div>
            <span className="text-[10px] text-[#73766F] font-mono">
              Cosine Ranked
            </span>
          </div>

          {/* Passages Scroll Stream */}
          <div
            ref={evidenceContainerRef}
            className="flex-1 overflow-y-auto p-3.5 space-y-3"
          >
            {evidencePassages.length === 0 ? (
              <div className="p-8 text-center text-[#73766F] space-y-2">
                <FileText className="w-7 h-7 text-[#73766F]/50 mx-auto" />
                <p className="text-xs font-medium text-[#252821]">No Evidence Retrieved Yet</p>
                <p className="text-[11px] text-[#73766F]">
                  Enter a research question above to retrieve the highest-scoring passages from the vector index.
                </p>
              </div>
            ) : (
              evidencePassages.map((passage, idx) => {
                const isSelected = activeCitationId === passage.chunk_id;
                return (
                  <div
                    key={passage.chunk_id || idx}
                    id={`evidence-${passage.chunk_id}`}
                    onClick={() => setActiveCitationId(passage.chunk_id)}
                    className={`p-3.5 rounded-md border text-xs transition-all cursor-pointer ${
                      isSelected
                        ? 'border-[#626B45] bg-[#F7F3E8] ring-1 ring-[#626B45]'
                        : 'border-[#EAE8E0] bg-[#FFFFFF] hover:border-[#626B45]/50'
                    }`}
                  >
                    <div className="flex items-center justify-between text-[11px] text-[#73766F] mb-1.5 font-mono">
                      <div className="flex items-center gap-1.5 truncate">
                        <span className="px-1.5 py-0.5 rounded bg-[#F5F4EE] text-[#626B45] font-semibold border border-[#EAE8E0]">
                          #{passage.rank ?? idx + 1}
                        </span>
                        {passage.page_no && (
                          <span className="text-[#252821] font-medium">Page {passage.page_no}</span>
                        )}
                        {passage.section_heading && (
                          <span className="text-[#73766F] truncate max-w-[130px]" title={passage.section_heading}>
                            • {passage.section_heading}
                          </span>
                        )}
                      </div>
                      <div className="flex items-center gap-1 shrink-0">
                        <span>Cosine:</span>
                        <span className="text-[#626B45] font-bold">
                          {(() => {
                            const val = passage.raw_similarity ?? passage.cosine_similarity ?? passage.similarity_score ?? passage.score;
                            return typeof val === 'number' && !isNaN(val) ? val.toFixed(3) : 'N/A';
                          })()}
                        </span>
                      </div>
                    </div>

                    <p className="text-[#252821] text-xs leading-relaxed whitespace-pre-wrap font-sans">
                      {passage.text}
                    </p>

                    <div className="mt-2 pt-1.5 border-t border-[#EAE8E0]/70 flex items-center justify-between text-[10px] text-[#73766F] font-mono">
                      <div className="flex items-center gap-1">
                        <Hash className="w-3 h-3 text-[#73766F]" />
                        <span className="truncate max-w-[180px]">{passage.chunk_id}</span>
                      </div>
                      {isSelected && (
                        <span className="text-[#626B45] font-semibold">Active Citation</span>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </div>
        </div>

        {/* Right Column (~55-58%): Grounded Synthesis */}
        <div className="lg:col-span-7 flex flex-col h-full overflow-hidden bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg shadow-2xs">
          {/* Column Header */}
          <div className="p-3 border-b border-[#EAE8E0] bg-[#FDFCF8] flex items-center justify-between shrink-0">
            <div className="flex items-center gap-2">
              <span className="w-2 h-2 rounded-full bg-[#626B45]"></span>
              <h2 className="text-xs font-bold uppercase tracking-wider text-[#252821]">
                Grounded Synthesis
              </h2>
            </div>
            <div className="flex items-center gap-2 text-[11px] text-[#73766F] font-mono">
              {synthesis?.model && <span>Model: {synthesis.model}</span>}
              {synthesis?.citations && synthesis.citations.length > 0 && (
                <span className="bg-[#E9DFC0]/60 text-[#252821] border border-[#EAE8E0] px-2 py-0.5 rounded font-medium">
                  {synthesis.citations.length} verified citation(s)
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
                    Synthesizing Grounded Answer
                  </p>
                  <p className="text-[11px] text-[#73766F]">
                    Retrieving evidence passages and compiling bracket citations...
                  </p>
                </div>
              </div>
            ) : synthesis ? (
              <div className="space-y-4">
                {/* Insufficient Evidence Warning */}
                {synthesis.is_insufficient_evidence && (
                  <div className="p-3 bg-[#FFFBEB] border border-[#FDE68A] rounded-md text-[#92400E] text-xs flex items-center gap-2">
                    <AlertCircle className="w-4 h-4 shrink-0 text-[#D97706]" />
                    <span>
                      The paper does not contain sufficient grounded evidence to fully answer this query.
                    </span>
                  </div>
                )}

                {/* Synthesis Answer Text */}
                <div className="text-[#252821] text-xs sm:text-sm leading-relaxed whitespace-pre-wrap font-sans">
                  {synthesis.answer_text}
                </div>

                {/* Interactive Citation Chips */}
                {synthesis.citations.length > 0 && (
                  <div className="pt-3 border-t border-[#EAE8E0] space-y-2">
                    <div className="text-[10px] font-semibold text-[#73766F] uppercase tracking-wider font-mono">
                      Referenced Citations (Click to highlight passage on left):
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {synthesis.citations.map((c: GroundedCitation) => {
                        const isSelected = activeCitationId === c.chunk_id;
                        return (
                          <button
                            key={c.citation_number}
                            onClick={() => scrollToEvidence(c.chunk_id)}
                            className={`flex items-center gap-1.5 px-2.5 py-1 rounded-md text-xs border transition-all cursor-pointer ${
                              isSelected
                                ? 'bg-[#626B45] text-white border-[#626B45] font-semibold shadow-2xs'
                                : 'bg-[#F5F4EE] border-[#EAE8E0] text-[#252821] hover:border-[#626B45]'
                            }`}
                          >
                            <span className="font-mono font-bold">[{c.citation_number}]</span>
                            <span>Page {c.page_number ?? 'N/A'}</span>
                            {c.section_heading && (
                              <span className="opacity-80 max-w-[130px] truncate">
                                • {c.section_heading}
                              </span>
                            )}
                          </button>
                        );
                      })}
                    </div>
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
                    Ready to Synthesize Research Answers
                  </h4>
                  <p className="text-[11px] text-[#73766F] leading-relaxed">
                    Type a question in the query bar above. ResearchLens extracts relevant passages from the paper and composes a verified, grounded answer with citations.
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
