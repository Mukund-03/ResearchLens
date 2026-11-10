import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { supabase, safeReturn } from '../auth/supabase';
import { useAuth } from '../auth/AuthProvider';
import { Navbar } from '../components/Navbar';
import { authCallbackUrl, clearReturnDestination, returnDestination } from '../auth/navigation';
import { authErrorMessage } from '../auth/errors';
import { verifyAuthRedirect } from '../auth/session';

export function AuthPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const {session, account, loading, error: accountError, refresh} = useAuth();
  const mode = location.pathname;
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [resetReady, setResetReady] = useState(false);
  const target = safeReturn(new URLSearchParams(location.search).get('returnTo'));
  useEffect(() => {
    let active = true;
    setMessage(''); setPassword(''); setResetReady(false);
    if (mode === '/reset-password') {
      void verifyAuthRedirect(supabase, () => new URL(window.location.href))
        .then(() => { if (active) setResetReady(true); })
        .catch(error => { if (active) setMessage(authErrorMessage(error)); });
    }
    return () => { active = false; };
  }, [mode]);
  const callback = () => authCallbackUrl(window.location.origin, target, window.sessionStorage);
  const submit = async (event: React.FormEvent) => {
    event.preventDefault(); setBusy(true); setMessage('');
    if (!supabase) { setMessage('Authentication is not configured yet.'); setBusy(false); return; }
    try {
      if (mode === '/register') {
        const {data, error} = await supabase.auth.signUp({email, password, options:{emailRedirectTo: callback()}});
        if (error) throw error;
        if (data.session) throw new Error('Email verification must be enabled by the operator before registration is used.');
        setMessage('Check your email to confirm your address and open ResearchLens. Use the same browser that started signup.');
      } else if (mode === '/forgot-password') {
        const {error} = await supabase.auth.resetPasswordForEmail(email, {redirectTo: window.location.origin+'/reset-password'});
        if (error) throw error;
        setMessage('If this account exists, you will receive a password reset email.');
      } else if (mode === '/reset-password') {
        if (!resetReady || !session) throw new Error('Request a new password reset link and open it in the same browser that requested it.');
        const {error} = await supabase.auth.updateUser({password});
        if (error) throw error;
        setMessage('Password updated. You can return to your library.');
      } else {
        const {error} = await supabase.auth.signInWithPassword({email, password});
        if (error) throw error;
        if (await refresh()) navigate(target, {replace:true});
      }
    } catch (e) { setMessage(authErrorMessage(e)); }
    finally { setBusy(false); }
  };
  const google = async () => {
    if (!supabase) { setMessage('Authentication is not configured yet.'); return; }
    setBusy(true); setMessage('');
    try {
      const {error} = await supabase.auth.signInWithOAuth({provider:'google', options:{redirectTo:callback()}});
      if (error) throw error;
    } catch (error) { setMessage(authErrorMessage(error)); }
    finally { setBusy(false); }
  };
  return <><Navbar/><main className="mx-auto max-w-md p-8 space-y-4">
    <h1 className="text-2xl font-semibold">{mode === '/register' ? 'Create your account' : mode === '/forgot-password' ? 'Reset your password' : mode === '/reset-password' ? 'Choose a new password' : 'Welcome back'}</h1>
    <form className="space-y-4" onSubmit={submit}>
      {mode !== '/reset-password' && <label className="block">Email<input className="block w-full border rounded p-2" type="email" autoComplete="email" required value={email} onChange={e=>setEmail(e.target.value)}/></label>}
      {mode !== '/forgot-password' && <label className="block">Password<input className="block w-full border rounded p-2" type="password" autoComplete={mode === '/login' ? 'current-password' : 'new-password'} minLength={8} required value={password} onChange={e=>setPassword(e.target.value)}/></label>}
      <button className="rounded bg-[#626B45] text-white px-4 py-2 disabled:opacity-50" disabled={busy || (mode === '/reset-password' && (!resetReady || !session))}>Continue</button>
    </form>
    {(mode === '/login' || mode === '/register') && <button disabled={busy} className="border rounded px-4 py-2 disabled:opacity-50" onClick={()=>void google()}>Continue with Google</button>}
    <p role="status">{message || (mode === '/reset-password' && !session && !loading ? 'Request a password reset email before choosing a new password.' : session && !account ? accountError : '')}</p>
    {session && !account && accountError && mode === '/login' && <button disabled={busy || loading} onClick={async () => { if (await refresh()) navigate(target, {replace:true}); }}>Retry opening ResearchLens</button>}
    <div className="flex flex-wrap gap-4"><Link to="/login">Sign in</Link><Link to="/register">Register</Link><Link to="/forgot-password">Forgot password?</Link><Link to="/library">Library</Link></div>
  </main></>;
}

export function AuthCallback() {
  const {session, account, loading, error, refresh} = useAuth();
  const location = useLocation();
  const [target] = useState(() => returnDestination(location.search, window.sessionStorage));
  const [redirectReady, setRedirectReady] = useState(false);
  const [redirectIssue, setRedirectIssue] = useState<string | null>(null);
  const navigate = useNavigate();
  useEffect(() => {
    let active = true;
    void verifyAuthRedirect(supabase, () => new URL(window.location.href))
      .then(() => { if (active) setRedirectReady(true); })
      .catch(error => { if (active) setRedirectIssue(authErrorMessage(error)); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (redirectReady && !loading && session && account && !error) {
      clearReturnDestination(window.sessionStorage);
      navigate(target, {replace:true});
    }
  }, [redirectReady, loading, session, account, error, target, navigate]);
  return <main className="p-8 space-y-4"><p role="status">{redirectIssue || error || (loading || !redirectReady ? 'Completing sign-in…' : 'No session was established. If you verified your email, sign in to continue.')}</p>
    {redirectReady && session && !account && !loading && <button onClick={() => void refresh()}>Retry account validation</button>}
    <Link to={'/login?returnTo=' + encodeURIComponent(target)}>Return to sign in</Link>
  </main>;
}
