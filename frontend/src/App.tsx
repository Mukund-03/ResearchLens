import { BrowserRouter, Routes, Route, Navigate, useParams, useLocation } from 'react-router-dom';
import { ErrorBoundary } from './components/ErrorBoundary';
import { LandingPage } from './pages/LandingPage';
import { WorkspacePage } from './pages/WorkspacePage';
import { AdminUsagePage } from './pages/AdminUsagePage';
import { AuthProvider, ProtectedRoute } from './auth/AuthProvider';
import { AuthPage, AuthCallback } from './pages/AuthPage';
import { ProfilePage } from './pages/ProfilePage';
import { LibraryPage } from './pages/LibraryPage';

function LegacyEvaluationRedirect() { const { documentId } = useParams(); return <Navigate to={'/workspace/' + documentId} replace/>; }
function ProductRoutes() {
  const { pathname } = useLocation();
  return <ErrorBoundary key={pathname} fallbackTitle="Unable to display this page"><Routes>
    <Route path="/" element={<LandingPage/>}/>
    {['/login','/register','/forgot-password','/reset-password'].map(path=><Route key={path} path={path} element={<AuthPage/>}/>)}
    <Route path="/auth/callback" element={<AuthCallback/>}/>
    <Route path="/library" element={<ProtectedRoute><LibraryPage/></ProtectedRoute>}/>
    <Route path="/profile" element={<ProtectedRoute><ProfilePage/></ProtectedRoute>}/>
    <Route path="/workspace/:documentId" element={<ProtectedRoute><WorkspacePage/></ProtectedRoute>}/>
    <Route path="/workspace/:documentId/evaluation" element={<ProtectedRoute><LegacyEvaluationRedirect/></ProtectedRoute>}/>
    <Route path="/evaluation" element={<Navigate to="/library" replace/>}/>
    <Route path="/admin" element={<ProtectedRoute admin><AdminUsagePage/></ProtectedRoute>}/>
    <Route path="/admin/usage" element={<ProtectedRoute admin><AdminUsagePage/></ProtectedRoute>}/>
    <Route path="*" element={<Navigate to="/" replace/>}/>
  </Routes></ErrorBoundary>;
}
export function App() {
  return <BrowserRouter><AuthProvider><ProductRoutes/></AuthProvider></BrowserRouter>;
}
export default App;
