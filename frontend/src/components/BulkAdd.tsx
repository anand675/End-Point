import { Download, Upload } from 'lucide-react'
import { useRef, useState } from 'react'
import { get, post } from '../api'
import { useFetch } from '../hooks'
import type { ServerOption } from '../types'
import { Button, ErrorMsg, Field, Modal, Select, Table, Textarea } from './ui'

interface Row { line: number; application_name: string; endpoint_url: string; state: 'new' | 'exists' | 'duplicate' | 'invalid'; reason: string }
interface Result { total: number; created: number; counts: Record<Row['state'], number>; rows: Row[] }

const STATE_STYLE: Record<Row['state'], string> = {
  new: 'bg-emerald-100 text-emerald-800',
  exists: 'bg-amber-100 text-amber-800',
  duplicate: 'bg-amber-100 text-amber-800',
  invalid: 'bg-red-100 text-red-800',
}
const STATE_LABEL: Record<Row['state'], string> = { new: 'Will add', exists: 'Already exists', duplicate: 'Repeated', invalid: 'Invalid' }

function downloadTemplate() {
  const csv = 'Application Name,Endpoint URL\nExample App,app1.example.com\nAnother App,https://app2.example.com/health\n'
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }))
  const a = document.createElement('a')
  a.href = url
  a.download = 'bulk-add-template.csv'
  a.click()
  URL.revokeObjectURL(url)
}

export default function BulkAdd({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const servers = useFetch(() => get<ServerOption[]>('/endpoints/servers/options/'))
  const [server, setServer] = useState('')
  const [env, setEnv] = useState('TESTING')
  const [text, setText] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [preview, setPreview] = useState<Result | null>(null)
  const [done, setDone] = useState<Result | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  function build(confirm: boolean) {
    const fd = new FormData()
    if (server) fd.append('server', server)
    fd.append('environment', env)
    fd.append('confirm', String(confirm))
    if (file) fd.append('file', file)
    else fd.append('text', text)
    return fd
  }

  async function run(confirm: boolean) {
    setBusy(true); setErr('')
    try {
      const r = await post<Result>('/endpoints/websites/bulk/', build(confirm))
      if (confirm) { setDone(r); setPreview(null); onDone() } else setPreview(r)
    } catch (e) { setErr(e instanceof Error ? e.message : 'Failed') } finally { setBusy(false) }
  }

  const reset = () => { setPreview(null); setErr('') }
  const hasInput = file !== null || text.trim() !== ''

  if (done) {
    return (
      <Modal title="Bulk add complete" onClose={onClose}>
        <div className="space-y-3 text-sm">
          <div className="rounded-md bg-emerald-50 px-3 py-2 text-emerald-800"><b>{done.created}</b> websites added{server && servers.data ? ` on ${servers.data.find(s => String(s.id) === server)?.name ?? 'the selected server'}` : ''}.</div>
          {done.counts.exists + done.counts.duplicate + done.counts.invalid > 0 && (
            <div className="text-slate-600">Skipped: {done.counts.exists} already existed, {done.counts.duplicate} repeated, {done.counts.invalid} invalid.</div>
          )}
          <p className="text-slate-500">They show as <i>Pending Verification</i> until their first check. Use <b>Check all now</b> on the Dashboard, or wait for the automatic monitor.</p>
          <div className="flex justify-end"><Button variant="primary" onClick={onClose}>Done</Button></div>
        </div>
      </Modal>
    )
  }

  return (
    <Modal title="Bulk add websites" onClose={onClose} wide>
      <div className="space-y-4">
        <ErrorMsg>{err}</ErrorMsg>

        {!preview ? (
          <>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Server" hint={servers.data?.length === 0 ? 'No servers yet. Add one on the Servers page first.' : 'All applications below will be linked to this server'}>
                <Select value={server} onChange={e => setServer(e.target.value)}>
                  <option value="">- None -</option>
                  {servers.data?.map(s => <option key={s.id} value={s.id}>{s.name} ({s.host}){s.last_test_ok === true ? ' - connected' : s.last_test_ok === false ? ' - connection failed' : ''}</option>)}
                </Select>
              </Field>
              <Field label="Environment">
                <Select value={env} onChange={e => setEnv(e.target.value)}>
                  <option value="TESTING">Testing</option><option value="PRODUCTION">Production</option><option value="DEVELOPMENT">Development</option>
                </Select>
              </Field>
            </div>

            <Field label="Paste applications" hint="One per line: Application name, endpoint URL (comma, tab or space separated). https:// is added automatically.">
              <Textarea rows={8} disabled={!!file} placeholder={'HR Portal, hr.example.com\nBilling API, https://billing.example.com/health'} value={text} onChange={e => { setText(e.target.value); reset() }} />
            </Field>

            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span className="text-slate-500">or upload a file (.xlsx, .csv):</span>
              <input ref={fileRef} type="file" accept=".xlsx,.xlsm,.csv,.txt" hidden onChange={e => { setFile(e.target.files?.[0] ?? null); reset(); e.target.value = '' }} />
              <Button onClick={() => fileRef.current?.click()}><Upload size={15} /> Choose file</Button>
              {file && <span>{file.name} <button type="button" className="ml-1 text-red-600 hover:underline" onClick={() => setFile(null)}>remove</button></span>}
              <button type="button" className="ml-auto flex items-center gap-1 text-indigo-600 hover:underline" onClick={downloadTemplate}><Download size={14} /> Download template</button>
            </div>

            <div className="flex justify-end gap-2">
              <Button onClick={onClose}>Cancel</Button>
              <Button variant="primary" disabled={busy || !hasInput} onClick={() => run(false)}>{busy ? 'Checking...' : 'Preview'}</Button>
            </div>
          </>
        ) : (
          <>
            <div className="flex flex-wrap gap-2 text-sm">
              {(['new', 'exists', 'duplicate', 'invalid'] as const).map(k => preview.counts[k] > 0 && (
                <span key={k} className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${STATE_STYLE[k]}`}>{preview.counts[k]} {STATE_LABEL[k].toLowerCase()}</span>
              ))}
              <span className="text-slate-500">of {preview.total} rows</span>
            </div>
            <div className="max-h-80 overflow-y-auto rounded-lg border border-slate-200">
              <Table head={['#', 'Application', 'Endpoint', 'Result']}>
                {preview.rows.map((r, i) => (
                  <tr key={i}>
                    <td className="px-3 py-1.5 text-xs text-slate-400">{r.line}</td>
                    <td className="px-3 py-1.5">{r.application_name || '-'}</td>
                    <td className="px-3 py-1.5 text-xs">{r.endpoint_url || '-'}</td>
                    <td className="px-3 py-1.5">
                      <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATE_STYLE[r.state]}`}>{STATE_LABEL[r.state]}</span>
                      {r.reason && <span className="ml-2 text-xs text-slate-500">{r.reason}</span>}
                    </td>
                  </tr>
                ))}
              </Table>
            </div>
            <div className="flex justify-between gap-2">
              <Button onClick={reset}>Back</Button>
              <Button variant="primary" disabled={busy || preview.counts.new === 0} onClick={() => run(true)}>
                {busy ? 'Importing...' : `Add ${preview.counts.new} website${preview.counts.new === 1 ? '' : 's'}`}
              </Button>
            </div>
          </>
        )}
      </div>
    </Modal>
  )
}
