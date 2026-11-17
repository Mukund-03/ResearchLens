import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import type { Session } from '@supabase/supabase-js';
import { Navigate, useLocation } from 'react-router-dom';
import { supabase, safeReturn } from './supabase';
import { apiClient } from '../api/client';
import { authErrorMessage } from './errors';
import { loadSession, validateAccount } from './session';
import type { Account } from './session';
import { clearUserFigureCache } from '../cache/figureCache';

export type { Account } from './session';
export interface RefreshOptions { background?: boolean; forceSessionRefresh?: boolean }
export function shouldRefreshAccountOnAuthEvent(event: string, next: Session | null, current: Account | null): boolean {
  return Boolean(next && (!current || next.user.id !== current.user_id || (next.user.email && next.user.email !== current.email) || event === 'USER_UPDATED'));
}
export const AuthContext = createContext<{
  session: Session | null; account: Account | null; loading: boolean; error: string | null; isRecovery: boolean;
  refresh: (opts?: RefreshOptions) => Promise<Account | null>; exitRecovery: () => void;
}>({ session: null, account: null, loading: true, error: null, isRecovery: false, refresh: async () => null, exitRecovery: () => {} });
export const useAuth = () => useContext(AuthContext);
const recoveryUrl = () => typeof window !== 'undefined' && (window.location.pathname === '/reset-password' || window.location.hash.includes('type=recovery') || window.location.search.includes('type=recovery'));

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [account, setAccount] = useState<Account | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [isRecovery, setIsRecovery] = useState(recoveryUrl);
  const recoveryRef = useRef(isRecovery);
  const accountRef = useRef<Account | null>(null);
  const sequence = useRef(0);
  const alive = useRef(false);
  const flight = useRef<{ promise: Promise<Account | null>; forced: boolean } | null>(null);
  accountRef.current = account;

  const exitRecovery = useCallback(() => { recoveryRef.current = false; setIsRecovery(false); }, []);
  const refresh = useCallback((opts?: RefreshOptions): Promise<Account | null> => {
    if (recoveryRef.current) { setLoading(false); return Promise.resolve(null); }
    if (flight.current) {
      if (opts?.forceSessionRefresh && !flight.current.forced) return flight.current.promise.then(() => refresh(opts));
      return flight.current.promise;
    }
    const epoch = ++sequence.current;
    if (!accountRef.current) setLoading(true);
    setError(null);
    let promise!: Promise<Account | null>;
    promise = (async () => {
      try {
        const next = await loadSession(supabase, { forceRefresh: opts?.forceSessionRefresh });
        if (!alive.current || epoch !== sequence.current) return null;
        setSession(next);
        if (!next) { accountRef.current = null; setAccount(null); return null; }
        if (accountRef.current && accountRef.current.user_id !== next.user.id) { accountRef.current = null; setAccount(null); setLoading(true); }
        const response = await apiClient.get<Account>('/api/me', { headers: { Authorization: 'Bearer ' + next.access_token } });
        const validated = validateAccount(response.data, next);
        if (alive.current && epoch === sequence.current) { accountRef.current = validated; setAccount(validated); return validated; }
      } catch (failure: unknown) {
        if (alive.current && epoch === sequence.current) {
          setError(authErrorMessage(failure, 'Unable to verify your account. Please try again.'));
          const status = (failure as { response?: { status?: number }; status?: number })?.response?.status ?? (failure as { status?: number })?.status;
          const code = (failure as { code?: string })?.code;
          if (status === 401 || status === 403 || ['refresh_token_not_found', 'refresh_token_already_used', 'session_not_found'].includes(code || '') || (failure instanceof Error && failure.message === 'ResearchLens could not validate your account. Please sign in again.')) {
            accountRef.current = null; setAccount(null);
            setSession(null);
          }
        }
      } finally {
        if (flight.current?.promise === promise) flight.current = null;
        if (alive.current && epoch === sequence.current) setLoading(false);
      }
      return null;
    })();
    flight.current = { promise, forced: Boolean(opts?.forceSessionRefresh) };
    return promise;
  }, []);

  useEffect(() => {
    alive.current = true;
    const timers = new Set<ReturnType<typeof setTimeout>>();
    const invalidate = () => {
      sequence.current++; flight.current = null; clearUserFigureCache(accountRef.current?.user_id);
      accountRef.current = null; setSession(null); setAccount(null); setError(null); setLoading(false);
      recoveryRef.current = false; setIsRecovery(false);
    };
    const subscription = supabase?.auth.onAuthStateChange((event, next) => {
      if (!alive.current || event === 'INITIAL_SESSION') return;
      if (event === 'SIGNED_OUT') { invalidate(); return; }
      if (event === 'PASSWORD_RECOVERY' || recoveryUrl()) {
        sequence.current++; flight.current = null; recoveryRef.current = true; setIsRecovery(true);
        accountRef.current = null; setSession(next); setAccount(null); setLoading(false); return;
      }
      setSession(next);
      if (next && accountRef.current && next.user.id !== accountRef.current.user_id) {
        sequence.current++; flight.current = null; clearUserFigureCache(accountRef.current.user_id);
        accountRef.current = null; setAccount(null); setLoading(true);
      }
      if (!shouldRefreshAccountOnAuthEvent(event, next, accountRef.current)) return;
      // Never await SDK calls inside its auth callback/lock.
      const timer = setTimeout(() => { timers.delete(timer); if (alive.current) void refresh({ background: true }); }, 0);
      timers.add(timer);
    });
    window.addEventListener('researchlens:session-expired', invalidate);
    void refresh();
    return () => {
      alive.current = false; sequence.current++; flight.current = null; timers.forEach(clearTimeout);
      subscription?.data.subscription.unsubscribe(); window.removeEventListener('researchlens:session-expired', invalidate);
    };
  }, [refresh]);
  return <AuthContext.Provider value={{ session, account, loading, error, isRecovery, refresh, exitRecovery }}>{children}</AuthContext.Provider>;
}

export function ProtectedRoute({ children, admin = false }: { children: ReactNode; admin?: boolean }) {
  const { session, account, loading, error, isRecovery, refresh } = useAuth();
  const location = useLocation();
  if (isRecovery) return <Navigate replace to="/reset-password"/>;
  if (loading && !account) return <div className="min-h-screen bg-academic-bg flex items-center justify-center p-6"><div role="status" className="space-y-3"><div className="h-8 w-8 rounded-full border-2 border-academic-olive border-t-transparent animate-spin"/><p>Opening your research library…</p></div></div>;
  if (!account && error) return <div className="max-w-lg mx-auto product-card p-6 mt-12 space-y-4" role="alert"><h1 className="font-semibold">We couldn't verify your account</h1><p>{error}</p><button className="primary-button" onClick={() => void refresh()}>Try again</button><button className="product-link ml-2" onClick={() => void supabase?.auth.signOut()}>Sign out</button></div>;
  if (!session) return <Navigate replace to={'/login?returnTo=' + encodeURIComponent(safeReturn(location.pathname + location.search))}/>;
  if (!account) return <div className="p-8">Please verify your email to continue.<button className="product-link" onClick={() => void refresh()}>Check again</button></div>;
  if (admin && account.profile.role !== 'ADMIN') return <Navigate replace to="/library"/>;
  return <>{error && <div role="status" className="session-notice">Connection interrupted. Your workspace is still open. <button onClick={() => void refresh({ background: true })}>Reconnect</button></div>}{children}</>;
}
