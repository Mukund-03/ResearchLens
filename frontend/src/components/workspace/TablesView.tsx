import { userError } from '../../api/errors';
import React, { useEffect, useState } from 'react';
import {
  Table as TableIcon,
  Download,
  Copy,
  Check,
  AlertCircle,
} from 'lucide-react';
import type { TableItem } from '../../api/client';
import { useAuth } from '../../auth/AuthProvider';
import { fetchTableData, getCachedTableData } from '../../cache/documentCache';

interface TablesViewProps {
  documentId: string;
}

export const TablesView: React.FC<TablesViewProps> = ({ documentId }) => {
  const { account } = useAuth();
  const userId = account?.user_id || 'anonymous';

  const [tables, setTables] = useState<TableItem[]>(() => {
    const cached = getCachedTableData(userId, documentId);
    return cached ? cached.tables : [];
  });
  const [isLoading, setIsLoading] = useState<boolean>(() => {
    const cached = getCachedTableData(userId, documentId);
    return !cached;
  });
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let isMounted = true;
    const cached = getCachedTableData(userId, documentId);
    if (cached) {
      setTables(cached.tables);
      setIsLoading(false);
    }

    fetchTableData(userId, documentId)
      .then((tablesList) => {
        if (isMounted) {
          setTables(tablesList || []);
          setIsLoading(false);
        }
      })
      .catch((err) => {
        if (isMounted) {
          console.error('This view could not be loaded.');
          if (!cached) {
            setError(userError(err, 'Failed to load tables. Please try again.'));
          }
          setIsLoading(false);
        }
      });

    return () => {
      isMounted = false;
    };
  }, [documentId, userId]);

  const handleCopyMarkdown = (markdown: string, id: string) => {
    navigator.clipboard.writeText(markdown);
    setCopiedId(id);
    setTimeout(() => setCopiedId(null), 2000);
  };

  const handleDownloadTableCsv = (table: TableItem, index: number) => {
    const csvRows: string[] = [];
    if (table.columns && table.columns.length > 0) {
      csvRows.push(table.columns.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(','));
    }
    if (table.rows && table.rows.length > 0) {
      table.rows.forEach((row) => {
        csvRows.push(row.map((cell) => `"${String(cell ?? '').replace(/"/g, '""')}"`).join(','));
      });
    }
    const blob = new Blob([csvRows.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `table_${index + 1}_page_${table.page_no || 'x'}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="flex-1 min-h-0 h-full overflow-y-auto w-full bg-[#FDFCF8]">
      <div className="p-4 sm:p-6 max-w-6xl mx-auto space-y-6">
        {/* Header */}
        <div className="border-b border-[#EAE8E0] pb-4">
          <div className="flex items-center gap-2.5">
            <div className="w-8 h-8 rounded-md bg-[#626B45] flex items-center justify-center text-white shadow-2xs">
              <TableIcon className="w-4 h-4 text-[#FDFCF8]" />
            </div>
            <div>
              <h1 className="text-lg sm:text-xl font-bold text-[#252821] tracking-tight">
                Tables
              </h1>
              <p className="text-xs text-[#73766F] mt-0.5">
                Compare results from the paper. Scroll sideways to explore wide tables.
              </p>
            </div>
          </div>
        </div>

        {/* Loading State */}
        {isLoading && (
          <div className="p-12 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl space-y-3">
            <div className="w-7 h-7 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin mx-auto"></div>
            <div className="text-xs text-[#73766F] font-mono">Parsing structured tables…</div>
          </div>
        )}

        {/* Error Alert */}
        {error && (
          <div className="p-4 bg-red-50 text-red-800 border border-red-200 rounded-lg text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-red-600 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Empty State */}
        {!isLoading && !error && tables.length === 0 && (
          <div className="p-16 text-center bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl space-y-3 max-w-md mx-auto shadow-2xs">
            <div className="w-12 h-12 rounded-full bg-[#F5F4EE] flex items-center justify-center mx-auto text-[#73766F]">
              <TableIcon className="w-6 h-6 text-[#626B45]" />
            </div>
            <div className="space-y-1">
              <h3 className="text-sm font-semibold text-[#252821]">No tables detected in document</h3>
              <p className="text-xs text-[#73766F] leading-relaxed">
                No readable tables were found in this paper. You can still explore its text in the reader.
              </p>
            </div>
          </div>
        )}

        {/* Tables Content */}
        {!isLoading && !error && tables.length > 0 && (
          <div className="space-y-6">
            {tables.map((table, idx) => {
              const hasColumns = table.columns && table.columns.length > 0;
              const hasRows = table.rows && table.rows.length > 0;

              return (
                <div
                  key={table.element_id || idx}
                  className="bg-[#FFFFFF] rounded-xl border border-[#EAE8E0] shadow-2xs overflow-hidden"
                >
                  {/* Card Header */}
                  <div className="px-5 py-3.5 bg-[#FAF9F5] border-b border-[#EAE8E0] flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <span className="px-2 py-0.5 rounded text-[11px] font-bold bg-[#626B45] text-white font-mono">
                        Table #{idx + 1}
                      </span>
                      {table.page_no && (
                        <span className="text-[11px] text-[#73766F] font-mono">
                          Page {table.page_no}
                        </span>
                      )}
                      <span className="text-xs text-[#73766F]">·</span>
                      <span className="text-xs text-[#73766F] font-mono">
                        {table.rows?.length ?? 0} rows × {table.columns?.length ?? 0} cols
                      </span>
                    </div>

                    <div className="flex items-center gap-2">
                      {table.markdown && (
                        <button
                          onClick={() => handleCopyMarkdown(table.markdown, table.element_id)}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium text-[#252821] bg-[#FFFFFF] hover:bg-[#F5F4EE] border border-[#EAE8E0] rounded-md transition-colors shadow-2xs cursor-pointer"
                          title="Copy table as Markdown"
                        >
                          {copiedId === table.element_id ? (
                            <>
                              <Check className="w-3.5 h-3.5 text-[#626B45]" />
                              <span className="text-[11px]">Copied</span>
                            </>
                          ) : (
                            <>
                              <Copy className="w-3.5 h-3.5 text-[#73766F]" />
                              <span className="text-[11px]">Copy MD</span>
                            </>
                          )}
                        </button>
                      )}

                      <button
                        onClick={() => handleDownloadTableCsv(table, idx)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-semibold text-white bg-[#626B45] hover:bg-[#41472D] rounded-md transition-colors shadow-2xs cursor-pointer"
                        title="Download CSV"
                      >
                        <Download className="w-3.5 h-3.5" />
                        <span className="text-[11px]">CSV</span>
                      </button>
                    </div>
                  </div>

                  {/* Caption */}
                  {table.caption && (
                    <div className="px-5 py-2.5 bg-[#F5F4EE]/60 border-b border-[#EAE8E0] text-xs font-medium text-[#252821] italic">
                      {table.caption}
                    </div>
                  )}

                  {/* Interactive Responsive Table */}
                <div tabIndex={0} role="region" aria-label={`Table ${idx + 1} data`} className="p-4 overflow-x-auto max-h-[500px]">
                    {hasColumns && hasRows ? (
                      <table className="w-full text-left text-xs border-collapse">
                        <thead>
                          <tr className="border-b border-[#EAE8E0] bg-[#FAF9F5]">
                            {table.columns.map((col, cIdx) => (
                              <th
                                key={cIdx}
                                className="py-2.5 px-3.5 font-semibold text-[#252821] font-mono tracking-tight text-[11px] whitespace-nowrap border-r last:border-r-0 border-[#EAE8E0]"
                              >
                                {String(col)}
                              </th>
                            ))}
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-[#EAE8E0]/70 font-mono text-[11px]">
                          {table.rows.map((row, rIdx) => (
                            <tr
                              key={rIdx}
                              className="hover:bg-[#F5F4EE]/40 transition-colors"
                            >
                              {row.map((cell, cIdx) => (
                                <td
                                  key={cIdx}
                                  className="py-2 px-3.5 text-[#252821] whitespace-nowrap border-r last:border-r-0 border-[#EAE8E0]/50"
                                >
                                  {cell !== null && cell !== undefined && cell !== '' ? String(cell) : (
                                    <span className="text-[#A8A29E] italic">—</span>
                                  )}
                                </td>
                              ))}
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    ) : table.markdown ? (
                      <pre className="p-4 font-mono text-xs text-[#252821] whitespace-pre-wrap bg-[#FAF9F5] rounded-md overflow-x-auto">
                        {table.markdown}
                      </pre>
                    ) : (
                      <div className="py-8 text-center text-xs text-[#73766F] italic">
                        Raw table cells unavailable for this structure.
                      </div>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
};
export default TablesView;
