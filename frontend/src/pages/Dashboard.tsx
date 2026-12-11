import { AlertTriangle, CheckCircle2, Clock, RefreshCw, ShieldAlert, Wrench } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get, post } from '../api'
import { useAuth } from '../auth'
import { useAlerts } from '../components/alerts'
import { Button, Card, Empty, ErrorMsg, PageHeader, Spinner, StatusBadge, STATUS_DOT, fmtDate } from '../components/ui'
import { useFetch } from '../hooks'
import { STATUS_LABEL, STATUSES, type Dashboard } from '../types'

function Stat({ label, value, total, icon, tone, bar }: { label: string; value: number; total: number; icon: React.ReactNode; tone: string; bar: string }) {
  const pct = total > 0 ? Math.round((value / total) * 100) : 0
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm transition hover:shadow-md">
      <div className="flex items-center justify-between">
        <div className={`rounded-lg p-2.5 ${tone}`}>{icon}</div>
        <span className="text-xs font-medium text-slate-400">{pct}%</span>
      </div>
      <div className="mt-3 text-3xl font-semibold tracking-tight text-slate-900">{value}</div>
      <div className="text-sm text-slate-500">{label}</div>
      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-slate-100"><div className={`h-full rounded-full ${bar}`} style={{ width: `${pct}%` }} /></div>
    </div>
  )
}

function Legend() {
  return (
    <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
      {STATUSES.map(s => <span key={s} className="flex items-center gap-1.5"><span className={`h-2.5 w-2.5 rounded-sm ${STATUS_DOT[s]}`} />{STATUS_LABEL[s]}</span>)}
    </div>
  )
}

function Trend({ data }: { data: Dashboard['trend'] }) {
  return (
    <div className="flex h-40 items-end gap-1.5" role="img" aria-label="14 day status trend">
      {data.map(d => {
        const total = STATUSES.reduce((n, s) => n + d[s], 0)
        return (
          <div key={d.date} className="flex h-full flex-1 flex-col justify-end" title={`${d.date}: ${STATUSES.map(s => `${STATUS_LABEL[s]} ${d[s]}`).join(', ')}`}>
            {total === 0 ? <div className="h-1 rounded bg-slate-100" /> : (
              <div className="flex flex-col-reverse overflow-hidden rounded" style={{ height: '100%' }}>
                {STATUSES.map(s => d[s] > 0 && <div key={s} className={STATUS_DOT[s]} style={{ flex: d[s] }} />)}
              </div>
            )}
            <div className="mt-1 text-center text-[10px] text-slate-400">{d.date.slice(8)}</div>
          </div>
        )
      })}
    </div>
  )
}

export default function DashboardPage() {
  const { user } = useAuth()
  const { version } = useAlerts()
  // the whole dashboard re-fetches by itself every 30 s (and when you return to the tab)
  const { data, error, loading, reload } = useFetch(() => get<Dashboard>('/endpoints/dashboard/'), [version], 30000)
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState('')

  async function checkAll() {
    setBusy(true); setMsg('')
    try {
      const r = await post<{ checked: number }>('/endpoints/websites/check_all/')
      setMsg(`Checked ${r.checked} websites.`)
      reload()
    } catch (e) { setMsg(e instanceof Error ? e.message : 'Failed') } finally { setBusy(false) }
  }

  if (loading && !data) return <Spinner />
  if (error) return <ErrorMsg>{error}</ErrorMsg>
  if (!data) return null

  return (
    <>
      <PageHeader
        title="Dashboard" subtitle="Live overview of all monitored endpoints"
        actions={<>
          <Button onClick={reload}><RefreshCw size={15} /> Refresh</Button>
          {user?.can_update_status && <Button variant="primary" disabled={busy} onClick={checkAll}>{busy ? 'Checking…' : 'Check all now'}</Button>}
        </>}
      />
      {data.monitor.stale && (
        <div className="mb-4 flex items-start gap-3 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800" role="alert">
          <AlertTriangle size={18} className="mt-0.5 shrink-0" />
          <div>
            <div className="font-semibold">Automatic monitoring is not running</div>
            <div className="text-xs">{data.monitor.last_scan_at ? `The monitor last ran ${fmtDate(data.monitor.last_scan_at)}.` : 'The monitor has never run.'} Websites will not be re-checked, so a site that goes down will still show "Working". On the server run: <code className="rounded bg-red-100 px-1">sudo systemctl restart end-point-monitor</code></div>
          </div>
        </div>
      )}
      {!data.monitor.stale && (data.by_status.NOT_WORKING > 0 ? (
        <div className="mb-5 flex items-center gap-3 rounded-xl border border-red-200 bg-gradient-to-r from-red-50 to-white px-5 py-4">
          <span className="relative flex h-3 w-3"><span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-red-400 opacity-75" /><span className="relative inline-flex h-3 w-3 rounded-full bg-red-500" /></span>
          <div>
            <div className="font-semibold text-red-800">{data.by_status.NOT_WORKING} {data.by_status.NOT_WORKING === 1 ? 'application is' : 'applications are'} down</div>
            <div className="text-xs text-red-700/80">{data.failing.slice(0, 3).map(w => w.application_name).join(', ')}{data.failing.length > 3 ? ` and ${data.failing.length - 3} more` : ''}</div>
          </div>
        </div>
      ) : (
        <div className="mb-5 flex items-center gap-3 rounded-xl border border-emerald-200 bg-gradient-to-r from-emerald-50 to-white px-5 py-4">
          <CheckCircle2 className="text-emerald-600" size={22} />
          <div>
            <div className="font-semibold text-emerald-800">All systems operational</div>
            <div className="text-xs text-emerald-700/80">{data.by_status.WORKING} of {data.total} applications are working{data.uptime_24h_percent !== null ? ` · ${data.uptime_24h_percent}% uptime in the last 24 hours` : ''}</div>
          </div>
        </div>
      ))}
      {msg && <div className="mb-4 rounded-md bg-indigo-50 px-3 py-2 text-sm text-indigo-800">{msg}</div>}

      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Stat label="Working" value={data.by_status.WORKING} total={data.total} icon={<CheckCircle2 size={20} />} tone="bg-emerald-100 text-emerald-700" bar="bg-emerald-500" />
        <Stat label="Not working" value={data.by_status.NOT_WORKING} total={data.total} icon={<AlertTriangle size={20} />} tone="bg-red-100 text-red-700" bar="bg-red-500" />
        <Stat label="Under maintenance" value={data.by_status.UNDER_MAINTENANCE} total={data.total} icon={<Wrench size={20} />} tone="bg-amber-100 text-amber-700" bar="bg-amber-500" />
        <Stat label="Pending verification" value={data.by_status.PENDING_VERIFICATION} total={data.total} icon={<Clock size={20} />} tone="bg-slate-100 text-slate-600" bar="bg-slate-400" />
      </div>

      <div className="mb-6 grid gap-4 lg:grid-cols-3">
        <Card title="Last 14 days" className="lg:col-span-2"><Trend data={data.trend} /><Legend /></Card>
        <Card title="Last 24 hours">
          <div className="mb-4">
            <div className="flex items-baseline justify-between">
              <span className="text-xs font-medium uppercase tracking-wide text-slate-500">Uptime</span>
              <span className="text-3xl font-semibold tracking-tight text-slate-900">{data.uptime_24h_percent === null ? '—' : `${data.uptime_24h_percent}%`}</span>
            </div>
            <div className="mt-2 h-2 overflow-hidden rounded-full bg-red-100"><div className="h-full rounded-full bg-emerald-500" style={{ width: `${data.uptime_24h_percent ?? 0}%` }} /></div>
          </div>
          <dl className="divide-y divide-slate-100 text-sm">
            <div className="flex justify-between py-2"><dt className="text-slate-500">Total websites</dt><dd className="font-medium">{data.total}</dd></div>
            <div className="flex justify-between py-2"><dt className="text-slate-500">Checks run</dt><dd className="font-medium">{data.checks_24h}</dd></div>
            <div className="flex justify-between py-2"><dt className="text-slate-500">Avg response</dt><dd className="font-medium">{data.avg_response_ms_24h === null ? '—' : `${data.avg_response_ms_24h} ms`}</dd></div>
            <div className="flex justify-between py-2"><dt className="text-slate-500">Never checked</dt><dd className="font-medium">{data.never_checked}</dd></div>
          </dl>
        </Card>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Failing endpoints" actions={<Link className="text-xs text-indigo-600" to="/websites">View all</Link>}>
          {data.failing.length === 0 ? <Empty>Nothing is failing. 🎉</Empty> : (
            <ul className="divide-y divide-slate-100">
              {data.failing.map(w => (
                <li key={w.id} className="flex items-start justify-between gap-3 py-2 text-sm">
                  <div className="flex min-w-0 items-start gap-2.5">
                    <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-red-500" />
                    <div className="min-w-0">
                      <div className="font-medium">{w.application_name}</div>
                      <div className="truncate text-xs text-slate-500" title={w.last_error_message}>{w.last_error_message || w.endpoint_url}</div>
                    </div>
                  </div>
                  <span className="shrink-0 text-xs text-slate-400">{fmtDate(w.last_checked_at)}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title={`SSL expiring within ${data.ssl_warning_days} days`}>
          {data.ssl_expiring.length === 0 ? <Empty>No certificates expiring soon.</Empty> : (
            <ul className="divide-y divide-slate-100">
              {data.ssl_expiring.map(w => (
                <li key={w.id} className="flex items-center justify-between py-2 text-sm">
                  <span className="flex items-center gap-2"><ShieldAlert size={15} className={(w.ssl_days_remaining ?? 0) < 7 ? 'text-red-500' : 'text-amber-500'} />{w.application_name}</span>
                  <span className="text-xs text-slate-500">{w.ssl_expiry_date} ({w.ssl_days_remaining}d)</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Recent checks" className="lg:col-span-2" actions={<Link className="text-xs text-indigo-600" to="/checks">View all checks</Link>}>
          {data.recent_activity.length === 0 ? <Empty>No checks recorded yet.</Empty> : (
            <div className="text-sm">
              <div className="hidden grid-cols-[minmax(0,1fr)_9rem_11rem_10rem] gap-4 border-b border-slate-100 px-1 pb-2 text-xs font-semibold uppercase tracking-wide text-slate-500 sm:grid">
                <span>Application</span><span>Status</span><span>Checked by</span><span className="text-right">When</span>
              </div>
              <ul className="divide-y divide-slate-100">
                {data.recent_activity.map(h => (
                  <li key={h.id} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1 px-1 py-2.5 sm:grid-cols-[minmax(0,1fr)_9rem_11rem_10rem]">
                    <span className="truncate font-medium text-slate-800" title={h.application_name}>{h.application_name}</span>
                    <span className="justify-self-end sm:justify-self-start"><StatusBadge status={h.status} /></span>
                    <span className="truncate text-xs text-slate-500">
                      {h.checked_by_username === 'Auto Monitor' ? 'Automatic monitor' : `${h.source_display} · ${h.checked_by_username}`}
                    </span>
                    <span className="whitespace-nowrap text-xs text-slate-400 sm:text-right">{fmtDate(h.checked_at)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </Card>
      </div>
    </>
  )
}
