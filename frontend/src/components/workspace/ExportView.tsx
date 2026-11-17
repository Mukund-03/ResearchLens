import { userError } from '../../api/errors';
import React, { useEffect, useState } from 'react';
import {
  Download,
  Copy,
  Check,
  FileCode,
  FileText,
  FileJson,
  AlertCircle,
} from 'lucide-react';
import { exportDocument } from '../../api/client';

interface ExportViewProps {
  documentId: string;
  documentFilename: string;
}

export const ExportView: React.FC<ExportViewProps> = ({
  documentId,
  documentFilename,
}) => {
  const [activeFormat, setActiveFormat] = useState<'markdown' | 'json' | 'text'>('markdown');
  const [previewContent, setPreviewContent] = useState<string>('');
  const [isLoading, setIsLoading] = useState(true);
  const [isCopied, setIsCopied] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    setIsLoading(true);
    setError(null);

    exportDocument(documentId, activeFormat)
      .then((content) => {
        if (isMounted) {
          setPreviewContent(typeof content === 'string' ? content : JSON.stringify(content, null, 2));
          setIsLoading(false);
        }
      })
      .catch((err) => {
        if (isMounted) {
          console.error('This view could not be loaded.');
          setError(userError(err, 'Failed to generate document export. Please try again.'));
          setIsLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [documentId, activeFormat]);

  const handleCopy = () => {
    navigator.clipboard.writeText(previewContent);
    setIsCopied(true);
    setTimeout(() => setIsCopied(false), 2000);
  };

  const handleDownload = () => {
    const ext = activeFormat === 'markdown' ? 'md' : activeFormat === 'json' ? 'json' : 'txt';
    const mime =
      activeFormat === 'markdown'
        ? 'text/markdown'
        : activeFormat === 'json'
        ? 'application/json'
        : 'text/plain';

    const blob = new Blob([previewContent], { type: `${mime};charset=utf-8;` });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.setAttribute('href', url);
    link.setAttribute('download', `${documentFilename}.${ext}`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="flex-1 min-h-0 h-full overflow-y-auto w-full">
      <div className="p-4 sm:p-6 max-w-5xl mx-auto space-y-6">
        {/* Title & Format Switcher */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 border-b border-[#EAE8E0] pb-4">
        <div>
          <h1 className="text-lg sm:text-xl font-bold text-[#252821] tracking-tight flex items-center gap-2">
            <Download className="w-5 h-5 text-[#626B45]" />
            Export paper
          </h1>
          <p className="text-xs text-[#73766F] mt-0.5">
            Export structured paper content in Markdown, JSON, or plain text.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-1 bg-[#F5F4EE] p-1 rounded-md border border-[#EAE8E0] text-xs">
          <button
            onClick={() => setActiveFormat('markdown')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded font-medium transition-all cursor-pointer ${
              activeFormat === 'markdown'
                ? 'bg-[#FFFFFF] text-[#252821] shadow-2xs font-semibold'
                : 'text-[#73766F] hover:text-[#252821]'
            }`}
          >
            <FileText className="w-3.5 h-3.5" />
            <span>Markdown</span>
          </button>
          <button
            onClick={() => setActiveFormat('json')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded font-medium transition-all cursor-pointer ${
              activeFormat === 'json'
                ? 'bg-[#FFFFFF] text-[#252821] shadow-2xs font-semibold'
                : 'text-[#73766F] hover:text-[#252821]'
            }`}
          >
            <FileJson className="w-3.5 h-3.5" />
            <span>Structured JSON</span>
          </button>
          <button
            onClick={() => setActiveFormat('text')}
            className={`flex items-center gap-1.5 px-3 py-1.5 rounded font-medium transition-all cursor-pointer ${
              activeFormat === 'text'
                ? 'bg-[#FFFFFF] text-[#252821] shadow-2xs font-semibold'
                : 'text-[#73766F] hover:text-[#252821]'
            }`}
          >
            <FileCode className="w-3.5 h-3.5" />
            <span>Plain Text</span>
          </button>
        </div>
      </div>

      {/* Action Buttons */}
      <div className="flex flex-col sm:flex-row gap-3 sm:items-center justify-between bg-[#FFFFFF] p-3 rounded-lg border border-[#EAE8E0] text-xs shadow-2xs">
        <div className="text-[#73766F] min-w-0 break-all text-[11px]">
          File: <span className="text-[#252821] font-semibold">{documentFilename}.{activeFormat === 'markdown' ? 'md' : activeFormat === 'json' ? 'json' : 'txt'}</span>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button
            onClick={handleCopy}
            disabled={isLoading || !previewContent}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#F5F4EE] hover:bg-[#EAE8E0] text-[#252821] font-medium transition-colors border border-[#EAE8E0] disabled:opacity-50 cursor-pointer"
          >
            {isCopied ? (
              <>
                <Check className="w-3.5 h-3.5 text-[#626B45]" />
                <span className="text-[#626B45]">Copied</span>
              </>
            ) : (
              <>
                <Copy className="w-3.5 h-3.5" />
                <span>Copy to Clipboard</span>
              </>
            )}
          </button>

          <button
            onClick={handleDownload}
            disabled={isLoading || !previewContent}
            className="flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#626B45] hover:bg-[#505738] text-white font-semibold transition-all shadow-2xs disabled:opacity-50 cursor-pointer"
          >
            <Download className="w-3.5 h-3.5" />
            <span>Download File</span>
          </button>
        </div>
      </div>

      {/* Error */}
      {error && (
        <div className="p-4 bg-[#FEF2F2] border border-[#FCA5A5] rounded-lg text-xs text-[#991B1B] flex items-center gap-2">
          <AlertCircle className="w-4 h-4 text-[#DC2626] shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Loading */}
      {isLoading && (
        <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg space-y-2">
          <div className="w-6 h-6 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin mx-auto"></div>
          <div className="text-xs text-[#73766F]">Rendering {activeFormat} representation...</div>
        </div>
      )}

      {/* Content Preview */}
      {!isLoading && !error && (
        <div className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-lg p-4 overflow-x-auto shadow-2xs">
          <pre className="text-xs font-mono text-[#252821] whitespace-pre-wrap leading-relaxed max-h-[600px] overflow-y-auto">
            {previewContent}
          </pre>
        </div>
      )}
      </div>
    </div>
  );
};
