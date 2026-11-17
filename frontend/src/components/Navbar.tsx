import { Link } from 'react-router-dom';
import { Layers } from 'lucide-react';
import { useAuth } from '../auth/AuthProvider';
import { AccountMenu } from './AccountMenu';

export function Navbar() {
  const { session, isRecovery } = useAuth();
  return <header className="sticky top-0 z-40 border-b border-academic-border bg-academic-bg/95 backdrop-blur-sm">
    <div className="mx-auto flex min-h-18 max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3 sm:px-6">
      <Link to="/" className="flex items-center gap-2 text-lg font-bold tracking-tight"><span className="rounded-lg bg-academic-olive p-2 text-white"><Layers size={20}/></span>Research<span className="text-academic-olive -ml-2">Lens</span></Link>
      <nav aria-label="Main navigation" className="flex items-center gap-2 text-sm">
        {isRecovery ? <Link className="product-link" to="/login">Return to sign in</Link> : session ? <>
          <Link className="product-link" to="/library">Library</Link><div className="navbar-account"><AccountMenu/></div>
        </> : <><Link className="product-link" to="/login">Sign in</Link><Link className="primary-button" to="/register">Get started</Link></>}
      </nav>
    </div>
  </header>;
}
