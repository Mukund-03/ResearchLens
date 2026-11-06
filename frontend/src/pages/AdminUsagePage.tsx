import React, { useEffect, useState, useCallback } from 'react';
import {
  Shield,
  Zap,
  Database,
  Cpu,
  History,
  TrendingUp,
  Coins,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  Key,
  Layers,
  Clock,
  Filter,
  XCircle,
  Sparkles,
} from 'lucide-react';
import type {
  UsageOverview,
  CacheStats,
  ModelUsageResponse,
  UsageHistoryResponse,
} from '../api/client';
import {
  getAdminOverview,
  getAdminCacheStats,
  getAdminModelStats,
  getAdminHistory,
  getStoredAdminKey,
  setStoredAdminKey,
  DEFAULT_DEV_ADMIN_KEY,
} from '../api/client';

type TabType = 'overview' | 'caching' | 'history' | 'models';

export const AdminUsagePage: React.FC = () => {
  const [activeTab, setActiveTab] = useState<TabType>('overview');
  const [adminKey, setAdminKey] = useState<string>(getStoredAdminKey());
  const [isKeyModalOpen, setIsKeyModalOpen] = useState<boolean>(false);
  const [keyInput, setKeyInput] = useState<string>(adminKey);

  // Data states
  const [overview, setOverview] = useState<UsageOverview | null>(null);
  const [cacheStats, setCacheStats] = useState<CacheStats | null>(null);
  const [modelStats, setModelStats] = useState<ModelUsageResponse | null>(null);
  const [history, setHistory] = useState<UsageHistoryResponse | null>(null);

  // History query parameters
  const [historyPage, setHistoryPage] = useState<number>(1);
  const [historyPageSize] = useState<number>(20);
  const [filterModel, setFilterModel] = useState<string>('all');
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [filterStartDate, setFilterStartDate] = useState<string>('');
  const [filterEndDate, setFilterEndDate] = useState<string>('');

  // UI state
  const [loading, setLoading] = useState<boolean>(true);
  const [refreshing, setRefreshing] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [isAuthError, setIsAuthError] = useState<boolean>(false);

  const fetchDashboardData = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true);
    else setLoading(true);
    setError(null);
    setIsAuthError(false);

    try {
      const [overviewData, cacheData, modelData, historyData] = await Promise.all([
        getAdminOverview(adminKey),
        getAdminCacheStats(adminKey),
        getAdminModelStats(adminKey),
        getAdminHistory(
          {
            page: historyPage,
            pageSize: historyPageSize,
            model: filterModel !== 'all' ? filterModel : undefined,
            status: filterStatus !== 'all' ? filterStatus : undefined,
            startDate: filterStartDate || undefined,
            endDate: filterEndDate || undefined,
          },
          adminKey
        ),
      ]);

      setOverview(overviewData);
      setCacheStats(cacheData);
      setModelStats(modelData);
      setHistory(historyData);
    } catch (err: any) {
      const status = err.response?.status;
      if (status === 401) {
        setIsAuthError(true);
        setError('Unauthorized: Administrative API key required. Please configure your access key.');
      } else {
        const detail = err.response?.data?.detail || err.message || 'Failed to load usage data.';
        setError(detail);
      }
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [adminKey, historyPage, historyPageSize, filterModel, filterStatus, filterStartDate, filterEndDate]);

  useEffect(() => {
    fetchDashboardData();
  }, [fetchDashboardData]);

  const handleSaveKey = () => {
    const trimmed = keyInput.trim() || DEFAULT_DEV_ADMIN_KEY;
    setStoredAdminKey(trimmed);
    setAdminKey(trimmed);
    setIsKeyModalOpen(false);
    fetchDashboardData();
  };

  const handleResetFilters = () => {
    setFilterModel('all');
    setFilterStatus('all');
    setFilterStartDate('');
    setFilterEndDate('');
    setHistoryPage(1);
  };

  const formatTokens = (num: number): string => {
    if (num >= 1_000_000) return `${(num / 1_000_000).toFixed(2)}M`;
    if (num >= 1_000) return `${(num / 1_000).toFixed(1)}k`;
    return num.toLocaleString();
  };

  const formatCurrency = (val: number | null): string => {
    if (val === null || val === undefined) return 'N/A';
    if (val === 0) return '$0.00';
    if (val < 0.0001) return `< $0.0001`;
    return `$${val.toFixed(4)}`;
  };

  const formatDate = (iso: string): string => {
    if (!iso) return '-';
    try {
      const d = new Date(iso);
      return d.toLocaleString(undefined, {
        month: 'short',
        day: 'numeric',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
      });
    } catch {
      return iso;
    }
  };

  return (
    <div className="min-h-screen bg-[#FDFCF8] text-[#252821] flex flex-col font-sans selection:bg-[#E9DFC0]">
      {/* Top Admin Navigation Header */}
      <header className="border-b border-[#E6E4DD] bg-white sticky top-0 z-30 shadow-xs">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-indigo-600 flex items-center justify-center text-white shadow-xs">
              <Shield className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-semibold text-slate-900 text-base">ResearchLens</span>
                <span className="text-xs px-2 py-0.5 rounded-full bg-slate-100 text-slate-600 font-medium border border-slate-200">
                  Admin Control Plane
                </span>
              </div>
              <p className="text-xs text-slate-500">Groq API Consumption & Prompt Caching Analytics</p>
            </div>
          </div>

          <div className="flex items-center gap-3">
            <button
              onClick={() => setIsKeyModalOpen(true)}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md border border-slate-200 hover:bg-slate-50 text-slate-700 transition-colors"
            >
              <Key className="w-3.5 h-3.5 text-slate-500" />
              <span>Admin Key: {adminKey ? `${adminKey.slice(0, 6)}...` : 'Not Set'}</span>
            </button>

            <button
              onClick={() => fetchDashboardData(true)}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-md bg-indigo-600 hover:bg-indigo-700 text-white transition-colors disabled:opacity-50 shadow-xs cursor-pointer"
            >
              <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
              <span>{refreshing ? 'Refreshing...' : 'Refresh Data'}</span>
            </button>
          </div>
        </div>
      </header>

      {/* Main Content Container */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-8 space-y-6">
        {/* Admin Warning & Context Banner */}
        <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-4 flex items-start gap-3 text-xs text-amber-900">
          <AlertCircle className="w-4 h-4 text-amber-600 shrink-0 mt-0.5" />
          <div className="space-y-1">
            <span className="font-semibold">Internal Administrative Dashboard</span>
            <p className="text-amber-800 leading-relaxed">
              This analytics console tracks live token consumption and automatic prompt caching on Groq.
              Zero document contents or user queries are retained. All pricing figures represent reference estimates,
              not official invoices.
            </p>
          </div>
        </div>

        {/* Auth Error State Banner */}
        {isAuthError && (
          <div className="bg-red-50 border border-red-200 rounded-lg p-5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
            <div className="flex items-center gap-3 text-red-900">
              <XCircle className="w-6 h-6 text-red-600 shrink-0" />
              <div>
                <h4 className="font-semibold text-sm">Administrative Authorization Required</h4>
                <p className="text-xs text-red-700 mt-0.5">
                  The backend rejected the request. Please supply the configured <code className="font-mono bg-red-100 px-1 py-0.5 rounded">ADMIN_API_KEY</code>.
                </p>
              </div>
            </div>
            <button
              onClick={() => setIsKeyModalOpen(true)}
              className="px-4 py-2 bg-red-600 hover:bg-red-700 text-white text-xs font-medium rounded-md shadow-xs transition-colors cursor-pointer"
            >
              Configure Admin Key
            </button>
          </div>
        )}

        {/* Generic Error State Banner */}
        {error && !isAuthError && (
          <div className="bg-red-50 border border-red-200 rounded-lg p-4 flex items-center justify-between text-xs text-red-800">
            <div className="flex items-center gap-2">
              <XCircle className="w-4 h-4 text-red-600 shrink-0" />
              <span>{error}</span>
            </div>
            <button
              onClick={() => fetchDashboardData(true)}
              className="text-red-700 hover:text-red-900 font-semibold underline cursor-pointer"
            >
              Retry
            </button>
          </div>
        )}

        {/* Navigation Tabs */}
        <div className="border-b border-[#E6E4DD] flex items-center gap-2 overflow-x-auto">
          <button
            onClick={() => setActiveTab('overview')}
            className={`flex items-center gap-2 py-3 px-4 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
              activeTab === 'overview'
                ? 'border-indigo-600 text-indigo-700 bg-indigo-50/30'
                : 'border-transparent text-slate-600 hover:text-slate-900 hover:border-slate-300'
            }`}
          >
            <TrendingUp className="w-4 h-4" />
            <span>Overview</span>
          </button>

          <button
            onClick={() => setActiveTab('caching')}
            className={`flex items-center gap-2 py-3 px-4 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
              activeTab === 'caching'
                ? 'border-indigo-600 text-indigo-700 bg-indigo-50/30'
                : 'border-transparent text-slate-600 hover:text-slate-900 hover:border-slate-300'
            }`}
          >
            <Zap className="w-4 h-4" />
            <span>Prompt Caching</span>
            {overview && overview.cache_hit_rate > 0 && (
              <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-emerald-100 text-emerald-800 font-semibold">
                {overview.cache_hit_rate}%
              </span>
            )}
          </button>

          <button
            onClick={() => setActiveTab('history')}
            className={`flex items-center gap-2 py-3 px-4 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
              activeTab === 'history'
                ? 'border-indigo-600 text-indigo-700 bg-indigo-50/30'
                : 'border-transparent text-slate-600 hover:text-slate-900 hover:border-slate-300'
            }`}
          >
            <History className="w-4 h-4" />
            <span>Usage History</span>
            {overview && (
              <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-slate-100 text-slate-700 font-semibold">
                {overview.total_requests}
              </span>
            )}
          </button>

          <button
            onClick={() => setActiveTab('models')}
            className={`flex items-center gap-2 py-3 px-4 text-sm font-medium border-b-2 transition-colors cursor-pointer ${
              activeTab === 'models'
                ? 'border-indigo-600 text-indigo-700 bg-indigo-50/30'
                : 'border-transparent text-slate-600 hover:text-slate-900 hover:border-slate-300'
            }`}
          >
            <Cpu className="w-4 h-4" />
            <span>Model Breakdown</span>
          </button>
        </div>

        {/* Global Loading Skeleton */}
        {loading && !refreshing && (
          <div className="py-16 flex flex-col items-center justify-center space-y-3">
            <RefreshCw className="w-8 h-8 text-indigo-600 animate-spin" />
            <p className="text-sm text-slate-500 font-medium">Loading Groq usage telemetry...</p>
          </div>
        )}

        {/* Tab 1: Overview */}
        {!loading && activeTab === 'overview' && overview && (
          <div className="space-y-6">
            {/* Top Metric Cards Grid */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {/* Card 1: Total Requests */}
              <div className="bg-white border border-[#E6E4DD] rounded-xl p-5 shadow-xs flex flex-col justify-between">
                <div className="flex items-center justify-between text-slate-500 mb-2">
                  <span className="text-xs font-semibold uppercase tracking-wider">Total Requests</span>
                  <div className="p-2 rounded-lg bg-indigo-50 text-indigo-600">
                    <Layers className="w-4 h-4" />
                  </div>
                </div>
                <div className="text-2xl font-bold text-slate-900">{overview.total_requests.toLocaleString()}</div>
                <div className="mt-2 text-xs text-slate-500 flex items-center gap-2">
                  <span className="text-emerald-700 font-medium">✓ {overview.successful_requests} ok</span>
                  <span>•</span>
                  <span className={overview.failed_requests > 0 ? 'text-red-600 font-semibold' : 'text-slate-400'}>
                    {overview.failed_requests} failed
                  </span>
                </div>
              </div>

              {/* Card 2: Total Tokens */}
              <div className="bg-white border border-[#E6E4DD] rounded-xl p-5 shadow-xs flex flex-col justify-between">
                <div className="flex items-center justify-between text-slate-500 mb-2">
                  <span className="text-xs font-semibold uppercase tracking-wider">Total Tokens</span>
                  <div className="p-2 rounded-lg bg-blue-50 text-blue-600">
                    <Database className="w-4 h-4" />
                  </div>
                </div>
                <div className="text-2xl font-bold text-slate-900">{formatTokens(overview.total_tokens)}</div>
                <div className="mt-2 text-xs text-slate-500 flex items-center justify-between">
                  <span>Input: {formatTokens(overview.total_prompt_tokens)}</span>
                  <span>Output: {formatTokens(overview.total_completion_tokens)}</span>
                </div>
              </div>

              {/* Card 3: Prompt Caching Rate */}
              <div className="bg-white border border-[#E6E4DD] rounded-xl p-5 shadow-xs flex flex-col justify-between">
                <div className="flex items-center justify-between text-slate-500 mb-2">
                  <span className="text-xs font-semibold uppercase tracking-wider">Cache Hit Rate</span>
                  <div className="p-2 rounded-lg bg-emerald-50 text-emerald-600">
                    <Zap className="w-4 h-4" />
                  </div>
                </div>
                <div className="text-2xl font-bold text-emerald-700">
                  {overview.cache_hit_rate}%
                </div>
                <div className="mt-2 text-xs text-slate-500 flex items-center justify-between">
                  <span>Cached: {formatTokens(overview.total_cached_tokens)}</span>
                  <span className="text-slate-400">Hits: {overview.requests_with_cache_hits}/{overview.successful_requests} reqs</span>
                </div>
              </div>

              {/* Card 4: Estimated Cost */}
              <div className="bg-white border border-[#E6E4DD] rounded-xl p-5 shadow-xs flex flex-col justify-between">
                <div className="flex items-center justify-between text-slate-500 mb-2">
                  <span className="text-xs font-semibold uppercase tracking-wider">Estimated Cost</span>
                  <div className="p-2 rounded-lg bg-purple-50 text-purple-600">
                    <Coins className="w-4 h-4" />
                  </div>
                </div>
                <div className="text-2xl font-bold text-purple-900">
                  {formatCurrency(overview.estimated_cost_usd)}
                </div>
                <div className="mt-2 text-[11px] text-slate-500 flex items-center justify-between">
                  <span>Avg Latency: {overview.average_latency_ms.toFixed(0)} ms</span>
                  <span className="text-[10px] bg-slate-100 text-slate-600 px-1.5 py-0.5 rounded">Estimate</span>
                </div>
              </div>
            </div>

            {/* Empty State Banner if no records exist */}
            {overview.total_requests === 0 && (
              <div className="bg-white border border-[#E6E4DD] rounded-xl p-12 text-center space-y-4">
                <div className="w-12 h-12 rounded-full bg-slate-100 text-slate-400 mx-auto flex items-center justify-center">
                  <Sparkles className="w-6 h-6" />
                </div>
                <h3 className="text-base font-semibold text-slate-900">No Usage Telemetry Recorded Yet</h3>
                <p className="text-sm text-slate-500 max-w-md mx-auto">
                  Groq API invocations and token usage will appear here automatically when researchers synthesize answers in the Ask & Answer interface.
                </p>
              </div>
            )}

            {/* Token Split and Performance Card */}
            {overview.total_requests > 0 && (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Prompt Token Composition */}
                <div className="bg-white border border-[#E6E4DD] rounded-xl p-6 shadow-xs space-y-5">
                  <div className="flex items-center justify-between">
                    <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                      <Zap className="w-4 h-4 text-emerald-600" />
                      <span>Input Token Optimization Breakdown</span>
                    </h3>
                    <span className="text-xs font-semibold px-2 py-0.5 rounded-full bg-emerald-100 text-emerald-800">
                      50% Cache Discount
                    </span>
                  </div>

                  <div className="space-y-3">
                    <div className="h-4 w-full bg-slate-100 rounded-full overflow-hidden flex">
                      <div
                        style={{ width: `${overview.cache_hit_rate}%` }}
                        className="bg-emerald-500 h-full transition-all duration-500"
                        title={`Cached Tokens: ${overview.total_cached_tokens}`}
                      />
                      <div
                        style={{ width: `${100 - overview.cache_hit_rate}%` }}
                        className="bg-indigo-400 h-full transition-all duration-500"
                        title={`Uncached Tokens: ${overview.total_uncached_tokens}`}
                      />
                    </div>

                    <div className="grid grid-cols-2 gap-4 text-xs pt-2">
                      <div className="p-3 bg-emerald-50/60 rounded-lg border border-emerald-100">
                        <div className="font-semibold text-emerald-900">Cached Input Tokens</div>
                        <div className="text-lg font-bold text-emerald-700 mt-1">
                          {overview.total_cached_tokens.toLocaleString()}
                        </div>
                        <div className="text-[11px] text-emerald-600 mt-0.5">
                          {overview.cache_hit_rate}% of prompt volume
                        </div>
                      </div>

                      <div className="p-3 bg-indigo-50/60 rounded-lg border border-indigo-100">
                        <div className="font-semibold text-indigo-900">Uncached Input Tokens</div>
                        <div className="text-lg font-bold text-indigo-700 mt-1">
                          {overview.total_uncached_tokens.toLocaleString()}
                        </div>
                        <div className="text-[11px] text-indigo-600 mt-0.5">
                          {(100 - overview.cache_hit_rate).toFixed(2)}% processed fresh
                        </div>
                      </div>
                    </div>
                  </div>
                </div>

                {/* Efficiency & Architecture Telemetry */}
                <div className="bg-white border border-[#E6E4DD] rounded-xl p-6 shadow-xs space-y-4">
                  <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                    <Clock className="w-4 h-4 text-indigo-600" />
                    <span>Inference Telemetry & Reliability</span>
                  </h3>

                  <dl className="divide-y divide-slate-100 text-xs">
                    <div className="py-2.5 flex items-center justify-between">
                      <dt className="text-slate-600">Average Generation Latency</dt>
                      <dd className="font-semibold text-slate-900">{overview.average_latency_ms.toFixed(1)} ms</dd>
                    </div>
                    <div className="py-2.5 flex items-center justify-between">
                      <dt className="text-slate-600">Request Cache Hit Ratio</dt>
                      <dd className="font-semibold text-emerald-700">{overview.request_cache_hit_rate}% of requests</dd>
                    </div>
                    <div className="py-2.5 flex items-center justify-between">
                      <dt className="text-slate-600">API Reliability / Success Rate</dt>
                      <dd className="font-semibold text-slate-900">
                        {overview.total_requests > 0
                          ? `${((overview.successful_requests / overview.total_requests) * 100).toFixed(1)}%`
                          : '100%'}
                      </dd>
                    </div>
                    <div className="py-2.5 flex items-center justify-between">
                      <dt className="text-slate-600">Persistence Engine</dt>
                      <dd className="font-mono text-slate-700 text-[11px]">JSON Atomic Store (PostgreSQL-Ready)</dd>
                    </div>
                  </dl>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Tab 2: Prompt Caching Details */}
        {!loading && activeTab === 'caching' && cacheStats && (
          <div className="space-y-6">
            <div className="bg-white border border-[#E6E4DD] rounded-xl p-6 shadow-xs space-y-4">
              <div className="flex items-start justify-between">
                <div>
                  <h3 className="text-base font-semibold text-slate-900">Groq Automatic Prompt Caching Effectiveness</h3>
                  <p className="text-xs text-slate-500 mt-1">
                    Evaluates prefix matching across research paper grounding prompts and evidence passages.
                  </p>
                </div>
                <span className="text-xs font-semibold px-2.5 py-1 rounded-full bg-emerald-100 text-emerald-800">
                  {cacheStats.cache_hit_rate}% Token Savings
                </span>
              </div>

              {/* Stats Grid */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 pt-2">
                <div className="p-4 rounded-lg bg-slate-50 border border-slate-200">
                  <span className="text-xs text-slate-500 font-medium">Cached Input Tokens</span>
                  <div className="text-xl font-bold text-emerald-700 mt-1">
                    {cacheStats.total_cached_tokens.toLocaleString()}
                  </div>
                  <span className="text-[11px] text-slate-500">Bypassed repeat computation</span>
                </div>

                <div className="p-4 rounded-lg bg-slate-50 border border-slate-200">
                  <span className="text-xs text-slate-500 font-medium">Uncached Input Tokens</span>
                  <div className="text-xl font-bold text-slate-800 mt-1">
                    {cacheStats.total_uncached_tokens.toLocaleString()}
                  </div>
                  <span className="text-[11px] text-slate-500">Processed at normal input rate</span>
                </div>

                <div className="p-4 rounded-lg bg-slate-50 border border-slate-200">
                  <span className="text-xs text-slate-500 font-medium">Requests Benefiting From Cache</span>
                  <div className="text-xl font-bold text-indigo-700 mt-1">
                    {cacheStats.requests_with_cache_hits} / {cacheStats.total_requests}
                  </div>
                  <span className="text-[11px] text-slate-500">{cacheStats.request_cache_hit_rate}% request hit rate</span>
                </div>
              </div>
            </div>

            {/* Cache Timeline Table */}
            <div className="bg-white border border-[#E6E4DD] rounded-xl shadow-xs overflow-hidden">
              <div className="px-6 py-4 border-b border-[#E6E4DD] flex items-center justify-between">
                <h4 className="text-sm font-semibold text-slate-900">Daily Cache Timeline</h4>
                <span className="text-xs text-slate-500">{cacheStats.timeline.length} days recorded</span>
              </div>

              {cacheStats.timeline.length === 0 ? (
                <div className="p-8 text-center text-xs text-slate-500">
                  No timeline data recorded yet.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                      <tr>
                        <th className="py-3 px-4 font-semibold">Date</th>
                        <th className="py-3 px-4 font-semibold">Requests</th>
                        <th className="py-3 px-4 font-semibold">Input Tokens</th>
                        <th className="py-3 px-4 font-semibold text-emerald-700">Cached Tokens</th>
                        <th className="py-3 px-4 font-semibold">Uncached Tokens</th>
                        <th className="py-3 px-4 font-semibold">Hit Rate</th>
                        <th className="py-3 px-4 font-semibold">Hit Reqs</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {cacheStats.timeline.map((item) => (
                        <tr key={item.date} className="hover:bg-slate-50/50">
                          <td className="py-3 px-4 font-medium text-slate-900">{item.date}</td>
                          <td className="py-3 px-4 text-slate-700">{item.requests}</td>
                          <td className="py-3 px-4 text-slate-700">{item.prompt_tokens.toLocaleString()}</td>
                          <td className="py-3 px-4 font-semibold text-emerald-700">
                            {item.cached_tokens.toLocaleString()}
                          </td>
                          <td className="py-3 px-4 text-slate-600">{item.uncached_tokens.toLocaleString()}</td>
                          <td className="py-3 px-4">
                            <span className="px-2 py-0.5 rounded-full font-medium text-[11px] bg-emerald-50 text-emerald-800 border border-emerald-200">
                              {item.cache_hit_rate}%
                            </span>
                          </td>
                          <td className="py-3 px-4 text-slate-600">{item.requests_with_hits}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Tab 3: Usage History */}
        {!loading && activeTab === 'history' && history && (
          <div className="space-y-4">
            {/* Filter Bar */}
            <div className="bg-white border border-[#E6E4DD] rounded-xl p-4 shadow-xs flex flex-wrap items-center justify-between gap-3 text-xs">
              <div className="flex flex-wrap items-center gap-3">
                <div className="flex items-center gap-1.5 text-slate-600 font-medium">
                  <Filter className="w-3.5 h-3.5" />
                  <span>Filter:</span>
                </div>

                {/* Status Filter */}
                <select
                  value={filterStatus}
                  onChange={(e) => {
                    setFilterStatus(e.target.value);
                    setHistoryPage(1);
                  }}
                  className="px-2.5 py-1.5 border border-slate-200 rounded-md bg-white text-slate-800 text-xs focus:ring-1 focus:ring-indigo-500"
                >
                  <option value="all">All Statuses</option>
                  <option value="success">Success Only</option>
                  <option value="error">Failed Only</option>
                </select>

                {/* Date Inputs */}
                <input
                  type="date"
                  value={filterStartDate}
                  onChange={(e) => {
                    setFilterStartDate(e.target.value);
                    setHistoryPage(1);
                  }}
                  className="px-2 py-1.5 border border-slate-200 rounded-md bg-white text-slate-800 text-xs"
                  placeholder="Start date"
                />
                <span className="text-slate-400">to</span>
                <input
                  type="date"
                  value={filterEndDate}
                  onChange={(e) => {
                    setFilterEndDate(e.target.value);
                    setHistoryPage(1);
                  }}
                  className="px-2 py-1.5 border border-slate-200 rounded-md bg-white text-slate-800 text-xs"
                  placeholder="End date"
                />

                {(filterStatus !== 'all' || filterStartDate || filterEndDate) && (
                  <button
                    onClick={handleResetFilters}
                    className="text-xs text-indigo-600 hover:text-indigo-800 font-medium cursor-pointer"
                  >
                    Reset Filters
                  </button>
                )}
              </div>

              <div className="text-slate-500 text-xs">
                Showing {history.records.length} of {history.total_records} records
              </div>
            </div>

            {/* History Records Table */}
            <div className="bg-white border border-[#E6E4DD] rounded-xl shadow-xs overflow-hidden">
              {history.records.length === 0 ? (
                <div className="p-12 text-center text-xs text-slate-500">
                  No generation records match the active filters.
                </div>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                      <tr>
                        <th className="py-3 px-4 font-semibold">Timestamp</th>
                        <th className="py-3 px-4 font-semibold">Model</th>
                        <th className="py-3 px-4 font-semibold">Input Tokens</th>
                        <th className="py-3 px-4 font-semibold text-emerald-700">Cached Tokens</th>
                        <th className="py-3 px-4 font-semibold">Output Tokens</th>
                        <th className="py-3 px-4 font-semibold">Total Tokens</th>
                        <th className="py-3 px-4 font-semibold">Latency</th>
                        <th className="py-3 px-4 font-semibold">Cost</th>
                        <th className="py-3 px-4 font-semibold">Status</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {history.records.map((r) => (
                        <tr key={r.id} className="hover:bg-slate-50/50">
                          <td className="py-3 px-4 font-mono text-[11px] text-slate-600">
                            {formatDate(r.timestamp)}
                          </td>
                          <td className="py-3 px-4 font-medium text-slate-900">{r.model}</td>
                          <td className="py-3 px-4 text-slate-700">{r.prompt_tokens.toLocaleString()}</td>
                          <td className="py-3 px-4">
                            {r.cached_tokens > 0 ? (
                              <span className="font-semibold text-emerald-700 bg-emerald-50 px-2 py-0.5 rounded border border-emerald-200">
                                {r.cached_tokens.toLocaleString()}
                              </span>
                            ) : (
                              <span className="text-slate-400">0</span>
                            )}
                          </td>
                          <td className="py-3 px-4 text-slate-700">{r.completion_tokens.toLocaleString()}</td>
                          <td className="py-3 px-4 font-medium text-slate-800">{r.total_tokens.toLocaleString()}</td>
                          <td className="py-3 px-4 text-slate-600">{r.latency_ms.toFixed(0)} ms</td>
                          <td className="py-3 px-4 font-mono text-[11px] text-slate-700">
                            {formatCurrency(r.cost_estimate_usd)}
                          </td>
                          <td className="py-3 px-4">
                            {r.success ? (
                              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-800 bg-emerald-50 border border-emerald-200 px-2 py-0.5 rounded-full">
                                <CheckCircle2 className="w-3 h-3 text-emerald-600" />
                                Success
                              </span>
                            ) : (
                              <span className="inline-flex items-center gap-1 text-[11px] font-medium text-red-800 bg-red-50 border border-red-200 px-2 py-0.5 rounded-full" title={r.error_type || 'Error'}>
                                <XCircle className="w-3 h-3 text-red-600" />
                                {r.error_type || 'Failed'}
                              </span>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {/* Pagination Controls */}
              {history.total_pages > 1 && (
                <div className="px-6 py-3 border-t border-slate-200 bg-slate-50/50 flex items-center justify-between text-xs">
                  <button
                    onClick={() => setHistoryPage((p) => Math.max(1, p - 1))}
                    disabled={historyPage <= 1}
                    className="px-3 py-1.5 border border-slate-200 rounded bg-white text-slate-700 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
                  >
                    Previous
                  </button>
                  <span className="text-slate-600 font-medium">
                    Page {history.page} of {history.total_pages}
                  </span>
                  <button
                    onClick={() => setHistoryPage((p) => Math.min(history.total_pages, p + 1))}
                    disabled={historyPage >= history.total_pages}
                    className="px-3 py-1.5 border border-slate-200 rounded bg-white text-slate-700 hover:bg-slate-50 disabled:opacity-40 cursor-pointer"
                  >
                    Next
                  </button>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Tab 4: Model Breakdown */}
        {!loading && activeTab === 'models' && modelStats && (
          <div className="bg-white border border-[#E6E4DD] rounded-xl shadow-xs overflow-hidden">
            <div className="px-6 py-4 border-b border-[#E6E4DD] flex items-center justify-between">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">Per-Model Groq Usage Distribution</h3>
                <p className="text-xs text-slate-500 mt-0.5">Token consumption, cache efficiency, and estimated costs per model.</p>
              </div>
            </div>

            {modelStats.models.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-500">
                No model telemetry recorded yet.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                    <tr>
                      <th className="py-3 px-4 font-semibold">Model Name</th>
                      <th className="py-3 px-4 font-semibold">Requests</th>
                      <th className="py-3 px-4 font-semibold">Prompt Tokens</th>
                      <th className="py-3 px-4 font-semibold">Output Tokens</th>
                      <th className="py-3 px-4 font-semibold text-emerald-700">Cached Tokens</th>
                      <th className="py-3 px-4 font-semibold">Cache Hit Rate</th>
                      <th className="py-3 px-4 font-semibold">Avg Latency</th>
                      <th className="py-3 px-4 font-semibold">Est. Cost</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {modelStats.models.map((m) => (
                      <tr key={m.model} className="hover:bg-slate-50/50">
                        <td className="py-3 px-4 font-medium text-slate-900 font-mono text-[11px]">{m.model}</td>
                        <td className="py-3 px-4 text-slate-700">
                          {m.requests} <span className="text-slate-400">({m.successful_requests} ok)</span>
                        </td>
                        <td className="py-3 px-4 text-slate-700">{m.prompt_tokens.toLocaleString()}</td>
                        <td className="py-3 px-4 text-slate-700">{m.completion_tokens.toLocaleString()}</td>
                        <td className="py-3 px-4 font-semibold text-emerald-700">
                          {m.cached_tokens.toLocaleString()}
                        </td>
                        <td className="py-3 px-4">
                          <span className="px-2 py-0.5 rounded-full font-medium text-[11px] bg-emerald-50 text-emerald-800 border border-emerald-200">
                            {m.cache_hit_rate}%
                          </span>
                        </td>
                        <td className="py-3 px-4 text-slate-600">{m.average_latency_ms.toFixed(0)} ms</td>
                        <td className="py-3 px-4 font-mono font-medium text-slate-900">
                          {formatCurrency(m.estimated_cost_usd)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </main>

      {/* Admin Key Configuration Modal */}
      {isKeyModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-xs p-4">
          <div className="bg-white rounded-xl border border-slate-200 shadow-xl max-w-md w-full p-6 space-y-4">
            <div className="flex items-center gap-3 text-slate-900">
              <div className="p-2 rounded-lg bg-indigo-50 text-indigo-600">
                <Key className="w-5 h-5" />
              </div>
              <div>
                <h3 className="font-semibold text-sm">Configure Administrative Access Key</h3>
                <p className="text-xs text-slate-500">Enforces backend authentication on /api/admin/usage</p>
              </div>
            </div>

            <div className="space-y-2">
              <label className="text-xs font-medium text-slate-700">Admin API Key</label>
              <input
                type="password"
                value={keyInput}
                onChange={(e) => setKeyInput(e.target.value)}
                placeholder="Enter ADMIN_API_KEY"
                className="w-full px-3 py-2 border border-slate-300 rounded-lg text-xs font-mono focus:ring-2 focus:ring-indigo-500 focus:outline-hidden"
              />
              <p className="text-[11px] text-slate-500">
                Default local development key: <code className="bg-slate-100 px-1 py-0.5 rounded">{DEFAULT_DEV_ADMIN_KEY}</code>
              </p>
            </div>

            <div className="flex items-center justify-end gap-2 pt-2">
              <button
                onClick={() => setIsKeyModalOpen(false)}
                className="px-3 py-1.5 border border-slate-200 rounded-lg text-xs font-medium text-slate-700 hover:bg-slate-50 cursor-pointer"
              >
                Cancel
              </button>
              <button
                onClick={handleSaveKey}
                className="px-4 py-1.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-lg text-xs font-medium shadow-xs transition-colors cursor-pointer"
              >
                Save & Authenticate
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
