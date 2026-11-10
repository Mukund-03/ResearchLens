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
export interface RefreshOptions {
  background?: boolean;
}
export const AuthContext = createContext<{
  session: Session | null;
  account: Account | null;
  loading: boolean;
  error: string | null;
  refresh: (opts?: RefreshOptions) => Promise<Account | null>;
}>({
  session: null,
  account: null,
  loading: true,
  error: null,
  refresh: async () => null,
});
export const useAuth = () => useContext(AuthContext);

export function AuthProvider({children}: {children: ReactNode}) {
  const [session, setSession] = useState<Session | null>(null);
  const [account, setAccount] = useState<Account | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const sequence = useRef(0);
  const accountRef = useRef<Account | null>(null);
  accountRef.current = account;

  const refresh = useCallback(async (opts?: RefreshOptions): Promise<Account | null> => {
    const isBackground = opts?.background ?? (accountRef.current !== null);
    const current = ++sequence.current;
    if (!isBackground) {
      setLoading(true);
      setAccount(null);
    }
    setError(null);
    try {
      const next = await loadSession(supabase);
      if (current !== sequence.current) return null;
      setSession(next);
      if (next) {
        const response = await apiClient.get<Account>('/api/me', {
          headers: { Authorization: 'Bearer ' + next.access_token },
        });
        const validated = validateAccount(response.data, next);
        if (current === sequence.current) {
          setAccount(validated);
          return validated;
        }
      } else {
        if (current === sequence.current) {
          setAccount(null);
        }
      }
    } catch (e: unknown) {
      if (current === sequence.current) {
        setError(authErrorMessage(e, 'Account validation failed'));
        // If an explicit non-background validation failed or unauthorized, ensure account is null
        if (!isBackground) {
          setAccount(null);
        }
      }
    } finally {
      if (current === sequence.current && !isBackground) {
        setLoading(false);
      }
    }
    return null;
  }, []);

  useEffect(() => {
    let active = true;
    const pending = new Set<ReturnType<typeof setTimeout>>();

    // Initial session load
    void (async () => {
      const current = ++sequence.current;
      setLoading(true);
      try {
        const next = await loadSession(supabase);
        if (!active || current !== sequence.current) return;
        setSession(next);
        if (next) {
          const response = await apiClient.get<Account>('/api/me', {
            headers: { Authorization: 'Bearer ' + next.access_token },
          });
          const validated = validateAccount(response.data, next);
          if (active && current === sequence.current) {
            setAccount(validated);
          }
        }
      } catch (e: unknown) {
        if (active && current === sequence.current) {
          setError(authErrorMessage(e, 'Account validation failed'));
          setAccount(null);
        }
      } finally {
        if (active && current === sequence.current) {
          setLoading(false);
        }
      }
    })();

    const subscription = supabase?.auth.onAuthStateChange((event, next) => {
      if (!active || event === 'INITIAL_SESSION') return;

      if (event === 'TOKEN_REFRESHED') {
        // Token refreshed in background: update session token silently without wiping account or showing loading
        setSession(next);
        return;
      }

      if (event === 'SIGNED_OUT') {
        sequence.current++;
        clearUserFigureCache(accountRef.current?.user_id);
        setSession(null);
        setAccount(null);
        setError(null);
        setLoading(false);
        return;
      }

      if (event === 'SIGNED_IN') {
        // If the session belongs to the already validated user account, update session without blocking or refetching
        if (accountRef.current && next?.user?.id === accountRef.current.user_id) {
          setSession(next);
          return;
        }
        // If account switching or initial sign-in, do a full refresh
        setSession(next);
        const timer = setTimeout(() => {
          pending.delete(timer);
          if (active) void refresh({ background: false });
        }, 0);
        pending.add(timer);
        return;
      }

      // For USER_UPDATED or other events: background refresh
      setSession(next);
      const timer = setTimeout(() => {
        pending.delete(timer);
        if (active) void refresh({ background: true });
      }, 0);
      pending.add(timer);
    });

    return () => {
      active = false;
      sequence.current++;
      pending.forEach(clearTimeout);
      subscription?.data?.subscription?.unsubscribe();
    };
  }, [refresh]);

  return <AuthContext.Provider value={{session, account, loading, error, refresh}}>{children}</AuthContext.Provider>;
}

export function ProtectedRoute({children, admin = false}: {children: ReactNode; admin?: boolean}) {
  const {session, account, loading, error, refresh} = useAuth();
  const location = useLocation();

  // Only display blocking loader when there is no authenticated account yet
  if (loading && !account) return <p className="p-8">Checking your session…</p>;
  if (!session) return <Navigate replace to={'/login?returnTo='+encodeURIComponent(safeReturn(location.pathname+location.search))}/>;
  if (!account) return <div className="p-8"><p>{error || 'Verify your email and ensure your account is active.'}</p><button onClick={() => void refresh({ background: false })}>Retry</button><button onClick={() => void supabase?.auth.signOut()}>Sign out</button></div>;
  if (admin && account.profile.role !== 'ADMIN') return <Navigate replace to="/library"/>;
  return <>{children}</>;
}
