import React, { useState, useRef } from 'react';
import type { DragEvent, ChangeEvent } from 'react';
import { Upload, FileText, AlertCircle, X, ArrowRight, Loader2 } from 'lucide-react';

interface DropzoneProps {
  onAnalyze: (file: File) => void;
  isUploading: boolean;
  uploadProgress?: number;
}

export const Dropzone: React.FC<DropzoneProps> = ({ onAnalyze, isUploading, uploadProgress }) => {
  const [dragActive, setDragActive] = useState<boolean>(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const validateFile = (file: File): string | null => {
    if (!file.name.toLowerCase().endsWith('.pdf')) {
      return 'Only PDF documents are supported (.pdf).';
    }
    if (file.size === 0) {
      return 'The selected file is empty (0 bytes).';
    }
    const MAX_SIZE_BYTES = 50_000_000; // Supabase private PDF bucket ceiling (50 decimal MB)
    if (file.size > MAX_SIZE_BYTES) {
      return 'File size exceeds maximum supported limit of 50MB.';
    }
    return null;
  };

  const handleDrag = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') {
      setDragActive(true);
    } else if (e.type === 'dragleave') {
      setDragActive(false);
    }
  };

  const handleDrop = (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    setErrorMessage(null);

    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      const file = e.dataTransfer.files[0];
      const error = validateFile(file);
      if (error) {
        setErrorMessage(error);
        setSelectedFile(null);
      } else {
        setSelectedFile(file);
      }
    }
  };

  const handleChange = (e: ChangeEvent<HTMLInputElement>) => {
    e.preventDefault();
    setErrorMessage(null);
    if (e.target.files && e.target.files.length > 0) {
      const file = e.target.files[0];
      const error = validateFile(file);
      if (error) {
        setErrorMessage(error);
        setSelectedFile(null);
      } else {
        setSelectedFile(file);
      }
    }
  };

  const clearSelection = (e: React.MouseEvent) => {
    e.stopPropagation();
    setSelectedFile(null);
    setErrorMessage(null);
    if (inputRef.current) {
      inputRef.current.value = '';
    }
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile || isUploading) return;
    onAnalyze(selectedFile);
  };

  const formatFileSize = (bytes: number): string => {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
  };

  return (
    <div className="w-full max-w-xl mx-auto">
      <form onSubmit={handleSubmit} className="space-y-4">
        {/* Drop Area */}
        <div
          onDragEnter={handleDrag}
          onDragLeave={handleDrag}
          onDragOver={handleDrag}
          onDrop={handleDrop}
          onClick={() => inputRef.current?.click()}
          className={`relative flex flex-col items-center justify-center rounded-lg border-2 border-dashed p-8 text-center transition-all cursor-pointer ${
            dragActive
              ? 'border-[#626B45] bg-[#F5F4EE]'
              : selectedFile
              ? 'border-[#626B45]/70 bg-[#FFFFFF]'
              : 'border-[#EAE8E0] bg-[#FFFFFF] hover:border-[#626B45]/60 hover:bg-[#FDFCF8]'
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept=".pdf,application/pdf"
            onChange={handleChange}
            className="hidden"
            disabled={isUploading}
          />

          {!selectedFile ? (
            <div className="space-y-3">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-[#F5F4EE] text-[#626B45] border border-[#EAE8E0]">
                <Upload className="h-5 w-5" />
              </div>
              <div className="space-y-1">
                <p className="text-sm font-semibold text-[#252821]">
                  Drop academic research paper here
                </p>
                <p className="text-xs text-[#73766F]">
                  or <span className="text-[#626B45] font-medium hover:underline">browse files</span> from your computer
                </p>
              </div>
              <div className="flex items-center justify-center gap-2 text-[11px] text-[#73766F] font-mono">
                <span className="rounded bg-[#F5F4EE] px-2 py-0.5 border border-[#EAE8E0]">
                  PDF format
                </span>
                <span>•</span>
                <span>Up to 50MB</span>
              </div>
            </div>
          ) : (
            <div className="w-full space-y-3">
              <div className="flex items-center justify-between rounded-md bg-[#F5F4EE] p-3.5 border border-[#EAE8E0]">
                <div className="flex items-center gap-3 overflow-hidden text-left">
                  <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-[#FFFFFF] text-[#626B45] border border-[#EAE8E0]">
                    <FileText className="h-5 w-5" />
                  </div>
                  <div className="min-w-0">
                    <p className="truncate text-xs font-semibold text-[#252821]">
                      {selectedFile.name}
                    </p>
                    <p className="text-[11px] text-[#73766F] font-mono">
                      {formatFileSize(selectedFile.size)}
                    </p>
                  </div>
                </div>

                {!isUploading && (
                  <button
                    type="button"
                    onClick={clearSelection}
                    className="shrink-0 rounded p-1 text-[#73766F] hover:bg-[#FFFFFF] hover:text-[#252821] transition-colors"
                    title="Remove selected file"
                  >
                    <X className="h-4 w-4" />
                  </button>
                )}
              </div>

              {isUploading && uploadProgress !== undefined && (
                <div className="space-y-1 text-left">
                  <div className="flex justify-between text-[11px] text-[#73766F] font-mono">
                    <span>Uploading document...</span>
                    <span>{uploadProgress}%</span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-[#EAE8E0]">
                    <div
                      className="h-full bg-[#626B45] transition-all duration-300 ease-out"
                      style={{ width: `${uploadProgress}%` }}
                    />
                  </div>
                </div>
              )}
            </div>
          )}
        </div>

        {/* Validation Error Banner */}
        {errorMessage && (
          <div className="flex items-center gap-2 rounded-md border border-[#FCA5A5] bg-[#FEF2F2] p-3 text-xs text-[#991B1B]">
            <AlertCircle className="h-4 w-4 shrink-0 text-[#DC2626]" />
            <p className="flex-1">{errorMessage}</p>
            <button
              type="button"
              onClick={() => setErrorMessage(null)}
              className="text-[#DC2626] hover:text-[#991B1B]"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        {/* CTA Button */}
        <button
          type="submit"
          disabled={!selectedFile || isUploading}
          className={`flex w-full items-center justify-center gap-2 rounded-md py-3 px-6 text-xs font-semibold shadow-xs transition-all ${
            !selectedFile || isUploading
              ? 'bg-[#F5F4EE] text-[#73766F] cursor-not-allowed border border-[#EAE8E0]'
              : 'bg-[#626B45] text-white hover:bg-[#505738] active:scale-[0.99] cursor-pointer'
          }`}
        >
          {isUploading ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Initiating Document Pipeline...</span>
            </>
          ) : (
            <>
              <span>Analyze Paper</span>
              <ArrowRight className="h-4 w-4" />
            </>
          )}
        </button>
      </form>
    </div>
  );
};
