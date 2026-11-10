import { useState } from 'react';
import { Navbar } from '../components/Navbar';
import { useAuth } from '../auth/AuthProvider';
import { supabase } from '../auth/supabase';
import { apiClient } from '../api/client';
import { PrivateImage } from '../components/PrivateImage';
import { authCallbackUrl } from '../auth/navigation';

export function ProfilePage() {
  const {account, refresh} = useAuth();
  const [name, setName] = useState(account?.profile.display_name || '');
  const [email, setEmail] = useState('');
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const run = async (action: () => Promise<unknown>) => {
    setBusy(true); setMessage('');
    try { await action(); await refresh(); setMessage('Settings updated.'); }
    catch (e) { setMessage(e instanceof Error ? e.message : 'Update failed'); }
    finally {setBusy(false);}
  };
  return <><Navbar/><main className="max-w-xl mx-auto p-8 space-y-6">
    <h1 className="text-2xl font-semibold">Profile and account</h1>
    {account?.avatar_url && (account.profile.avatar_path
      ? <PrivateImage src="/api/me/avatar" alt="Your profile picture" className="h-20 w-20 rounded-full"/>
      : <img src={account.avatar_url} referrerPolicy="no-referrer" alt="Google profile" className="h-20 w-20 rounded-full"/>)}
    <form onSubmit={e=>{e.preventDefault(); void run(()=>apiClient.patch('/api/me', {display_name:name}));}} className="space-y-2">
      <label className="block">Display name<input className="block border p-2 rounded" maxLength={120} value={name} onChange={e=>setName(e.target.value)}/></label><button disabled={busy}>Save profile</button>
    </form>
    <label className="block">Upload a profile picture (PNG, JPEG or WebP, up to 2 MB)<input disabled={busy} type="file" accept="image/png,image/jpeg,image/webp" onChange={e=>{
      const file=e.target.files?.[0]; if (!file) return;
      if (file.size>2_000_000) {setMessage('Choose a picture smaller than 2 MB.'); return;}
      void run(async()=>{const form=new FormData(); form.append('file',file); await apiClient.put('/api/me/avatar',form);});
    }}/></label>
    {account?.profile.avatar_path && <button disabled={busy} onClick={()=>void run(()=>apiClient.delete('/api/me/avatar'))}>Remove custom picture</button>}
    <p>Current email: {account?.email}</p>
    <form className="space-y-2" onSubmit={async e=>{
      e.preventDefault(); setBusy(true);
      try {
        if (!supabase) throw new Error('Auth not configured');
        const {error}=await supabase.auth.updateUser({email}, {emailRedirectTo:authCallbackUrl(window.location.origin, '/profile', window.sessionStorage)});
        if (error) throw error;
        setMessage('Follow the verification emails sent by Supabase. Your current email remains authoritative until verification finishes.');
      } catch(error) {setMessage(error instanceof Error ? error.message : 'Email change failed');}
      finally {setBusy(false);}
    }}>
      <label className="block">New email<input type="email" required className="block border p-2 rounded" value={email} onChange={e=>setEmail(e.target.value)}/></label><button disabled={busy}>Request verified email change</button>
    </form>
    <button disabled={busy} onClick={async()=>{
      if (!account || !supabase) return;
      const {error}=await supabase.auth.resetPasswordForEmail(account.email,{redirectTo:window.location.origin+'/reset-password'});
      setMessage(error?.message || 'Check your email for a password reset link.');
    }}>Send password reset email</button>
    <hr/><p>Account deletion permanently removes your private papers, extracted content, evaluations and profile.</p>
    <button disabled={busy} className="text-red-700" onClick={()=>{
      if (window.confirm('Permanently delete your ResearchLens account and all papers?')) void run(async()=>{
        await apiClient.delete('/api/me'); await supabase?.auth.signOut(); window.location.assign('/');
      });
    }}>Delete account</button><p role="status">{message}</p>
  </main></>;
}
