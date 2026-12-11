import { useEffect, useState, type FormEvent } from 'react'
import { get, patch, post } from '../api'
import { useAuth } from '../auth'
import { Button, Card, ErrorMsg, Field, Input, PageHeader, Spinner } from '../components/ui'
import { useFetch } from '../hooks'
import type { MonitoringSettings } from '../types'

function PasswordCard() {
  const [cur, setCur] = useState('')
  const [next, setNext] = useState('')
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null)
  async function submit(e: FormEvent) {
    e.preventDefault()
    try { await post('/auth/change-password/', { current_password: cur, new_password: next }); setMsg({ ok: true, text: 'Password updated.' }); setCur(''); setNext('') }
    catch (x) { setMsg({ ok: false, text: x instanceof Error ? x.message : 'Failed' }) }
  }
  return (
    <Card title="Change my password">
      <form onSubmit={submit} className="space-y-4">
        {msg && (msg.ok ? <div className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{msg.text}</div> : <ErrorMsg>{msg.text}</ErrorMsg>)}
        <Field label="Current password"><Input type="password" required autoComplete="current-password" value={cur} onChange={e => setCur(e.target.value)} /></Field>
        <Field label="New password" hint="At least 8 characters"><Input type="password" required minLength={8} autoComplete="new-password" value={next} onChange={e => setNext(e.target.value)} /></Field>
        <Button type="submit" variant="primary">Update password</Button>
      </form>
    </Card>
  )
}

export default function SettingsPage() {
  const { user } = useAuth()
  const { data, loading, error } = useFetch(() => get<MonitoringSettings>('/endpoints/settings/'))
  const [f, setF] = useState<MonitoringSettings | null>(null)
  const [msg, setMsg] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => { if (data) setF(data) }, [data])

  async function submit(e: FormEvent) {
    e.preventDefault(); setMsg(''); setErr('')
    try { await patch('/endpoints/settings/', f); setMsg('Settings saved.') } catch (x) { setErr(x instanceof Error ? x.message : 'Failed') }
  }
  const canEdit = !!user?.can_manage_websites
  const num = (k: keyof MonitoringSettings, label: string, min = 1) => f && (
    <Field label={label}><Input type="number" min={min} disabled={!canEdit} value={Number(f[k])} onChange={e => setF({ ...f, [k]: Number(e.target.value) })} /></Field>
  )

  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Monitoring">
          {loading ? <Spinner /> : f && (
            <form onSubmit={submit} className="space-y-4">
              <ErrorMsg>{error || err}</ErrorMsg>
              {msg && <div className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{msg}</div>}
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={!canEdit} checked={f.auto_monitoring_enabled} onChange={e => setF({ ...f, auto_monitoring_enabled: e.target.checked })} /> Automatic monitoring enabled</label>
              {num('default_interval_minutes', 'Default interval (minutes)')}
              {num('request_timeout_seconds', 'Request timeout (seconds)')}
              {num('ssl_warning_days', 'SSL expiry warning (days)')}
              {canEdit ? <Button type="submit" variant="primary">Save</Button> : <p className="text-xs text-slate-500">Only Admin, DevOps and Super Admin can change these.</p>}
            </form>
          )}
        </Card>
        <PasswordCard />
      </div>
    </>
  )
}
