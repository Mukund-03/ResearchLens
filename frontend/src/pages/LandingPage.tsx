import { useAuth } from '../auth/AuthProvider';
import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Navbar } from '../components/Navbar';
import { Dropzone } from '../components/Dropzone';
import { FeatureSections } from '../components/FeatureSections';
import { Footer } from '../components/Footer';
import { ProcessingModal } from '../components/ProcessingModal';
import { uploadDocument } from '../api/client';
import { CheckCircle2 } from 'lucide-react';

export const LandingPage: React.FC = () => {
  const navigate = useNavigate();
  const {account} = useAuth();
  const [isUploading, setIsUploading] = useState<boolean>(false);
  const [uploadProgress, setUploadProgress] = useState<number>(0);
  const [currentFile, setCurrentFile] = useState<File | null>(null);
  const [activeDocumentId, setActiveDocumentId] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);

  const handleAnalyze = async (file: File) => {
    if (!account) { navigate('/login?returnTo=%2Flibrary'); return; }
    setIsUploading(true);
    setUploadProgress(0);
    setCurrentFile(file);
    setUploadError(null);

    try {
      const response = await uploadDocument(file, (percent) => {
        setUploadProgress(percent);
      });
      setActiveDocumentId(response.document_id);
    } catch (err: any) {
      const detail = err.response?.data?.detail || err.message || 'Failed to upload document.';
      setUploadError(detail);
      setIsUploading(false);
    }
  };

  const handleProcessingComplete = (documentId: string) => {
    setActiveDocumentId(null);
    setIsUploading(false);
    navigate(`/workspace/${documentId}`);
  };

  const handleProcessingRetry = () => {
    if (currentFile) {
      handleAnalyze(currentFile);
    }
  };

  const handleProcessingCancel = () => {
    setActiveDocumentId(null);
    setIsUploading(false);
  };

  return (
    <div className="min-h-screen flex flex-col bg-[#FDFCF8] text-[#252821] selection:bg-[#E9DFC0] selection:text-[#252821]">
      <Navbar />

      {/* Hero Section */}
      <section className="relative overflow-hidden pt-12 pb-20 lg:pt-16 lg:pb-28">
        <div className="relative mx-auto max-w-7xl px-4 sm:px-6 lg:px-8 text-center space-y-8">

          {/* Scientific Badge */}
          <div className="inline-flex items-center gap-2 rounded-full border border-[#EAE8E0] bg-[#F5F4EE] px-3.5 py-1 text-xs font-medium text-[#626B45]">
            <span className="flex h-1.5 w-1.5 rounded-full bg-[#626B45]" />
            <span>Layout-Aware Scientific RAG Architecture</span>
          </div>

          {/* Headline & Value Proposition */}
          <div className="max-w-3xl mx-auto space-y-4">
            <h1 className="text-3xl sm:text-4xl lg:text-5xl font-bold tracking-tight text-[#252821] leading-[1.2]">
              Understand Complex Research Papers with{' '}
              <span className="text-[#626B45]">
                Grounded Provenance
              </span>
            </h1>

            <p className="max-w-2xl mx-auto text-sm sm:text-base text-[#73766F] leading-relaxed">
              Extract multi-column reading order, tables, and typography with Docling.
              Retrieve section-aware evidence passages with Jina AI, and synthesize strictly grounded answers with verified citations.
            </p>
          </div>

          {/* Upload Dropzone */}
          <div className="pt-2">
            {account ? <Dropzone
              onAnalyze={handleAnalyze}
              isUploading={isUploading && !activeDocumentId}
              uploadProgress={uploadProgress}
            /> : <div className="p-8 border rounded-md max-w-xl mx-auto"><p className="mb-4">Sign in to upload papers and use your private research workspace.</p><Link className="rounded bg-[#626B45] text-white px-4 py-2" to="/login?returnTo=%2Flibrary">Get started</Link></div>}

            {uploadError && (
              <div className="max-w-xl mx-auto mt-4 rounded-md border border-[#FCA5A5] bg-[#FEF2F2] p-3 text-xs text-[#991B1B] text-left">
                <span className="font-semibold">Upload error: </span>
                {uploadError}
              </div>
            )}
          </div>

          {/* Technical Assurance Pills */}
          <div className="pt-4 flex flex-wrap items-center justify-center gap-6 text-xs text-[#73766F]">
            <div className="flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-[#626B45]" />
              <span>Two-Column Reading Order</span>
            </div>
            <div className="flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-[#626B45]" />
              <span>Section-Hierarchy Embeddings</span>
            </div>
            <div className="flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-[#626B45]" />
              <span>Verified Bracket Citations</span>
            </div>
            <div className="flex items-center gap-1.5">
              <CheckCircle2 className="h-4 w-4 text-[#626B45]" />
              <span>Local Embedding Caching</span>
            </div>
          </div>

        </div>
      </section>

      {/* Feature Sections */}
      <FeatureSections />

      {/* Footer */}
      <Footer />

      {/* Processing Modal */}
      {activeDocumentId && currentFile && (
        <ProcessingModal
          documentId={activeDocumentId}
          filename={currentFile.name}
          onComplete={handleProcessingComplete}
          onRetry={handleProcessingRetry}
          onCancel={handleProcessingCancel}
        />
      )}
    </div>
  );
};
