import { useEffect, useState, type FormEvent } from 'react'
import { get, patch } from '../api'
import { useAuth } from '../auth'
import { Button, Card, ErrorMsg, Field, Input, PageHeader, Spinner } from '../components/ui'
import { useFetch } from '../hooks'
import type { MonitoringSettings } from '../types'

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
  const canEdit = !!user?.has_full_access
  const num = (k: keyof MonitoringSettings, label: string, min = 1) => f && (
    <Field label={label}><Input type="number" min={min} disabled={!canEdit} value={Number(f[k])} onChange={e => setF({ ...f, [k]: Number(e.target.value) })} /></Field>
  )

  return (
    <>
      <PageHeader title="Settings" />
      <div className="grid max-w-2xl gap-4">
        <Card title="Monitoring">
          {loading ? <Spinner /> : f && (
            <form onSubmit={submit} className="space-y-4">
              <ErrorMsg>{error || err}</ErrorMsg>
              {msg && <div className="rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{msg}</div>}
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" disabled={!canEdit} checked={f.auto_monitoring_enabled} onChange={e => setF({ ...f, auto_monitoring_enabled: e.target.checked })} /> Automatic monitoring enabled</label>
              {num('default_interval_minutes', 'Default interval (minutes)')}
              {num('request_timeout_seconds', 'Request timeout (seconds)')}
              {num('ssl_warning_days', 'SSL expiry warning (days)')}
              {canEdit ? <Button type="submit" variant="primary">Save</Button> : <p className="text-xs text-slate-500">Only an Admin or Super Admin can change these.</p>}
            </form>
          )}
        </Card>
      </div>
    </>
  )
}
