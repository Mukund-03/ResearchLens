import { useEffect, useRef, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ChevronDown, LogOut, Settings, Shield, User } from 'lucide-react';
import { useAuth } from '../auth/AuthProvider';
import { supabase } from '../auth/supabase';
import { PrivateImage } from './PrivateImage';
import { userError } from '../api/errors';

export function AccountMenu() {
  const { account } = useAuth();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState('');
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const location = useLocation();
  useEffect(() => { setOpen(false); }, [location.pathname, location.search, location.hash]);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') { event.stopPropagation(); setOpen(false); trigger.current?.focus(); }
      if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
        const items = Array.from(root.current?.querySelectorAll<HTMLElement>('[role="menuitem"]') || []);
        const current = items.indexOf(document.activeElement as HTMLElement);
        event.preventDefault(); items[current < 0 ? (event.key === 'ArrowDown' ? 0 : items.length - 1) : (current + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]?.focus();
      }
    };
    document.addEventListener('pointerdown', outside); root.current?.addEventListener('keydown', escape);
    const element = root.current;
    return () => { document.removeEventListener('pointerdown', outside); element?.removeEventListener('keydown', escape); };
  }, [open]);
  const name = account?.profile.display_name || 'Profile';
  return <div ref={root} className="relative min-w-0" onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false); }}>
    <button ref={trigger} type="button" aria-haspopup="menu" aria-expanded={open} aria-label="Account menu"
      onKeyDown={event => { if (!open && ['ArrowDown','ArrowUp'].includes(event.key)) { event.preventDefault(); setOpen(true); requestAnimationFrame(() => { const items = root.current?.querySelectorAll<HTMLElement>('[role="menuitem"]'); items?.[event.key === 'ArrowUp' ? items.length - 1 : 0]?.focus(); }); } }}
      onClick={() => setOpen(value => !value)} className="flex items-center gap-2 w-full rounded-lg border border-academic-border bg-white px-3 py-2 text-sm hover:bg-academic-muted">
      {account?.profile.avatar_path ? <PrivateImage src="/api/me/avatar" alt="" className="h-8 w-8 rounded-full object-cover" />
        : account?.avatar_url ? <img src={account.avatar_url} alt="" referrerPolicy="no-referrer" className="h-8 w-8 rounded-full object-cover" />
        : <span className="h-8 w-8 rounded-full bg-academic-muted flex items-center justify-center text-academic-olive"><User size={17}/></span>}
      <span className="truncate max-w-32 flex-1 text-left">{name}</span><ChevronDown size={16}/>
    </button>
    {open && <div role="menu" aria-label="Account" className="account-dropdown absolute bottom-full right-0 mb-2 min-w-56 rounded-xl border border-academic-border bg-white p-1.5 shadow-lg z-50">
      <Link role="menuitem" className="account-item" to="/profile"><User size={16}/>Profile</Link>
      <Link role="menuitem" className="account-item" to="/profile#security"><Settings size={16}/>Account Settings</Link>
      {account?.profile.role === 'ADMIN' && <Link role="menuitem" className="account-item" to="/admin"><Shield size={16}/>Admin Dashboard</Link>}
      <button role="menuitem" className="account-item text-red-700" onClick={async () => {
        setError(''); try { const result = await supabase?.auth.signOut();
          if (result?.error) throw result.error;
        } catch (failure) { setError(userError(failure, 'Unable to sign out. Check your connection and try again.')); }
      }}><LogOut size={16}/>Sign Out</button>
      {error && <p role="alert" className="p-2 text-xs text-red-700">{error}</p>}
    </div>}
  </div>;
}
