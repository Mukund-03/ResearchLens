/** Controlled product messages. Never echo a server/SDK exception body. */
export function userError(error: unknown, fallback = "We couldn't complete that action. Please try again."): string {
  const status = (error as { response?: { status?: number }; status?: number })?.response?.status ?? (error as { status?: number })?.status;
  if (status === 401) return 'Your session has expired. Please sign in again.';
  if (status === 403) return 'This action is not available for your account.';
  if (status === 404) return 'This paper or resource is no longer available. Return to your library.';
  if (status === 409) return 'This paper has changed. Refresh the page before trying again.';
  if (status === 413) return 'An upload limit has been reached. Try a smaller PDF or remove unused papers.';
  if (status === 400 || status === 422) return 'Please check your input and try again.';
  if (status === 429) return 'Please wait a moment before trying again.';
  if (status && status >= 500) return 'ResearchLens is temporarily unavailable. Please try again shortly.';
  return fallback;
}
