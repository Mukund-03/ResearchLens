import { useEffect, useState } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import {
  Layers,
  Mail,
  User,
  ArrowRight,
  AlertCircle,
  CheckCircle2,
  RefreshCw,
  KeyRound,
  ShieldAlert,
} from 'lucide-react';
import { supabase, safeReturn } from '../auth/supabase';
import { useAuth } from '../auth/AuthProvider';
import { Navbar } from '../components/Navbar';
import { authCallbackUrl, clearReturnDestination, returnDestination } from '../auth/navigation';
import { authErrorMessage, redirectNotice } from '../auth/errors';
import { verifyAuthRedirect } from '../auth/session';
import { PasswordInput } from '../components/PasswordInput';

export function AuthPage() {
  const location = useLocation();
  const navigate = useNavigate();
  const { session, account, loading, isRecovery, error: accountError, refresh, exitRecovery } = useAuth();
  const mode = location.pathname;
  const [fullName, setFullName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [message, setMessage] = useState('');
  const [isSuccess, setIsSuccess] = useState(false);
  const [busy, setBusy] = useState(false);
  const target = safeReturn(new URLSearchParams(location.search).get('returnTo'));

  // If already authenticated and not in recovery mode, navigate to target / home
  useEffect(() => {
    if ((mode === '/login' || mode === '/register') && session && account && !loading && !isRecovery) {
      navigate(target || '/', { replace: true });
    }
  }, [mode, session, account, loading, isRecovery, navigate, target]);

  useEffect(() => {
    let active = true;
    setMessage('');
    setIsSuccess(false);
    setPassword('');
    setConfirmPassword('');

    if (mode === '/reset-password') {
      void verifyAuthRedirect(supabase, () => new URL(window.location.href))
        .catch((error) => {
          if (active) setMessage(authErrorMessage(error));
        });
    }
    return () => {
      active = false;
    };
  }, [mode]);

  const callback = () => authCallbackUrl(window.location.origin, target, window.sessionStorage);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setMessage('');
    setIsSuccess(false);

    if (!supabase) {
      setMessage('Authentication is not configured yet.');
      setBusy(false);
      return;
    }

    try {
      if (mode === '/register') {
        const trimmedName = fullName.trim();
        if (!trimmedName || trimmedName.length < 2) {
          throw new Error('Please enter your full name (minimum 2 characters).');
        }
        if (trimmedName.length > 100) {
          throw new Error('Full name cannot exceed 100 characters.');
        }
        if (password.length < 8) {
          throw new Error('Password must be at least 8 characters long.');
        }
        if (password !== confirmPassword) {
          throw new Error('Passwords do not match. Please re-enter.');
        }

        const { data, error } = await supabase.auth.signUp({
          email: email.trim(),
          password,
          options: {
            data: {
              full_name: trimmedName,
            },
            emailRedirectTo: callback(),
          },
        });
        if (error) throw error;
        if (data.session) {
          throw new Error('Email verification must be enabled by the operator before registration is used.');
        }
        setIsSuccess(true);
        setMessage('Check your email to confirm your address and open ResearchLens. Use the same browser that started signup.');
      } else if (mode === '/forgot-password') {
        const { error } = await supabase.auth.resetPasswordForEmail(email.trim(), {
          redirectTo: window.location.origin + '/reset-password',
        });
        if (error) throw error;
        setIsSuccess(true);
        setMessage('If an account exists with this email, you will receive a secure password reset link shortly.');
      } else if (mode === '/reset-password') {
        if (!session) {
          throw new Error('This password reset link is invalid, expired, or has already been used. Please request a new link.');
        }
        if (password.length < 8) {
          throw new Error('Password must be at least 8 characters long.');
        }
        if (password !== confirmPassword) {
          throw new Error('Passwords do not match. Please re-enter your new password.');
        }

        const client = supabase;
        const { error } = await client.auth.updateUser({ password });
        if (error) throw error;

        // Immediately sign out globally and clear recovery session
        await client.auth.signOut({ scope: 'global' }).catch(() => client.auth.signOut());
        exitRecovery();
        setIsSuccess(true);
        setMessage('Your password has been reset successfully. Please sign in with your new credentials.');
        setPassword('');
        setConfirmPassword('');
      } else {
        const { error } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
        if (error) throw error;
        setIsSuccess(true);
        setMessage('Signed in successfully. Taking you to your research workspace…');
        const acc = await refresh();
        if (acc) {
          setTimeout(() => {
            navigate(target || '/', { replace: true });
          }, 450);
        }
      }
    } catch (e) {
      setIsSuccess(false);
      setMessage(authErrorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const google = async () => {
    if (!supabase) {
      setMessage('Authentication is not configured yet.');
      return;
    }
    setBusy(true);
    setMessage('');
    setIsSuccess(false);
    try {
      const { error } = await supabase.auth.signInWithOAuth({
        provider: 'google',
        options: { redirectTo: callback() },
      });
      if (error) throw error;
    } catch (error) {
      setMessage(authErrorMessage(error));
    } finally {
      setBusy(false);
    }
  };

  const isResetDisabled = mode === '/reset-password' && !session;

  return (
    <div className="min-h-screen bg-[#FDFCF8] text-[#252821] flex flex-col font-sans">
      <Navbar />

      <main className="flex-1 flex items-center justify-center px-4 py-10 sm:px-6 lg:px-8">
        <div className="w-full max-w-md space-y-6">
          {/* Card Container */}
          <div className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-2xl p-6 sm:p-8 shadow-xs space-y-6">
            {/* Header Brand & Titles */}
            <div className="text-center space-y-2">
              <div className="inline-flex h-11 w-11 items-center justify-center rounded-xl bg-[#626B45] text-white shadow-2xs mx-auto">
                {mode === '/forgot-password' || mode === '/reset-password' ? (
                  <KeyRound className="h-5 w-5 text-[#FDFCF8]" />
                ) : (
                  <Layers className="h-5 w-5 text-[#FDFCF8]" />
                )}
              </div>

              <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-[#252821]">
                {mode === '/register'
                  ? 'Create your Account'
                  : mode === '/forgot-password'
                  ? 'Reset your Password'
                  : mode === '/reset-password'
                  ? 'Set New Password'
                  : 'Welcome back'}
              </h1>

              <p className="text-xs text-[#73766F] leading-relaxed max-w-xs mx-auto">
                {mode === '/register'
                  ? 'Sign up to analyze papers, preserve citations, and explore layout-aware insights.'
                  : mode === '/forgot-password'
                  ? 'Enter your registered email address and we will send you a password recovery link.'
                  : mode === '/reset-password'
                  ? 'Choose a strong new password with at least 8 characters for your ResearchLens account.'
                  : 'Enter your credentials to access your scientific paper workspace.'}
              </p>
            </div>

            {/* Google OAuth Option (Only on Login and Register) */}
            {(mode === '/login' || mode === '/register') && (
              <div className="space-y-4">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void google()}
                  className="w-full flex items-center justify-center gap-3 py-2.5 px-4 rounded-lg border border-[#EAE8E0] bg-[#FFFFFF] hover:bg-[#F5F4EE] text-xs font-semibold text-[#252821] shadow-2xs transition-all disabled:opacity-50 cursor-pointer"
                >
                  <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24">
                    <path
                      fill="#4285F4"
                      d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
                    />
                    <path
                      fill="#34A853"
                      d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
                    />
                    <path
                      fill="#FBBC05"
                      d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.06H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.94l2.85-2.22.81-.63z"
                    />
                    <path
                      fill="#EA4335"
                      d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.06l3.66 2.84c.87-2.6 3.3-4.52 6.16-4.52z"
                    />
                  </svg>
                  <span>Continue with Google</span>
                </button>

                <div className="relative flex items-center justify-center">
                  <div className="w-full border-t border-[#EAE8E0]" />
                  <span className="absolute bg-[#FFFFFF] px-3 text-[11px] font-mono text-[#73766F] uppercase">
                    or with email
                  </span>
                </div>
              </div>
            )}

            {/* Primary Form */}
            {mode === '/reset-password' && isSuccess ? (
              <div className="space-y-5 text-center">
                <div className="p-3.5 rounded-xl border border-[#BBF7D0] bg-[#F0FDF4] text-xs text-[#166534] flex items-start gap-2.5 shadow-2xs">
                  <CheckCircle2 className="w-4 h-4 text-[#16A34A] shrink-0 mt-0.5" />
                  <div className="flex-1 text-left leading-relaxed">{message}</div>
                </div>

                <Link
                  to="/login"
                  className="w-full flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg bg-[#626B45] hover:bg-[#505738] text-white text-xs font-semibold shadow-2xs transition-all cursor-pointer"
                >
                  <span>Return to Sign In</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            ) : (
              <form className="space-y-4" onSubmit={submit}>
                {/* Full Name for Registration */}
                {mode === '/register' && (
                  <div className="space-y-1.5">
                    <label htmlFor="auth-full-name" className="block text-xs font-semibold text-[#252821]">
                      Full Name <span className="text-[#DC2626]">*</span>
                    </label>
                    <div className="relative flex items-center">
                      <User className="w-4 h-4 text-[#73766F] absolute left-3 pointer-events-none" />
                      <input
                        id="auth-full-name"
                        type="text"
                        autoComplete="name"
                        required
                        minLength={2}
                        maxLength={100}
                        value={fullName}
                        onChange={(e) => setFullName(e.target.value)}
                        placeholder="Dr. Jane Doe"
                        className="w-full bg-[#FDFCF8] border border-[#EAE8E0] focus:border-[#626B45] focus:ring-1 focus:ring-[#626B45] rounded-lg pl-9 pr-3 py-2 text-xs text-[#252821] placeholder-[#73766F]/60 focus:outline-none transition-colors"
                        disabled={busy}
                      />
                    </div>
                  </div>
                )}

                {/* Email Address */}
                {mode !== '/reset-password' && (
                  <div className="space-y-1.5">
                    <label htmlFor="auth-email" className="block text-xs font-semibold text-[#252821]">
                      Email Address
                    </label>
                    <div className="relative flex items-center">
                      <Mail className="w-4 h-4 text-[#73766F] absolute left-3 pointer-events-none" />
                      <input
                        id="auth-email"
                        type="email"
                        autoComplete="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="scientist@university.edu"
                        className="w-full bg-[#FDFCF8] border border-[#EAE8E0] focus:border-[#626B45] focus:ring-1 focus:ring-[#626B45] rounded-lg pl-9 pr-3 py-2 text-xs text-[#252821] placeholder-[#73766F]/60 focus:outline-none transition-colors"
                        disabled={busy}
                      />
                    </div>
                  </div>
                )}

                {/* Password Input */}
                {mode !== '/forgot-password' && (
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between">
                      <label htmlFor="auth-password" className="block text-xs font-semibold text-[#252821]">
                        {mode === '/reset-password' ? 'New Password' : 'Password'}
                      </label>
                      {mode === '/login' && (
                        <Link
                          to="/forgot-password"
                          className="text-[11px] text-[#626B45] hover:text-[#41472D] hover:underline"
                        >
                          Forgot password?
                        </Link>
                      )}
                    </div>
                    <PasswordInput
                      id="auth-password"
                      autoComplete={mode === '/login' ? 'current-password' : 'new-password'}
                      minLength={8}
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••••••"
                      disabled={busy}
                    />
                  </div>
                )}

                {/* Confirm Password (for Registration and Reset Password) */}
                {(mode === '/register' || mode === '/reset-password') && (
                  <div className="space-y-1.5">
                    <label htmlFor="auth-confirm-password" className="block text-xs font-semibold text-[#252821]">
                      Confirm {mode === '/reset-password' ? 'New Password' : 'Password'}
                    </label>
                    <PasswordInput
                      id="auth-confirm-password"
                      autoComplete="new-password"
                      minLength={8}
                      required
                      value={confirmPassword}
                      onChange={(e) => setConfirmPassword(e.target.value)}
                      placeholder="••••••••••••"
                      disabled={busy}
                    />
                  </div>
                )}

                {/* Submit Button */}
                <button
                  type="submit"
                  disabled={busy || isResetDisabled}
                  className="w-full flex items-center justify-center gap-2 py-2.5 px-4 rounded-lg bg-[#626B45] hover:bg-[#505738] disabled:bg-[#F5F4EE] disabled:text-[#73766F] disabled:cursor-not-allowed text-white text-xs font-semibold shadow-2xs transition-all cursor-pointer"
                >
                  {busy ? (
                    <>
                      <div className="w-3.5 h-3.5 border-2 border-white border-t-transparent rounded-full animate-spin" />
                      <span>Processing…</span>
                    </>
                  ) : (
                    <>
                      <span>
                        {mode === '/register'
                          ? 'Create Account'
                          : mode === '/forgot-password'
                          ? 'Send Reset Link'
                          : mode === '/reset-password'
                          ? 'Update Password'
                          : 'Sign In'}
                      </span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </>
                  )}
                </button>
              </form>
            )}

            {/* Status Messages & Alerts */}
            {message && (!isSuccess || mode !== '/reset-password') && (
              <div
                role="status"
                className={`p-3 rounded-lg border text-xs flex items-start gap-2.5 ${
                  isSuccess
                    ? 'bg-[#F0FDF4] border-[#BBF7D0] text-[#166534]'
                    : 'bg-[#FEF2F2] border-[#FECACA] text-[#991B1B]'
                }`}
              >
                {isSuccess ? (
                  <CheckCircle2 className="w-4 h-4 text-[#16A34A] shrink-0 mt-0.5" />
                ) : (
                  <AlertCircle className="w-4 h-4 text-[#DC2626] shrink-0 mt-0.5" />
                )}
                <div className="flex-1 leading-relaxed">{message}</div>
              </div>
            )}

            {/* Specific Reset Password Instructions when invalid/missing session */}
            {mode === '/reset-password' && !session && !loading && (
              <div className="p-3 bg-[#FFFBEB] border border-[#FDE68A] rounded-lg text-[#92400E] text-xs flex items-start gap-2">
                <ShieldAlert className="w-4 h-4 text-[#D97706] shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <span className="leading-relaxed block">
                    This password reset link is invalid, expired, or has already been used.
                  </span>
                  <Link
                    to="/forgot-password"
                    className="font-semibold underline hover:text-[#78350F]"
                  >
                    Request a new password reset link
                  </Link>
                </div>
              </div>
            )}

            {/* Session Account Retry State */}
            {session && !account && accountError && mode === '/login' && !isRecovery && (
              <div className="p-3 bg-[#FEF2F2] border border-[#FECACA] rounded-lg text-xs space-y-2">
                <div className="text-[#991B1B] flex items-center gap-1.5 font-medium">
                  <AlertCircle className="w-4 h-4 text-[#DC2626]" />
                  <span>Account validation required</span>
                </div>
                <p className="text-[#73766F] text-[11px]">{accountError}</p>
                <button
                  type="button"
                  disabled={busy || loading}
                  onClick={async () => {
                    if (await refresh()) navigate(target || '/', { replace: true });
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md bg-[#626B45] text-white font-semibold text-xs hover:bg-[#505738] transition-colors"
                >
                  <RefreshCw className="w-3.5 h-3.5" />
                  <span>Retry Opening ResearchLens</span>
                </button>
              </div>
            )}

            {/* Bottom Nav Links */}
            <div className="pt-2 border-t border-[#EAE8E0] flex items-center justify-between text-xs text-[#73766F]">
              {mode === '/login' ? (
                <>
                  <span>Don't have an account?</span>
                  <Link
                    to="/register"
                    className="font-semibold text-[#626B45] hover:text-[#41472D] hover:underline"
                  >
                    Register
                  </Link>
                </>
              ) : mode === '/register' ? (
                <>
                  <span>Already registered?</span>
                  <Link
                    to="/login"
                    className="font-semibold text-[#626B45] hover:text-[#41472D] hover:underline"
                  >
                    Sign In
                  </Link>
                </>
              ) : (
                <div className="w-full flex items-center justify-between">
                  <Link
                    to="/login"
                    className="font-semibold text-[#626B45] hover:text-[#41472D] hover:underline"
                  >
                    Back to Sign In
                  </Link>
                  <Link
                    to="/"
                    className="text-[#73766F] hover:text-[#252821] hover:underline"
                  >
                    Home
                  </Link>
                </div>
              )}
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}

export function AuthCallback() {
  const { session, account, loading, error, refresh } = useAuth();
  const location = useLocation();
  const [target] = useState(() => returnDestination(location.search, window.sessionStorage));
  const [notice] = useState(() =>
    typeof window !== 'undefined' ? redirectNotice(new URL(window.location.href)) : null,
  );
  const [isEmailChangeCallback] = useState(
    () =>
      typeof window !== 'undefined' &&
      (window.location.search.includes('type=email_change') ||
        window.location.hash.includes('type=email_change')),
  );
  const [redirectReady, setRedirectReady] = useState(false);
  const [redirectIssue, setRedirectIssue] = useState<string | null>(null);
  const navigate = useNavigate();

  useEffect(() => {
    let active = true;
    void verifyAuthRedirect(supabase, () => new URL(window.location.href))
      .then(() => {
        if (active) setRedirectReady(true);
      })
      .catch((err) => {
        if (active) setRedirectIssue(authErrorMessage(err));
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (notice) return;
    if (!redirectReady || loading || !session || !account || error) return;
    if (session.user.email && account.email !== session.user.email) {
      void refresh({ background: true });
      return;
    }
    clearReturnDestination(window.sessionStorage);
    const destination = isEmailChangeCallback && target === '/' ? '/profile' : target;
    navigate(destination, { replace: true });
  }, [notice, redirectReady, loading, session, account, error, target, isEmailChangeCallback, refresh, navigate]);

  const activeError = redirectIssue || error;
  const activeNotice = !activeError ? notice : null;

  return (
    <div className="min-h-screen bg-[#FDFCF8] text-[#252821] flex flex-col font-sans">
      <Navbar />

      <main className="flex-1 flex items-center justify-center p-6">
        <div className="max-w-md w-full bg-[#FFFFFF] border border-[#EAE8E0] rounded-2xl p-6 sm:p-8 shadow-xs text-center space-y-5">
          <div className="w-12 h-12 rounded-xl bg-[#F5F4EE] border border-[#EAE8E0] flex items-center justify-center mx-auto text-[#626B45]">
            {activeError ? (
              <AlertCircle className="w-6 h-6 text-[#DC2626]" />
            ) : activeNotice ? (
              <Mail className="w-6 h-6 text-[#D97706]" />
            ) : (
              <div className="w-6 h-6 border-2 border-[#626B45] border-t-transparent rounded-full animate-spin" />
            )}
          </div>

          <div className="space-y-1.5">
            <h2 className="text-base font-bold text-[#252821]">
              {activeError
                ? 'Authentication Issue'
                : activeNotice
                ? activeNotice.title
                : !redirectReady || loading
                ? 'Completing Sign-In'
                : 'Session Verification'}
            </h2>
            <p className="text-xs text-[#73766F] leading-relaxed">
              {activeError ||
                activeNotice?.message ||
                (!redirectReady || loading
                  ? 'Verifying authentication token and loading your ResearchLens workspace…'
                  : 'No active session was established. If you verified your email, sign in to continue.')}
            </p>
          </div>

          <div className="pt-2 flex flex-col sm:flex-row items-center justify-center gap-3">
            {activeNotice && session && account ? (
              <Link
                to="/profile"
                className="w-full sm:w-auto inline-flex items-center justify-center px-4 py-2 rounded-lg bg-[#626B45] hover:bg-[#505738] text-white text-xs font-semibold shadow-2xs transition-colors"
              >
                Back to Profile Settings
              </Link>
            ) : (
              <>
                {redirectReady && session && !account && !loading && !activeNotice && (
                  <button
                    onClick={() => void refresh()}
                    className="w-full sm:w-auto inline-flex items-center justify-center gap-1.5 px-4 py-2 rounded-lg bg-[#626B45] hover:bg-[#505738] text-white text-xs font-semibold shadow-2xs transition-colors cursor-pointer"
                  >
                    <RefreshCw className="w-3.5 h-3.5" />
                    <span>Retry Account Validation</span>
                  </button>
                )}

                <Link
                  to={'/login?returnTo=' + encodeURIComponent(target)}
                  className="w-full sm:w-auto inline-flex items-center justify-center px-4 py-2 rounded-lg bg-[#F5F4EE] hover:bg-[#EAE8E0] text-[#252821] border border-[#EAE8E0] text-xs font-semibold transition-colors"
                >
                  Return to Sign In
                </Link>
              </>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
export default AuthPage;
