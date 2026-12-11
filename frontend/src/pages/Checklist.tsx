import { useState } from 'react'
import { get, post } from '../api'
import { useAuth } from '../auth'
import { ErrorMsg, Input, PageHeader, Select, Spinner, StatusBadge, Table, Empty } from '../components/ui'
import { useFetch } from '../hooks'
import { STATUS_LABEL, STATUSES, type ChecklistRow, type Status } from '../types'

const today = () => new Date().toLocaleDateString('en-CA') // YYYY-MM-DD in local time

export default function ChecklistPage() {
  const { user } = useAuth()
  const [date, setDate] = useState(today())
  const { data, loading, error, reload } = useFetch(
    () => get<{ date: string; rows: ChecklistRow[] }>(`/endpoints/checklist/sheet/?date=${date}`), [date])
  const [err, setErr] = useState('')

  async function record(row: ChecklistRow, status: Status, notes: string) {
    setErr('')
    try { await post('/endpoints/checklist/record/', { website: row.website, date, status, notes }); reload() }
    catch (e) { setErr(e instanceof Error ? e.message : 'Failed') }
  }

  const rows = data?.rows ?? []
  const done = rows.filter(r => r.record).length

  return (
    <>
      <PageHeader title="Daily Checklist" subtitle={`${done} of ${rows.length} checked for ${date}`}
        actions={<Input type="date" max={today()} value={date} onChange={e => e.target.value && setDate(e.target.value)} />} />
      <ErrorMsg>{error || err}</ErrorMsg>
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading && !data ? <Spinner /> : !rows.length ? <Empty>No websites registered yet.</Empty> : (
          <Table head={['#', 'Application', 'Status', 'Notes', 'Checked by', 'Set status']}>
            {rows.map(r => (
              <tr key={r.website}>
                <td className="px-3 py-2 text-slate-400">{r.serial_number}</td>
                <td className="px-3 py-2"><div className="font-medium">{r.application_name}</div><div className="text-xs text-slate-500">{r.endpoint_url}</div></td>
                <td className="px-3 py-2">{r.record ? <StatusBadge status={r.record.status} /> : <span className="text-xs text-slate-400">Not checked</span>}</td>
                <td className="px-3 py-2 text-xs text-slate-600">{r.record?.notes || '—'}</td>
                <td className="px-3 py-2 text-xs">{r.record?.checked_by_username ?? '—'}</td>
                <td className="px-3 py-2">
                  {user?.can_update_status ? (
                    <Select aria-label={`Set status for ${r.application_name}`} value="" onChange={e => {
                      const s = e.target.value as Status
                      if (!s) return
                      const notes = prompt(`Notes for ${r.application_name} (optional):`, '') ?? ''
                      record(r, s, notes)
                    }}>
                      <option value="">Record…</option>
                      {STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
                    </Select>
                  ) : <span className="text-xs text-slate-400">Read only</span>}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </div>
    </>
  )
}
