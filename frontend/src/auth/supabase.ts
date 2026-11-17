import { createClient } from '@supabase/supabase-js';
const url = import.meta.env.VITE_SUPABASE_URL;
const key = import.meta.env.VITE_SUPABASE_PUBLISHABLE_KEY;
export const supabase = url && key ? createClient(url, key, {
  auth: { persistSession: import.meta.env.VITE_AUTH_PERSIST_SESSION !== 'false', autoRefreshToken: true, detectSessionInUrl: true, flowType: 'pkce' },
}) : null;
export { safeReturn } from './navigation';
