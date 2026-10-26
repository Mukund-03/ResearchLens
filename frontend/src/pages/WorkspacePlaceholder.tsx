import React, { useEffect, useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { 
  CheckCircle2, 
  ArrowLeft, 
  ExternalLink, 
  Sparkles,
  BookOpen,
  Loader2
} from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { Footer } from '../components/Footer';
import { getDocumentDetail } from '../api/client';
import type { DocumentDetail } from '../api/client';

export const WorkspacePlaceholder: React.FC = () => {
  const { documentId } = useParams<{ documentId: string }>();
  const navigate = useNavigate();
  const [docDetail, setDocDetail] = useState<DocumentDetail | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!documentId) return;

    getDocumentDetail(documentId)
      .then((data) => {
        setDocDetail(data);
        setLoading(false);
      })
      .catch((err) => {
        setError(err.response?.data?.detail || 'Failed to retrieve document details.');
        setLoading(false);
      });
  }, [documentId]);

  return (
    <div className="min-h-screen flex flex-col bg-[#0b1120] text-slate-100">
      <Navbar />

      <main className="flex-1 py-12 px-4 sm:px-6 lg:px-8 max-w-6xl mx-auto w-full">
        {/* Back Link */}
        <div className="mb-6">
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-400 hover:text-teal-400 transition-colors"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Analyze Another Paper</span>
          </Link>
        </div>

        {loading ? (
          <div className="flex flex-col items-center justify-center py-24 space-y-4">
            <Loader2 className="h-8 w-8 animate-spin text-teal-400" />
            <p className="text-sm text-slate-400 font-mono">Loading document metadata...</p>
          </div>
        ) : error ? (
          <div className="rounded-2xl border border-red-500/30 bg-red-950/20 p-8 text-center space-y-4">
            <h2 className="text-xl font-bold text-red-300">Document Unavailable</h2>
            <p className="text-sm text-slate-400">{error}</p>
            <button
              onClick={() => navigate('/')}
              className="rounded-xl bg-slate-800 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-700"
            >
              Return to Upload
            </button>
          </div>
        ) : docDetail ? (
          <div className="space-y-8">
            {/* Success Banner */}
            <div className="rounded-2xl border border-teal-500/40 bg-teal-950/20 p-6 sm:p-8 backdrop-blur-sm">
              <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
                <div className="flex items-center gap-4">
                  <div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-xl bg-teal-500 text-slate-950 font-bold shadow-lg shadow-teal-500/20">
                    <CheckCircle2 className="h-6 w-6" />
                  </div>
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-mono uppercase tracking-wider text-teal-400 font-semibold">
                        Ready & Indexed
                      </span>
                      <span className="rounded bg-teal-950/80 px-2 py-0.5 text-[11px] font-mono text-teal-300 border border-teal-500/30">
                        {docDetail.document_id}
                      </span>
                    </div>
                    <h1 className="text-xl sm:text-2xl font-bold text-white tracking-tight mt-1">
                      {docDetail.metadata.title || docDetail.metadata.filename}
                    </h1>
                  </div>
                </div>

                {/* Streamlit Companion Link */}
                <a
                  href="http://localhost:8501"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex items-center gap-2 rounded-xl bg-teal-500 hover:bg-teal-400 px-4 py-2.5 text-xs font-semibold text-slate-950 shadow-md shadow-teal-500/20 transition-all shrink-0"
                >
                  <BookOpen className="h-4 w-4" />
                  <span>Explore in Streamlit App (Port 8501)</span>
                  <ExternalLink className="h-3.5 w-3.5" />
                </a>
              </div>
            </div>

            {/* Document Metrics Grid */}
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-4">
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 text-center">
                <p className="text-2xl font-bold text-white font-mono">{docDetail.page_count}</p>
                <p className="text-xs text-slate-400 mt-1">Pages Spanned</p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 text-center">
                <p className="text-2xl font-bold text-teal-400 font-mono">{docDetail.element_count}</p>
                <p className="text-xs text-slate-400 mt-1">Layout Elements</p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 text-center">
                <p className="text-2xl font-bold text-blue-400 font-mono">{docDetail.table_count}</p>
                <p className="text-xs text-slate-400 mt-1">Tables Extracted</p>
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-4 text-center">
                <p className="text-2xl font-bold text-indigo-400 font-mono">{docDetail.figure_count}</p>
                <p className="text-xs text-slate-400 mt-1">Figures Cataloged</p>
              </div>
            </div>

            {/* Phase 3 Scope Roadmap Note */}
            <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-6 sm:p-8 space-y-4">
              <div className="flex items-center gap-3 text-teal-400">
                <Sparkles className="h-5 w-5" />
                <h3 className="text-base font-semibold text-white">
                  Phase 2 Verification Complete
                </h3>
              </div>

              <p className="text-sm text-slate-300 leading-relaxed">
                The document has been parsed by Docling, structured into layout elements, segmented into section-grounded chunks, and indexed into the local vector cache.
              </p>

              <div className="rounded-xl bg-slate-950 p-4 border border-slate-800 text-xs text-slate-400 space-y-2">
                <p className="font-semibold text-slate-300">Phase 3 Implementation Roadmap:</p>
                <ul className="list-disc list-inside space-y-1 font-mono text-[11px]">
                  <li>Ask & Answer Interface (Grounded RAG synthesis with Groq)</li>
                  <li>Structured Paper Reader with synchronized PDF provenance highlighting</li>
                  <li>Interactive Document Outline & Table of Contents navigator</li>
                  <li>Tabular Data Viewer with CSV export & Figure Gallery</li>
                  <li>Retrieval Quality Evaluation Lab (P@K, MRR & manual relevance labeling)</li>
                </ul>
              </div>

              <div className="pt-2 flex flex-col sm:flex-row gap-3">
                <a
                  href="http://localhost:8501"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-700 bg-slate-800 px-5 py-2.5 text-xs font-semibold text-white hover:bg-slate-700 transition-colors"
                >
                  <span>Open Full Feature Suite on Streamlit (Port 8501)</span>
                  <ExternalLink className="h-3.5 w-3.5 text-slate-400" />
                </a>

                <button
                  type="button"
                  onClick={() => navigate('/')}
                  className="inline-flex items-center justify-center gap-2 rounded-xl bg-slate-800/80 px-5 py-2.5 text-xs font-medium text-slate-300 hover:text-white transition-colors"
                >
                  <span>Upload Another PDF</span>
                </button>
              </div>
            </div>
          </div>
        ) : null}
      </main>

      <Footer />
    </div>
  );
};
