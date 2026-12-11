import { Download, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { download, post } from '../api'
import { useAuth } from '../auth'
import { Button, Card, ErrorMsg, Input, PageHeader, Select, Field, Table } from '../components/ui'

const REPORTS = [
  ['daily', 'Daily status'], ['weekly', 'Weekly (7 days)'], ['monthly', 'Monthly (30 days)'],
  ['working', 'Working websites'], ['failed', 'Failed websites'], ['maintenance', 'Under maintenance'], ['history', 'Monitoring history'],
]

interface ImportResult {
  dry_run: boolean
  total_valid_rows: number
  new_applications_count: number
  existing_applications_count: number
  invalid_rows_count: number
  duplicate_rows_count: number
  imported_apps_count: number
  imported_records_count: number
  skipped_existing_dates: number
  sheets: { sheet: string; status: string; rows: number; reason?: string }[]
  invalid_rows: { sheet: string; row: number; reason: string }[]
}

export default function ReportsPage() {
  const { user } = useAuth()
  const [type, setType] = useState('daily')
  const [date, setDate] = useState('')
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState('')
  const file = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState<ImportResult | null>(null)
  const [pending, setPending] = useState<File | null>(null)
  const [done, setDone] = useState('')

  async function exportReport(fmt: 'xlsx' | 'pdf') {
    setBusy(fmt); setErr('')
    try { await download(`/endpoints/reports/${type}/?file_type=${fmt}${date ? `&date=${date}` : ''}`, `report.${fmt}`) }
    catch (e) { setErr(e instanceof Error ? e.message : 'Export failed') } finally { setBusy('') }
  }

  async function upload(f: File, confirm: boolean) {
    setErr(''); setDone('')
    const fd = new FormData()
    fd.append('file', f)
    fd.append('confirm', String(confirm))
    try {
      const r = await post<ImportResult>('/endpoints/import-excel/', fd)
      if (confirm) { setDone(`Imported ${r.imported_apps_count} new applications and ${r.imported_records_count} records (${r.skipped_existing_dates} already existed).`); setPreview(null); setPending(null) }
      else { setPreview(r); setPending(f) }
    } catch (e) { setErr(e instanceof Error ? e.message : 'Import failed') }
  }

  return (
    <>
      <PageHeader title="Reports & Import" subtitle="Export status reports or import an existing Excel checklist" />
      <ErrorMsg>{err}</ErrorMsg>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card title="Export report">
          <div className="space-y-4">
            <Field label="Report type"><Select value={type} onChange={e => setType(e.target.value)}>{REPORTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
            {['daily', 'weekly', 'monthly'].includes(type) && <Field label="As of date" hint="Defaults to today"><Input type="date" value={date} onChange={e => setDate(e.target.value)} /></Field>}
            <div className="flex gap-2">
              <Button variant="primary" disabled={!!busy} onClick={() => exportReport('xlsx')}><Download size={15} /> {busy === 'xlsx' ? 'Preparing…' : 'Excel'}</Button>
              <Button disabled={!!busy} onClick={() => exportReport('pdf')}><Download size={15} /> {busy === 'pdf' ? 'Preparing…' : 'PDF'}</Button>
            </div>
          </div>
        </Card>

        {user?.can_manage_websites && (
          <Card title="Import from Excel">
            <p className="mb-3 text-sm text-slate-600">Upload <code>Endpoint_Daily_Checklist.xlsx</code>. You will see a preview first; nothing is saved until you confirm. Existing dates are never overwritten.</p>
            <input ref={file} type="file" accept=".xlsx,.xlsm" hidden onChange={e => { const f = e.target.files?.[0]; if (f) upload(f, false); e.target.value = '' }} />
            <Button onClick={() => file.current?.click()}><Upload size={15} /> Choose workbook</Button>
            {done && <div className="mt-3 rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800">{done}</div>}
          </Card>
        )}
      </div>

      {preview && pending && (
        <Card className="mt-4" title={`Import preview – ${pending.name}`}
          actions={<><Button onClick={() => { setPreview(null); setPending(null) }}>Cancel</Button>
            <Button variant="primary" disabled={preview.total_valid_rows === 0} onClick={() => upload(pending, true)}>Confirm import</Button></>}>
          <div className="mb-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
            <div><div className="text-xl font-semibold">{preview.total_valid_rows}</div>valid rows</div>
            <div><div className="text-xl font-semibold">{preview.new_applications_count}</div>new applications</div>
            <div><div className="text-xl font-semibold">{preview.invalid_rows_count}</div>invalid rows</div>
            <div><div className="text-xl font-semibold">{preview.duplicate_rows_count}</div>duplicates</div>
          </div>
          <Table head={['Sheet', 'Result', 'Rows']}>
            {preview.sheets.map(s => <tr key={s.sheet}><td className="px-3 py-2">{s.sheet}</td><td className="px-3 py-2">{s.status}{s.reason ? ` – ${s.reason}` : ''}</td><td className="px-3 py-2">{s.rows}</td></tr>)}
          </Table>
          {preview.invalid_rows.length > 0 && (
            <ul className="mt-3 list-disc pl-5 text-xs text-red-700">{preview.invalid_rows.slice(0, 10).map((r, i) => <li key={i}>{r.sheet} row {r.row}: {r.reason}</li>)}</ul>
          )}
        </Card>
      )}
    </>
  )
}
