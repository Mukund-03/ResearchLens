import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import type { Session } from '@supabase/supabase-js';
import { Navigate, useLocation } from 'react-router-dom';
import { supabase, safeReturn } from './supabase';
import { apiClient } from '../api/client';
import { authErrorMessage } from './errors';
import { loadSession, validateAccount } from './session';
import type { Account } from './session';

export type { Account } from './session';
export const AuthContext = createContext<{
  session: Session | null; account: Account | null; loading: boolean; error: string | null; refresh: () => Promise<Account | null>;
}>({session: null, account: null, loading: true, error: null, refresh: async () => null});
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({children}: {children: ReactNode}) {
  const [session, setSession] = useState<Session | null>(null);
  const [account, setAccount] = useState<Account | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const sequence = useRef(0);
  const refresh = useCallback(async (): Promise<Account | null> => {
    const current = ++sequence.current;
    setLoading(true); setAccount(null); setError(null);
    try {
      const next = await loadSession(supabase);
      if (current !== sequence.current) return null;
      setSession(next);
      if (next) {
        const response = await apiClient.get<Account>('/api/me', {headers: {Authorization: 'Bearer ' + next.access_token}});
        const validated = validateAccount(response.data, next);
        if (current === sequence.current) { setAccount(validated); return validated; }
      }
    } catch (e: unknown) {
      if (current === sequence.current) setError(authErrorMessage(e, 'Account validation failed'));
    } finally { if (current === sequence.current) setLoading(false); }
    return null;
  }, []);
  useEffect(() => {
    let active = true;
    const pending = new Set<ReturnType<typeof setTimeout>>();
    void refresh();
    const subscription = supabase?.auth.onAuthStateChange((event, next) => {
      if (!active || event === 'INITIAL_SESSION') return;
      // Leave the Auth client's callback before calling getSession again.
      setSession(next); setAccount(null); setError(null); setLoading(true); sequence.current++;
      const timer = setTimeout(() => { pending.delete(timer); if (active) void refresh(); }, 0);
      pending.add(timer);
    });
    return () => {
      active = false; sequence.current++; pending.forEach(clearTimeout);
      subscription?.data.subscription.unsubscribe();
    };
  }, [refresh]);
  return <AuthContext.Provider value={{session, account, loading, error, refresh}}>{children}</AuthContext.Provider>;
}

export function ProtectedRoute({children, admin = false}: {children: ReactNode; admin?: boolean}) {
  const {session, account, loading, error, refresh} = useAuth();
  const location = useLocation();
  if (loading) return <p className="p-8">Checking your session…</p>;
  if (!session) return <Navigate replace to={'/login?returnTo='+encodeURIComponent(safeReturn(location.pathname+location.search))}/>;
  if (!account) return <div className="p-8"><p>{error || 'Verify your email and ensure your account is active.'}</p><button onClick={() => void refresh()}>Retry</button><button onClick={() => void supabase?.auth.signOut()}>Sign out</button></div>;
  if (admin && account.profile.role !== 'ADMIN') return <Navigate replace to="/library"/>;
  return <>{children}</>;
}
