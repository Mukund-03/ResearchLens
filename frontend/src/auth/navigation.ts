/** Only known same-origin workspace routes can be used as login destinations. */
export function safeReturn(value: string | null): string {
  return value && /^\/(library|profile|workspace\/[^/?#]+|admin\/usage)(\?[^#]*)?$/.test(value)
    && !/[\\\r\n]/.test(value) ? value : '/library';
}

const RETURN_KEY = 'researchlens.auth.returnTo';

export function authCallbackUrl(origin: string, target: string, storage: Pick<Storage, 'setItem'>): string {
  try { storage.setItem(RETURN_KEY, safeReturn(target)); } catch { /* Storage failure still permits sign-in. */ }
  // Keep the provider redirect exactly equal to the operator's callback allowlist.
  return origin + '/auth/callback';
}

export function returnDestination(search: string, storage: Pick<Storage, 'getItem'>): string {
  const legacyTarget = new URLSearchParams(search).get('returnTo');
  if (legacyTarget !== null) return safeReturn(legacyTarget);
  try { return safeReturn(storage.getItem(RETURN_KEY)); } catch { return '/library'; }
}

export function clearReturnDestination(storage: Pick<Storage, 'removeItem'>): void {
  try { storage.removeItem(RETURN_KEY); } catch { /* No credential is stored here. */ }
}
