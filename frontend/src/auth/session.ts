import type { Session, SupabaseClient } from '@supabase/supabase-js';

import { redirectError } from './errors';

export interface Account {
  user_id: string; email: string; email_verified: boolean; avatar_url: string | null;
  profile: { role: 'USER' | 'ADMIN'; display_name: string | null; avatar_path: string | null; is_active: boolean };
}

export async function loadSession(
  client: SupabaseClient | null,
  options?: { forceRefresh?: boolean },
): Promise<Session | null> {
  if (!client) return null;
  // getSession waits for the client's automatic PKCE exchange and refreshes persisted tokens.
  const { data, error } = await client.auth.getSession();
  if (error) throw error;
  if (!data.session) return null;
  if (options?.forceRefresh && typeof client.auth.refreshSession === 'function') {
    const refreshed = await client.auth.refreshSession();
    if (refreshed.error) throw refreshed.error;
    return refreshed.data.session;
  }
  return data.session;
}

export async function verifyAuthRedirect(client: SupabaseClient | null, currentUrl: () => URL): Promise<void> {
  if (!client) throw new Error('Authentication is not configured yet.');
  const providerError = redirectError(currentUrl());
  const { error } = await client.auth.initialize();
  if (providerError) throw new Error(providerError);
  if (error || currentUrl().searchParams.has('code')) {
    throw new Error('This link could not establish a session. Open it in the same browser and origin that started the request, or request a new link.');
  }
  // detectSessionInUrl owns the exchange. Exchanging again here would reuse a one-time code.
}

export function validateAccount(value: Account, session: Session): Account {
  if (!value || value.user_id !== session.user.id || value.email_verified !== true
      || !value.profile || !['USER', 'ADMIN'].includes(value.profile.role)
      || value.profile.is_active !== true) {
    throw new Error('ResearchLens could not validate your account. Please sign in again.');
  }
  return value;
}
