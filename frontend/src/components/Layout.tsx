import { Activity, BarChart3, ClipboardCheck, FileText, Globe, KeyRound, LogOut, Menu, ScrollText, Server, Settings, Users } from 'lucide-react'
import { useState } from 'react'
import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../auth'
import { AlertsProvider, NotificationBell } from './alerts'
import AutoRefresh from './AutoRefresh'

export default function Layout() {
  const { user, logout } = useAuth()
  const [open, setOpen] = useState(false)
  if (!user) return null

  const items = [
    { to: '/', label: 'Dashboard', icon: BarChart3, end: true, show: true },
    { to: '/websites', label: 'Websites', icon: Globe, show: true },
    { to: '/servers', label: 'Servers', icon: Server, show: true },
    { to: '/checklist', label: 'Daily Checklist', icon: ClipboardCheck, show: true },
    { to: '/reports', label: 'Reports & Import', icon: FileText, show: true },
    { to: '/vault', label: 'Credentials Vault', icon: KeyRound, show: user.has_credential_access },
    { to: '/activity', label: 'Activity Log', icon: ScrollText, show: user.can_manage_users },
    { to: '/users', label: 'Users', icon: Users, show: user.can_manage_users },
    { to: '/settings', label: 'Monitoring Settings', icon: Settings, show: true },
  ].filter(i => i.show)

  return (
    <AlertsProvider>
    <div className="min-h-screen lg:flex">
      <aside className={`${open ? 'block' : 'hidden'} fixed inset-y-0 left-0 z-40 w-64 shrink-0 bg-slate-900 text-slate-200 lg:sticky lg:top-0 lg:block lg:h-screen`}>
        <div className="flex items-center gap-2 px-5 py-5 text-white">
          <Activity className="text-indigo-400" />
          <div className="flex-1">
            <div className="text-sm font-semibold leading-tight">Bizentrix</div>
            <div className="text-xs text-slate-400">Endpoint Manager</div>
          </div>
          <NotificationBell />
        </div>
        <nav className="space-y-1 px-3">
          {items.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to} to={to} end={end} onClick={() => setOpen(false)}
              className={({ isActive }) => `flex items-center gap-3 rounded-md px-3 py-2 text-sm ${isActive ? 'bg-indigo-600 text-white' : 'hover:bg-slate-800'}`}
            >
              <Icon size={17} /> {label}
            </NavLink>
          ))}
        </nav>
        <div className="absolute inset-x-0 bottom-0 border-t border-slate-800 p-4 text-sm">
          <div className="font-medium text-white">{user.username}</div>
          <div className="mb-2 text-xs text-slate-400">{user.role_display}</div>
          <button onClick={logout} className="flex items-center gap-2 text-slate-300 hover:text-white"><LogOut size={15} /> Sign out</button>
        </div>
      </aside>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-3 border-b border-slate-200 bg-white px-4 py-3 lg:hidden">
          <button aria-label="Menu" onClick={() => setOpen(o => !o)}><Menu /></button>
          <span className="flex-1 font-semibold">Endpoint Manager</span>
          <div className="rounded-md bg-slate-900"><NotificationBell /></div>
        </div>
        <main className="mx-auto max-w-7xl p-4 sm:p-6">
          <div className="-mt-1 mb-3 flex justify-end"><AutoRefresh /></div>
          <Outlet />
        </main>
      </div>
    </div>
    </AlertsProvider>
  )
}
