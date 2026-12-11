import { CheckCircle2, Pencil, Plug, Plus, Trash2, XCircle } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { del, get, patch, post } from '../api'
import { useAuth } from '../auth'
import { Button, Empty, ErrorMsg, Field, Input, Modal, PageHeader, Pager, Spinner, Table, fmtDate } from '../components/ui'
import { useFetch } from '../hooks'
import type { Page, Server } from '../types'

type Form = Partial<Server> & { password?: string; pem_key?: string }
type TestResult = { ok: boolean; message: string; latency_ms: number | null }

function TestBadge({ s }: { s: Server }) {
  if (s.last_test_ok === null) return <span className="text-xs text-slate-400">Not tested</span>
  return s.last_test_ok
    ? <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700"><CheckCircle2 size={14} /> Connected</span>
    : <span className="inline-flex items-center gap-1 text-xs font-medium text-red-700" title={s.last_test_message}><XCircle size={14} /> Failed</span>
}

function ServerForm({ initial, onClose, onDone }: { initial: Form; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState<Form>(initial)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [testing, setTesting] = useState(false)
  const [result, setResult] = useState<TestResult | null>(null)
  const [pemName, setPemName] = useState('')
  const editing = !!f.id
  const auth = f.auth_type ?? 'PASSWORD'
  const set = <K extends keyof Form>(k: K, v: Form[K]) => { setF(p => ({ ...p, [k]: v })); setResult(null) }

  function onPem(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    if (!file) return
    setErr('')
    if (file.size > 20000) { setErr('Key file is too large (max 20 KB).'); e.target.value = ''; return }
    file.text().then(text => {
      if (!text.includes('PRIVATE KEY') && !text.startsWith('PuTTY-User-Key-File')) { setErr('That does not look like a private key file (.pem or .ppk).'); setPemName(''); return }
      setF(p => ({ ...p, pem_key: text, pem_filename: file.name })); setPemName(file.name); setResult(null)
    })
  }

  const payload = () => {
    const body: Form = { ...f, host: (f.host ?? '').trim(), port: Number(f.port) || 22 }
    if (!body.password) delete body.password
    if (!body.pem_key) delete body.pem_key
    return body
  }

  async function test() {
    setTesting(true); setErr(''); setResult(null)
    try { setResult(await post<TestResult>('/endpoints/servers/test/', { ...payload(), id: f.id })) }
    catch (x) { setErr(x instanceof Error ? x.message : 'Test failed') } finally { setTesting(false) }
  }

  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setErr('')
    try { await (editing ? patch(`/endpoints/servers/${f.id}/`, payload()) : post('/endpoints/servers/', payload())); onDone() }
    catch (x) { setErr(x instanceof Error ? x.message : 'Save failed') } finally { setBusy(false) }
  }

  return (
    <Modal title={editing ? `Edit ${initial.name}` : 'Add server'} onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-4">
        <ErrorMsg>{err}</ErrorMsg>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Server name *"><Input autoFocus required placeholder="e.g. Production Server 1" value={f.name ?? ''} onChange={e => set('name', e.target.value)} /></Field>
          <Field label="IP address or hostname *"><Input required placeholder="10.0.0.5" value={f.host ?? ''} onChange={e => set('host', e.target.value)} /></Field>
          <Field label="SSH port"><Input type="number" min={1} max={65535} value={f.port ?? 22} onChange={e => set('port', Number(e.target.value))} /></Field>
          <Field label="Login username *" hint="e.g. ubuntu, ec2-user, root"><Input required value={f.username ?? ''} onChange={e => set('username', e.target.value)} /></Field>
        </div>

        <div className="rounded-lg border border-slate-200 p-3">
          <div className="mb-3 flex gap-4 text-sm font-medium">
            <label className="flex items-center gap-2"><input type="radio" checked={auth === 'PASSWORD'} onChange={() => set('auth_type', 'PASSWORD')} /> Password</label>
            <label className="flex items-center gap-2"><input type="radio" checked={auth === 'PEM'} onChange={() => set('auth_type', 'PEM')} /> Key file (.pem / .ppk)</label>
          </div>
          {auth === 'PASSWORD' ? (
            <Field label="Password" hint={editing && f.has_password ? 'Leave blank to keep the stored password' : 'Stored encrypted'}>
              <Input type="password" autoComplete="new-password" value={f.password ?? ''} onChange={e => set('password', e.target.value)} />
            </Field>
          ) : (
            <Field label="Private key file" hint={editing && f.has_pem_key && !pemName ? `Stored: ${f.pem_filename || 'key.pem'}. Choose a file only to replace it.` : '.pem or PuTTY .ppk, without a passphrase. Stored encrypted.'}>
              <input type="file" onChange={onPem}
                className="block w-full text-sm file:mr-3 file:rounded-md file:border file:border-slate-300 file:bg-white file:px-3 file:py-1.5 file:text-sm file:font-medium hover:file:bg-slate-50" />
            </Field>
          )}
          {pemName && auth === 'PEM' && <div className="mt-2 text-sm text-emerald-700">Ready to save: {pemName}</div>}
        </div>

        <Field label="Description"><Input placeholder="optional, e.g. AWS Mumbai, hosts the HR apps" value={f.description ?? ''} onChange={e => set('description', e.target.value)} /></Field>

        {result && (
          <div role="status" className={`rounded-md border px-3 py-2 text-sm ${result.ok ? 'border-emerald-200 bg-emerald-50 text-emerald-800' : 'border-red-200 bg-red-50 text-red-700'}`}>
            {result.ok ? 'Success: ' : 'Failed: '}{result.message}
          </div>
        )}

        <div className="flex items-center justify-between gap-2">
          <Button onClick={test} disabled={testing || !f.host || !f.username}><Plug size={15} /> {testing ? 'Testing...' : 'Test connection'}</Button>
          <div className="flex gap-2">
            <Button onClick={onClose}>Cancel</Button>
            <Button type="submit" variant="primary" disabled={busy}>{busy ? 'Saving...' : 'Save server'}</Button>
          </div>
        </div>
      </form>
    </Modal>
  )
}

export default function ServersPage() {
  const { user } = useAuth()
  const canAdd = !!user?.can_manage_servers
  const [page, setPage] = useState(1)
  const { data, loading, error, reload } = useFetch(() => get<Page<Server>>(`/endpoints/servers/?page=${page}`), [page], 30000)
  const [editing, setEditing] = useState<Form | null>(null)
  const [busyId, setBusyId] = useState<number | null>(null)
  const [msg, setMsg] = useState('')

  async function test(s: Server) {
    setBusyId(s.id); setMsg('')
    try {
      const r = await post<TestResult>('/endpoints/servers/test/', { id: s.id })
      setMsg(`${s.name}: ${r.ok ? 'connected' : 'failed'} - ${r.message}`)
      reload()
    } catch (e) { setMsg(e instanceof Error ? e.message : 'Test failed') } finally { setBusyId(null) }
  }
  async function remove(s: Server) {
    const note = s.website_count ? ` ${s.website_count} website(s) use it and will be left without a server.` : ''
    if (!confirm(`Delete server "${s.name}"?${note}`)) return
    try { await del(`/endpoints/servers/${s.id}/`); reload() } catch (e) { setMsg(e instanceof Error ? e.message : 'Delete failed') }
  }

  return (
    <>
      <PageHeader title="Servers" subtitle="Add each server once, then just pick it when you add an application"
        actions={canAdd && <Button variant="primary" onClick={() => setEditing({ auth_type: 'PASSWORD', port: 22 })}><Plus size={15} /> Add server</Button>} />
      {!canAdd && <div className="mb-4 rounded-md bg-slate-100 px-3 py-2 text-sm text-slate-600">You can only see the servers an admin has given you access to. Ask an admin if you need to add or change a server.</div>}
      <ErrorMsg>{error}</ErrorMsg>
      {msg && <div className="mb-4 rounded-md bg-indigo-50 px-3 py-2 text-sm text-indigo-800">{msg}</div>}
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading && !data ? <Spinner /> : !data?.results.length ? <Empty>{canAdd ? 'No servers yet. Click "Add server" to create the first one.' : 'No servers have been shared with you yet. Ask an admin to give you access.'}</Empty> : (
          <Table head={['Server', 'Address', 'Login', 'Connection', 'Last tested', 'Apps', '']}>
            {data.results.map(s => (
              <tr key={s.id} className="hover:bg-slate-50">
                <td className="px-3 py-2"><div className="font-medium">{s.name}</div>{s.description && <div className="text-xs text-slate-500">{s.description}</div>}</td>
                <td className="px-3 py-2 text-xs">{s.host}:{s.port}</td>
                <td className="px-3 py-2 text-xs">{s.username} <span className="text-slate-400">({s.auth_type === 'PEM' ? 'key file' : 'password'})</span></td>
                <td className="px-3 py-2"><TestBadge s={s} />{s.last_test_ok === false && <div className="max-w-56 truncate text-xs text-red-600" title={s.last_test_message}>{s.last_test_message}</div>}</td>
                <td className="px-3 py-2 text-xs whitespace-nowrap">{fmtDate(s.last_tested_at)}</td>
                <td className="px-3 py-2">{s.website_count}</td>
                <td className="px-3 py-2">
                  {s.can_edit && (
                    <div className="flex justify-end gap-1">
                      <Button variant="ghost" title="Test connection" disabled={busyId === s.id} onClick={() => test(s)}><Plug size={15} /> {busyId === s.id ? 'Testing...' : 'Test'}</Button>
                      <Button variant="ghost" title="Edit" onClick={() => setEditing(s)}><Pencil size={15} /></Button>
                      <Button variant="ghost" title="Delete" onClick={() => remove(s)}><Trash2 size={15} className="text-red-600" /></Button>
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </Table>
        )}
      </div>
      {data && <Pager count={data.count} page={page} onPage={setPage} />}
      {editing && <ServerForm initial={editing} onClose={() => setEditing(null)} onDone={() => { setEditing(null); reload() }} />}
    </>
  )
}
