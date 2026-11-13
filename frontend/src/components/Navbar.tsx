import { Link } from 'react-router-dom';
import { useAuth } from '../auth/AuthProvider';
import { supabase } from '../auth/supabase';
import React, { useEffect, useState } from 'react';
import { Layers, AlertCircle, CheckCircle2 } from 'lucide-react';
import { getSystemStatus } from '../api/client';
import type { SystemStatus } from '../api/client';
import { PrivateImage } from './PrivateImage';

export const Navbar: React.FC = () => {
  const { session, account, isRecovery } = useAuth();
  const [status, setStatus] = useState<SystemStatus | null>(null);

  useEffect(() => {
    getSystemStatus()
      .then(setStatus)
      .catch(() => setStatus(null));
  }, []);

  return (
    <header className="sticky top-0 z-40 w-full border-b border-[#EAE8E0] bg-[#FDFCF8]/95 backdrop-blur-sm">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        {/* Brand */}
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-md bg-[#626B45] text-white shadow-sm">
            <Layers className="h-5 w-5 text-[#FDFCF8]" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-lg font-bold tracking-tight text-[#252821] font-sans">
                Research<span className="text-[#626B45]">Lens</span>
              </span>
              <span className="rounded bg-[#F5F4EE] px-2 py-0.5 text-[10px] font-mono text-[#73766F] border border-[#EAE8E0]">
                v1.0
              </span>
            </div>
            <p className="hidden text-[11px] text-[#73766F] sm:block">
              Scientific Document Analysis & Evidence Grounding
            </p>
          </div>
        </div>

        {/* System & Companion Links */}
        <div className="flex items-center gap-4">
          {/* API Status Indicators */}
          <div className="hidden sm:flex items-center gap-2 rounded-md bg-[#F5F4EE] px-2.5 py-1 border border-[#EAE8E0] text-xs">
            {/* Embedding Status */}
            <div className="flex items-center gap-1.5 px-1.5 py-0.5">
              <span className="text-[#73766F] font-medium">{status?.embedding_provider === 'voyage' ? 'Voyage AI:' : 'Jina AI:'}</span>
              {(status?.embedding_configured ?? status?.voyage_configured) ? (
                <span className="flex items-center gap-1 text-[#626B45] font-semibold text-[11px]">
                  <CheckCircle2 className="h-3 w-3 text-[#626B45]" />
                  Ready
                </span>
              ) : (
                <span className="flex items-center gap-1 text-[#B45309] font-medium text-[11px]">
                  <AlertCircle className="h-3 w-3" />
                  Missing
                </span>
              )}
            </div>

            <div className="h-3 w-[1px] bg-[#EAE8E0]"></div>

            {/* Groq Status */}
            <div className="flex items-center gap-1.5 px-1.5 py-0.5">
              <span className="text-[#73766F] font-medium">Groq:</span>
              {status?.groq_configured ? (
                <span className="flex items-center gap-1 text-[#626B45] font-semibold text-[11px]">
                  <CheckCircle2 className="h-3 w-3 text-[#626B45]" />
                  Ready
                </span>
              ) : (
                <span className="flex items-center gap-1 text-[#73766F] text-[11px]">
                  Not set
                </span>
              )}
            </div>
          </div>

          {isRecovery ? (
            <div className="flex items-center gap-3 text-xs">
              <span className="px-2.5 py-1 rounded-md bg-[#FFFBEB] text-[#92400E] border border-[#FDE68A] font-medium">
                Password Recovery Mode
              </span>
              <Link
                to="/login"
                className="px-3 py-1.5 rounded-md font-semibold text-[#626B45] hover:bg-[#F5F4EE] transition-colors"
              >
                Return to Sign In
              </Link>
            </div>
          ) : session ? (
            <nav className="flex items-center gap-2 text-xs">
              <Link
                to="/library"
                className="px-2.5 py-1.5 rounded-md font-medium text-[#252821] hover:bg-[#F5F4EE] transition-colors"
              >
                Library
              </Link>
              <Link
                to="/profile"
                className="inline-flex items-center gap-2 px-2.5 py-1.5 rounded-md font-medium text-[#252821] hover:bg-[#F5F4EE] transition-colors"
              >
                {account?.avatar_url ? (
                  account.profile.avatar_path ? (
                    <PrivateImage
                      key={account.profile.avatar_path}
                      src="/api/me/avatar"
                      alt="Profile"
                      className="w-5 h-5 rounded-full object-cover border border-[#626B45]/40"
                    />
                  ) : (
                    <img
                      src={account.avatar_url}
                      referrerPolicy="no-referrer"
                      alt="Profile"
                      className="w-5 h-5 rounded-full object-cover border border-[#626B45]/40"
                    />
                  )
                ) : (
                  <div className="w-5 h-5 rounded-full bg-[#EAE8E0] text-[#626B45] flex items-center justify-center text-[10px] font-bold">
                    {(account?.profile.display_name || account?.email || 'U')[0].toUpperCase()}
                  </div>
                )}
                <span>Profile</span>
              </Link>
              {account?.profile.role === 'ADMIN' && (
                <Link
                  to="/admin/usage"
                  className="px-2.5 py-1.5 rounded-md font-semibold text-[#626B45] hover:bg-[#F5F4EE] transition-colors"
                >
                  Admin Usage
                </Link>
              )}
              <button
                onClick={() => void supabase?.auth.signOut()}
                className="px-2.5 py-1.5 rounded-md font-medium text-[#73766F] hover:text-[#DC2626] hover:bg-[#FEF2F2] transition-colors cursor-pointer"
              >
                Sign out
              </button>
            </nav>
          ) : (
            <nav className="flex items-center gap-2 text-xs">
              <Link
                to="/login"
                className="px-3 py-1.5 rounded-md font-medium text-[#252821] hover:bg-[#F5F4EE] transition-colors"
              >
                Sign In
              </Link>
              <Link
                to="/register"
                className="px-3 py-1.5 rounded-md font-semibold text-white bg-[#626B45] hover:bg-[#505738] shadow-2xs transition-colors"
              >
                Register
              </Link>
            </nav>
          )}
        </div>
      </div>
    </header>
  );
};
