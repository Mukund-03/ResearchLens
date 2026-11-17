import { isAxiosError } from 'axios';

export function authErrorMessage(error: unknown, fallback = 'Authentication failed. Please try again.'): string {
  if (isAxiosError(error)) {
    const status = error.response?.status;
    if (status === 401) return 'Your session has expired. Please sign in again.';
    if (status === 403) return 'Your account does not have access to this action.';
    if (status === 429) return 'Please wait a moment before trying again.';
    if (!error.response || (status && status >= 500)) return 'We could not verify your account right now. Check your connection and try again.';
    return fallback;
  }
  const code = (error as { code?: string })?.code;
  const messages: Record<string, string> = {
    invalid_credentials: 'The email or password is incorrect.', email_not_confirmed: 'Check your inbox and confirm your email before signing in.',
    user_already_exists: 'An account already exists for this email. Try signing in.', weak_password: 'Choose a stronger password.',
    over_request_rate_limit: 'Please wait a moment before trying again.', otp_expired: 'This link has expired. Request a new one.',
    refresh_token_not_found: 'Your session has expired. Please sign in again.', refresh_token_already_used: 'Your session has expired. Please sign in again.',
  };
  return code && messages[code] ? messages[code] : fallback;
}

/** Provider URL descriptions may contain arbitrary text; show a controlled message. */
export function redirectError(url: URL): string | null {
  const fragment = new URLSearchParams(url.hash.slice(1));
  const code = url.searchParams.get('error_code') || fragment.get('error_code');
  const error = url.searchParams.get('error') || fragment.get('error');
  const hasError = code || error || url.searchParams.has('error_description') || fragment.has('error_description');
  if (!hasError) return null;
  if (error === 'access_denied') return 'Sign-in was cancelled or access was denied. Please try again.';
  if (code === 'otp_expired' || code === 'flow_state_expired') {
    return 'This authentication link has expired or was already used. Request a new link.';
  }
  return 'The authentication link could not be verified. Please start the request again.';
}

export interface RedirectNotice {
  kind: 'partial_email_change' | 'info';
  title: string;
  message: string;
}

/** Supabase double-confirmation email changes redirect step 1 with #message=... rather than ?code= or ?error=. */
export function redirectNotice(url: URL): RedirectNotice | null {
  const fragment = new URLSearchParams(url.hash.slice(1));
  const raw = (url.searchParams.get('message') || fragment.get('message') || '').trim();
  if (!raw) return null;
  const normalized = raw.toLowerCase();
  if (normalized.includes('confirmation link accepted') && normalized.includes('other email')) {
    return {
      kind: 'partial_email_change',
      title: 'First Confirmation Accepted (Step 1 of 2)',
      message:
        'This confirmation link was accepted, so your registered email has NOT changed yet. Secure email change requires clicking the confirmation link sent to BOTH your new email inbox and your current email inbox before updating your account email.',
    };
  }
  return {
    kind: 'info',
    title: 'Verification Step Recorded',
    message:
      'Your verification link was processed. If this action requires confirming a second email address, check your other inbox as well, then refresh your profile verification status.',
  };
}
