import { Activity } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Navigate } from 'react-router-dom'
import { useAuth } from '../auth'
import { Button, ErrorMsg, Field, Input } from '../components/ui'

export default function LoginPage() {
  const { user, login } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/" replace />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try { await login(username, password) }
    catch (err) { setError(err instanceof Error ? err.message : 'Login failed') }
    finally { setBusy(false) }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-900 p-4">
      <form onSubmit={submit} className="w-full max-w-sm space-y-4 rounded-xl bg-white p-6 shadow-xl">
        <div className="flex items-center gap-2">
          <Activity className="text-indigo-600" />
          <div>
            <h1 className="font-semibold leading-tight">Bizentrix Endpoint Manager</h1>
            <p className="text-xs text-slate-500">Sign in to continue</p>
          </div>
        </div>
        <ErrorMsg>{error}</ErrorMsg>
        <Field label="Username"><Input autoFocus required autoComplete="username" value={username} onChange={e => setUsername(e.target.value)} /></Field>
        <Field label="Password"><Input required type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} /></Field>
        <Button type="submit" variant="primary" className="w-full" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</Button>
      </form>
    </div>
  )
}
