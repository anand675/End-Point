import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import Layout from './components/Layout'
import { Spinner } from './components/ui'
import ActivityPage from './pages/Activity'
import ChecklistPage from './pages/Checklist'
import ChecksPage from './pages/Checks'
import DashboardPage from './pages/Dashboard'
import LoginPage from './pages/Login'
import ReportsPage from './pages/Reports'
import ServersPage from './pages/Servers'
import SettingsPage from './pages/Settings'
import UsersPage from './pages/Users'
import VaultPage from './pages/Vault'
import WebsitesPage from './pages/Websites'

function Protected() {
  const { user, loading } = useAuth()
  if (loading) return <Spinner />
  return user ? <Layout /> : <Navigate to="/login" replace />
}

function Guard({ allow, children }: { allow: (u: NonNullable<ReturnType<typeof useAuth>['user']>) => boolean; children: React.ReactNode }) {
  const { user } = useAuth()
  return user && allow(user) ? <>{children}</> : <Navigate to="/" replace />
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<Protected />}>
            <Route index element={<DashboardPage />} />
            <Route path="websites" element={<WebsitesPage />} />
            <Route path="checks" element={<ChecksPage />} />
            <Route path="servers" element={<ServersPage />} />
            <Route path="checklist" element={<ChecklistPage />} />
            <Route path="reports" element={<ReportsPage />} />
            <Route path="vault" element={<Guard allow={u => u.has_credential_access}><VaultPage /></Guard>} />
            <Route path="activity" element={<Guard allow={u => u.can_manage_users}><ActivityPage /></Guard>} />
            <Route path="users" element={<Guard allow={u => u.can_manage_users}><UsersPage /></Guard>} />
            <Route path="settings" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
