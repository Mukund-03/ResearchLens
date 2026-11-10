import { isAxiosError } from 'axios';

export function authErrorMessage(error: unknown, fallback = 'Authentication failed. Please try again.'): string {
  if (isAxiosError(error)) {
    const detail: unknown = error.response?.data?.detail;
    if (typeof detail === 'string' && detail.length <= 1200) return detail;
    if (!error.response) return 'ResearchLens could not reach the API. Check that the backend is running.';
    return fallback;
  }
  return error instanceof Error ? error.message : fallback;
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
