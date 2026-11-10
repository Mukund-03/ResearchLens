import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { LandingPage } from './pages/LandingPage';
import { WorkspacePage } from './pages/WorkspacePage';
import { AdminUsagePage } from './pages/AdminUsagePage';
import { AuthProvider, ProtectedRoute } from './auth/AuthProvider';
import { AuthPage, AuthCallback } from './pages/AuthPage';
import { ProfilePage } from './pages/ProfilePage';
import { LibraryPage } from './pages/LibraryPage';

export function App() {
  return <BrowserRouter><AuthProvider><Routes>
    <Route path="/" element={<LandingPage/>}/>
    {['/login','/register','/forgot-password','/reset-password'].map(path=><Route key={path} path={path} element={<AuthPage/>}/>)}
    <Route path="/auth/callback" element={<AuthCallback/>}/>
    <Route path="/library" element={<ProtectedRoute><LibraryPage/></ProtectedRoute>}/>
    <Route path="/profile" element={<ProtectedRoute><ProfilePage/></ProtectedRoute>}/>
    <Route path="/workspace/:documentId" element={<ProtectedRoute><WorkspacePage key={window.location.pathname}/></ProtectedRoute>}/>
    <Route path="/admin/usage" element={<ProtectedRoute admin><AdminUsagePage/></ProtectedRoute>}/>
    <Route path="*" element={<Navigate to="/" replace/>}/>
  </Routes></AuthProvider></BrowserRouter>;
}
export default App;
