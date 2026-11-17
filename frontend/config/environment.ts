/** Validate public build values without ever including their values in errors. */
export function validateBuildEnvironment(env: Record<string, string>): void {
  for (const name of ['VITE_API_BASE_URL', 'VITE_SUPABASE_URL', 'VITE_SUPABASE_PUBLISHABLE_KEY']) {
    if (!env[name]?.trim() || env[name].startsWith('YOUR_')) throw new Error(`Set ${name} before building ResearchLens.`);
  }
  for (const name of ['VITE_API_BASE_URL', 'VITE_SUPABASE_URL']) {
    let url: URL;
    try { url = new URL(env[name]); } catch { throw new Error(`Invalid ${name}.`); }
    if (url.username || url.password || url.search || url.hash || url.pathname !== '/') throw new Error(`Invalid ${name}.`);
    if (url.protocol !== 'https:' && !(env.APP_ENV !== 'production' && url.protocol === 'http:' && ['localhost', '127.0.0.1'].includes(url.hostname))) throw new Error(`${name} must use HTTPS for deployment.`);
    if (env.APP_ENV === 'production' && ['localhost', '127.0.0.1'].includes(url.hostname)) throw new Error(`${name} must use a deployed host.`);
  }
  const key = env.VITE_SUPABASE_PUBLISHABLE_KEY;
  if (key.startsWith('sb_secret_')) throw new Error('Use a Supabase publishable key in the frontend.');
  if (key.startsWith('eyJ')) {
    try {
      const payload = JSON.parse(Buffer.from(key.split('.')[1], 'base64url').toString('utf8'));
      if (payload.role !== 'anon') throw new Error();
    } catch { throw new Error('Use a Supabase publishable or legacy anon key in the frontend.'); }
  }
  if (Object.keys(env).some(name => name.startsWith('VITE_') && /(SECRET|PASSWORD|DATABASE_URL|JINA_API_KEY|GROQ_API_KEY|SERVICE_ROLE|ADMIN_API_KEY)/.test(name))) throw new Error('Remove server credentials from VITE_* build variables.');
}
