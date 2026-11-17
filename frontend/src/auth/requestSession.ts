/** Subject comparison is a replay fence, never an authorization decision. */
export function bearerSubject(value: unknown): string | null {
  if (typeof value !== 'string' || !value.startsWith('Bearer ')) return null;
  try {
    const payload = JSON.parse(atob(value.slice(7).split('.')[1].replace(/-/g, '+').replace(/_/g, '/')));
    return typeof payload.sub === 'string' ? payload.sub : null;
  } catch { return null; }
}
