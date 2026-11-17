import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import {
  User,
  Mail,
  Shield,
  KeyRound,
  Trash2,
  Camera,
  CheckCircle2,
  AlertCircle,
  Library,
  Save,
  Send,
  RefreshCw,
} from 'lucide-react';
import { Navbar } from '../components/Navbar';
import { useAuth } from '../auth/AuthProvider';
import { supabase } from '../auth/supabase';
import { apiClient } from '../api/client';
import { PrivateImage } from '../components/PrivateImage';
import { authErrorMessage } from '../auth/errors';
import { authCallbackUrl } from '../auth/navigation';

export function ProfilePage() {
  const { hash } = useLocation();
  useEffect(() => { if (hash === '#security') document.getElementById('security')?.scrollIntoView({block:'start'}); }, [hash]);
  const { session, account, refresh } = useAuth();
  const [name, setName] = useState(account?.profile.display_name || '');
  const [email, setEmail] = useState('');
  const [message, setMessage] = useState('');
  const [isSuccess, setIsSuccess] = useState(false);
  const [busy, setBusy] = useState(false);
  const [checkingEmailStatus, setCheckingEmailStatus] = useState(false);
  const [avatarKey, setAvatarKey] = useState<number>(() => Date.now());
  const lastEmailCheckRef = useRef<number>(0);

  // Determine if account is Google OAuth only (no email/password identity)
  const providers: string[] = session?.user?.app_metadata?.providers || [];
  const hasEmailPassword = providers.includes('email') || (session?.user?.identities || []).some((id: any) => id.provider === 'email');
  const isGoogleOnly = providers.length > 0 && !hasEmailPassword && providers.includes('google');
  const pendingEmail = (session?.user as any)?.new_email;

  const handleCheckVerificationStatus = useCallback(
    async (silent = false) => {
      if (!supabase || checkingEmailStatus) return;
      const now = Date.now();
      if (silent && now - lastEmailCheckRef.current < 4000) return;
      lastEmailCheckRef.current = now;
      setCheckingEmailStatus(true);
      try {
        const previousEmail = account?.email;
        const updated = await refresh({ background: true, forceSessionRefresh: true });
        if (!silent && updated) {
          if (previousEmail && updated.email !== previousEmail) {
            setIsSuccess(true);
            setMessage(`Your registered email has been updated to ${updated.email}.`);
          } else {
            setIsSuccess(false);
            setMessage(
              'Your email change is still pending verification. Make sure you confirmed both confirmation links (sent to your current email and your new email) in this browser.',
            );
          }
        }
      } catch (err: unknown) {
        if (!silent) {
          setIsSuccess(false);
          setMessage(authErrorMessage(err, 'Unable to check verification status. Please try again.'));
        }
      } finally {
        setCheckingEmailStatus(false);
      }
    },
    [account?.email, checkingEmailStatus, refresh],
  );

  useEffect(() => {
    if (!pendingEmail) return;
    void handleCheckVerificationStatus(true);
    const onFocus = () => {
      void handleCheckVerificationStatus(true);
    };
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, [pendingEmail, handleCheckVerificationStatus]);

  const run = async (action: () => Promise<unknown>, successMsg = 'Settings updated successfully.') => {
    setBusy(true);
    setMessage('');
    setIsSuccess(false);
    try {
      await action();
      await refresh({ background: true });
      setAvatarKey(Date.now());
      setIsSuccess(true);
      setMessage(successMsg);
    } catch (e) {
      setIsSuccess(false);
      setMessage(authErrorMessage(e, 'Unable to save your changes. Please try again.'));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#FDFCF8] text-[#252821] flex flex-col font-sans">
      <Navbar />

      <main className="flex-1 max-w-2xl w-full mx-auto p-4 sm:p-8 space-y-6 [overflow-wrap:anywhere]">
        {/* Top Header & Breadcrumb */}
        <div className="flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 border-b border-[#EAE8E0] pb-5">
          <div className="space-y-1">
            <h1 className="text-xl sm:text-2xl font-bold tracking-tight text-[#252821]">
              Account & Profile Settings
            </h1>
            <p className="text-xs text-[#73766F]">
              Manage your profile, email, and account security.
            </p>
          </div>

          <Link
            to="/library"
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#FFFFFF] hover:bg-[#F5F4EE] text-[#252821] border border-[#EAE8E0] text-xs font-semibold shadow-2xs transition-all"
          >
            <Library className="w-3.5 h-3.5 text-[#626B45]" />
            <span>Return to Library</span>
          </Link>
        </div>

        {/* Global Feedback Alert */}
        {message && (
          <div
            role="status"
            className={`p-3.5 rounded-xl border text-xs flex items-start gap-2.5 shadow-2xs ${isSuccess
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

        <div className="flex flex-col gap-6">
          {/* Left Column: Avatar & Account Metadata Card */}
          <div className=" space-y-6">
            <div className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl p-5 shadow-2xs space-y-5 text-center">
              {/* Avatar Preview */}
              <div className="relative inline-block mx-auto">
                {account?.profile.avatar_path ? (
                    <PrivateImage
                      key={avatarKey}
                      src="/api/me/avatar"
                      alt="Your profile picture"
                      className="h-24 w-24 rounded-full object-cover border-2 border-[#626B45]/30 shadow-xs"
                    />
                  ) : account?.avatar_url ? (
                    <img
                      src={account.avatar_url}
                      referrerPolicy="no-referrer"
                      alt="Google profile"
                      className="h-24 w-24 rounded-full object-cover border-2 border-[#626B45]/30 shadow-xs"
                    />
                ) : (
                  <div className="h-24 w-24 rounded-full bg-[#F5F4EE] border-2 border-[#EAE8E0] flex items-center justify-center text-[#626B45] shadow-xs">
                    <User className="h-10 w-10 text-[#626B45]" />
                  </div>
                )}
              </div>

              {/* Name & Role Badges */}
              <div className="space-y-1.5">
                <h3 className="text-sm font-bold text-[#252821]">
                  {account?.profile.display_name || account?.email?.split('@')[0] || 'Researcher'}
                </h3>
                <div className="flex items-center justify-center gap-2 flex-wrap">
                  <span className="px-2 py-0.5 rounded-full text-[10px] font-mono font-semibold bg-[#F5F4EE] text-[#626B45] border border-[#EAE8E0]">
                    {account?.profile.role === 'ADMIN' ? 'Administrator' : 'Researcher'}
                  </span>
                  {account?.email_verified && (
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#ECFDF5] text-emerald-800 border border-emerald-200">
                      <CheckCircle2 className="w-3 h-3 text-emerald-600" />
                      Verified
                    </span>
                  )}
                </div>
              </div>

              {/* Upload New Avatar */}
              <div className="pt-2 border-t border-[#EAE8E0] space-y-2">
                <label className="w-full flex items-center justify-center gap-2 py-2 px-3 rounded-lg border border-[#EAE8E0] bg-[#FDFCF8] hover:bg-[#F5F4EE] text-xs font-semibold text-[#252821] transition-all cursor-pointer">
                  <Camera className="w-3.5 h-3.5 text-[#626B45]" />
                  <span>Upload Picture</span>
                  <input
                    disabled={busy}
                    type="file"
                    className="hidden"
                    accept="image/png,image/jpeg,image/webp"
                    onChange={(e) => {
                      const file = e.target.files?.[0];
                      if (!file) return;
                      if (file.size > 2_000_000) {
                        setIsSuccess(false);
                        setMessage('Please choose an image file smaller than 2 MB.');
                        return;
                      }
                      void run(async () => {
                        const form = new FormData();
                        form.append('file', file);
                        await apiClient.put('/api/me/avatar', form);
                      }, 'Profile picture updated.');
                    }}
                  />
                </label>
                <p className="text-[10px] text-[#73766F]">PNG, JPEG, WebP up to 2 MB</p>

                {account?.profile.avatar_path && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void run(() => apiClient.delete('/api/me/avatar'), 'Custom picture removed.')}
                    className="text-[11px] text-[#DC2626] hover:underline cursor-pointer block mx-auto pt-1"
                  >
                    Remove custom picture
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Right Column: Settings Forms */}
          <div className=" space-y-6">
            {/* Display Name Form */}
            <div className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl p-5 shadow-2xs space-y-4">
              <div className="flex items-center gap-2 border-b border-[#EAE8E0] pb-3">
                <User className="w-4 h-4 text-[#626B45]" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#252821]">
                  Personal Profile
                </h3>
              </div>

              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void run(() => apiClient.patch('/api/me', { display_name: name }), 'Display name updated.');
                }}
                className="space-y-4"
              >
                <div className="space-y-1.5">
                  <label htmlFor="profile-display-name" className="block text-xs font-semibold text-[#252821]">
                    Display Name
                  </label>
                  <input
                    id="profile-display-name"
                    type="text"
                    maxLength={120}
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    placeholder="Dr. Jane Doe"
                    className="w-full bg-[#FDFCF8] border border-[#EAE8E0] focus:border-[#626B45] focus:ring-1 focus:ring-[#626B45] rounded-lg px-3 py-2 text-xs text-[#252821] focus:outline-none transition-colors"
                    disabled={busy}
                  />
                  <p className="text-[10px] text-[#73766F]">
                    Choose the name shown in your ResearchLens account.
                  </p>
                </div>

                <div className="flex justify-end">
                  <button
                    type="submit"
                    disabled={busy || name === account?.profile.display_name}
                    className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#626B45] hover:bg-[#505738] disabled:bg-[#F5F4EE] disabled:text-[#73766F] disabled:cursor-not-allowed text-white text-xs font-semibold shadow-2xs transition-colors cursor-pointer"
                  >
                    <Save className="w-3.5 h-3.5" />
                    <span>Save Changes</span>
                  </button>
                </div>
              </form>
            </div>

            {/* Email Address & Verification */}
            <div className="bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl p-5 shadow-2xs space-y-4">
              <div className="flex items-center gap-2 border-b border-[#EAE8E0] pb-3">
                <Mail className="w-4 h-4 text-[#626B45]" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#252821]">
                  Email Management
                </h3>
              </div>

              <div className="space-y-4">
                <div className="p-3 bg-[#FAF9F5] rounded-lg border border-[#EAE8E0] space-y-1 text-xs">
                  <span className="text-[11px] font-mono text-[#73766F]">Current Registered Email:</span>
                  <div className="font-semibold text-[#252821]">{account?.email || 'Loading…'}</div>
                </div>

                {pendingEmail && (
                  <div className="p-3 bg-[#FFFBEB] border border-[#FDE68A] rounded-lg text-xs space-y-2 text-[#92400E]">
                    <div className="font-semibold flex items-center gap-1.5">
                      <AlertCircle className="w-3.5 h-3.5 text-[#D97706]" />
                      <span>Email Change Pending Verification</span>
                    </div>
                    <p className="leading-relaxed text-[11px]">
                      A change to <strong>{pendingEmail}</strong> is in progress. For your security, confirm the links sent to your current email and your new email in the same browser before checking your updated address.
                    </p>
                    <div>
                      <button
                        type="button"
                        disabled={checkingEmailStatus || busy}
                        onClick={() => void handleCheckVerificationStatus(false)}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-md bg-white hover:bg-[#FEF3C7] border border-[#FCD34D] text-[#92400E] text-[11px] font-semibold transition-colors cursor-pointer disabled:opacity-60"
                      >
                        <RefreshCw className={`w-3 h-3 ${checkingEmailStatus ? 'animate-spin' : ''}`} />
                        <span>{checkingEmailStatus ? 'Checking Status…' : 'Check Verification Status'}</span>
                      </button>
                    </div>
                  </div>
                )}

                {isGoogleOnly ? (
                  <div className="p-3 bg-[#FAF9F5] border border-[#EAE8E0] rounded-lg text-xs text-[#73766F] space-y-1">
                    <div className="font-semibold text-[#252821] flex items-center gap-1.5">
                      <Mail className="w-3.5 h-3.5 text-[#626B45]" />
                      <span>Managed by Google OAuth</span>
                    </div>
                    <p className="leading-relaxed text-[11px]">
                      You sign in using Google OAuth without an email/password credential. Your login email is tied to your Google account identity and cannot be switched to a different address from ResearchLens.
                    </p>
                  </div>
                ) : (
                  <form
                    onSubmit={async (e) => {
                      e.preventDefault();
                      const trimmedEmail = email.trim();
                      if (!trimmedEmail || trimmedEmail.toLowerCase() === (account?.email || '').toLowerCase()) {
                        return;
                      }
                      setBusy(true);
                      setMessage('');
                      try {
                        if (!supabase) throw new Error('Authentication is not configured.');
                        const { error } = await supabase.auth.updateUser(
                          { email: trimmedEmail },
                          { emailRedirectTo: authCallbackUrl(window.location.origin, '/profile', window.sessionStorage) }
                        );
                        if (error) throw error;
                        setIsSuccess(true);
                        setMessage(
                          'Verification links have been dispatched. If Secure Email Change is enabled, you must click the confirmation link in BOTH your current email inbox and your new email inbox (in this same browser) before your registered email changes.'
                        );
                        setEmail('');
                        await refresh({ background: true });
                      } catch (err: any) {
                        setIsSuccess(false);
                        setMessage(authErrorMessage(err, 'Unable to request an email change. Please try again.'));
                      } finally {
                        setBusy(false);
                      }
                    }}
                    className="space-y-3"
                  >
                    <div className="space-y-1.5">
                      <label htmlFor="profile-new-email" className="block text-xs font-semibold text-[#252821]">
                        Request New Email Address
                      </label>
                      <input
                        id="profile-new-email"
                        type="email"
                        required
                        value={email}
                        onChange={(e) => setEmail(e.target.value)}
                        placeholder="new.email@institution.edu"
                        className="w-full bg-[#FDFCF8] border border-[#EAE8E0] focus:border-[#626B45] focus:ring-1 focus:ring-[#626B45] rounded-lg px-3 py-2 text-xs text-[#252821] focus:outline-none transition-colors"
                        disabled={busy}
                      />
                    </div>

                    <div className="flex justify-end">
                      <button
                        type="submit"
                        disabled={busy || !email.trim() || email.trim().toLowerCase() === (account?.email || '').toLowerCase()}
                        className="inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-[#626B45] hover:bg-[#505738] disabled:bg-[#F5F4EE] disabled:text-[#73766F] disabled:cursor-not-allowed text-white text-xs font-semibold shadow-2xs transition-colors cursor-pointer"
                      >
                        <Send className="w-3.5 h-3.5" />
                        <span>Request Email Change</span>
                      </button>
                    </div>
                  </form>
                )}
              </div>
            </div>

            {/* Password & Security Card */}
            <div id="security" className="scroll-mt-24 bg-[#FFFFFF] border border-[#EAE8E0] rounded-xl p-5 shadow-2xs space-y-4">
              <div className="flex items-center gap-2 border-b border-[#EAE8E0] pb-3">
                <Shield className="w-4 h-4 text-[#626B45]" />
                <h3 className="text-xs font-bold uppercase tracking-wider text-[#252821]">
                  Account security
                </h3>
              </div>

              {isGoogleOnly ? (
                <div className="p-3 bg-[#FAF9F5] border border-[#EAE8E0] rounded-lg text-xs text-[#73766F] space-y-1">
                  <div className="font-semibold text-[#252821] flex items-center gap-1.5">
                    <Shield className="w-3.5 h-3.5 text-[#626B45]" />
                    <span>Google sign-in</span>
                  </div>
                  <p className="leading-relaxed text-[11px]">
                    You sign in using your Google account. Application password reset is not applicable for Google-authenticated accounts.
                  </p>
                </div>
              ) : (
                <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 text-xs">
                  <div className="space-y-0.5">
                    <span className="font-semibold text-[#252821]">Reset Password</span>
                    <p className="text-[11px] text-[#73766F]">
                      Receive a secure link on your registered email to update your account password.
                    </p>
                  </div>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={async () => {
                      if (!account || !supabase) return;
                      setBusy(true);
                      try {
                        const { error } = await supabase.auth.resetPasswordForEmail(account.email, {
                          redirectTo: window.location.origin + '/reset-password',
                        });
                        if (error) throw error;
                        setIsSuccess(true);
                        setMessage('Password reset email dispatched. Check your inbox.');
                      } catch (err: any) {
                        setIsSuccess(false);
                        setMessage(authErrorMessage(err, 'Unable to send a reset email. Please try again.'));
                      } finally {
                        setBusy(false);
                      }
                    }}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-lg bg-[#F5F4EE] hover:bg-[#EAE8E0] text-[#252821] border border-[#EAE8E0] text-xs font-semibold transition-colors cursor-pointer shrink-0"
                  >
                    <KeyRound className="w-3.5 h-3.5 text-[#626B45]" />
                    <span>Send Reset Email</span>
                  </button>
                </div>
              )}
            </div>

            {/* Danger Zone: Account Deletion */}
            <div className="bg-[#FFFFFF] border border-red-200 rounded-xl p-5 shadow-2xs space-y-4">
              <div className="flex items-center gap-2 border-b border-red-100 pb-3 text-red-800">
                <Trash2 className="w-4 h-4 text-red-600" />
                <h3 className="text-xs font-bold uppercase tracking-wider">
                  Danger Zone
                </h3>
              </div>

              <div className="space-y-3">
                <p className="text-xs text-[#73766F] leading-relaxed">
                  Permanently delete your ResearchLens account. This irreversibly purges your private papers, extracted content, and profile. Deletion continues securely in the background.
                </p>

                <button
                  type="button"
                  disabled={busy}
                  onClick={() => {
                    if (
                      window.confirm(
                        'Are you sure you want to permanently delete your ResearchLens account and all private research documents?'
                      )
                    ) {
                      void run(async () => {
                        await apiClient.delete('/api/me');
                        await supabase?.auth.signOut();
                        window.location.assign('/');
                      }, 'Account deleted.');
                    }
                  }}
                  className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-red-600 hover:bg-red-700 text-white text-xs font-semibold shadow-2xs transition-colors cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                  <span>Permanently Delete Account</span>
                </button>
              </div>
            </div>
          </div>
        </div>
      </main>
    </div>
  );
}
export default ProfilePage;
