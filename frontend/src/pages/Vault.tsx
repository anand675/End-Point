import { Eye, Pencil, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { del, get, post, put } from '../api'
import { Button, Empty, ErrorMsg, Field, Input, Modal, PageHeader, Pager, Spinner, Table, Textarea } from '../components/ui'
import { useDebounced, useFetch } from '../hooks'
import type { Credential, Page } from '../types'

type Form = Partial<Credential> & { password?: string }

function CredForm({ initial, onClose, onDone }: { initial: Form; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState<Form>(initial)
  const [err, setErr] = useState('')
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF(p => ({ ...p, [k]: v }))
  async function submit(e: FormEvent) {
    e.preventDefault(); setErr('')
    const body = { ...f }
    if (!body.password) delete body.password
    try { await (f.id ? put(`/vault/credentials/${f.id}/`, body) : post('/vault/credentials/', body)); onDone() }
    catch (x) { setErr(x instanceof Error ? x.message : 'Save failed') }
  }
  const t = (k: keyof Form, label: string, type = 'text') => (
    <Field label={label}><Input type={type} value={(f[k] as string) ?? ''} onChange={e => set(k, e.target.value as never)} /></Field>
  )
  return (
    <Modal title={f.id ? 'Edit credential' : 'Add credential'} onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-4">
        <ErrorMsg>{err}</ErrorMsg>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Application name *"><Input required value={f.application_name ?? ''} onChange={e => set('application_name', e.target.value)} /></Field>
          {t('admin_login_url', 'Admin login URL', 'url')}
          {t('username', 'Username')}
          <Field label="Password" hint={f.id && f.has_password ? 'Leave blank to keep the current password' : 'Encrypted with AES-256-GCM'}>
            <Input type="password" autoComplete="new-password" value={f.password ?? ''} onChange={e => set('password', e.target.value)} />
          </Field>
          {t('hosting_provider', 'Hosting provider')}
          {t('server_username', 'Server username')}
          {t('domain_provider', 'Domain provider')}
        </div>
        <Field label="Database info"><Textarea value={f.database_info ?? ''} onChange={e => set('database_info', e.target.value)} /></Field>
        <Field label="Notes"><Textarea value={f.notes ?? ''} onChange={e => set('notes', e.target.value)} /></Field>
        <div className="flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary">Save</Button></div>
      </form>
    </Modal>
  )
}

function RevealDialog({ cred, onClose }: { cred: Credential; onClose: () => void }) {
  const [pw, setPw] = useState('')
  const [secret, setSecret] = useState<string | null>(null)
  const [err, setErr] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault(); setErr('')
    try { const r = await post<{ password: string }>(`/vault/credentials/${cred.id}/reveal/`, { password: pw }); setSecret(r.password); setPw('') }
    catch (x) { setErr(x instanceof Error ? x.message : 'Failed') }
  }
  return (
    <Modal title={`Reveal password – ${cred.application_name}`} onClose={onClose}>
      {secret === null ? (
        <form onSubmit={submit} className="space-y-4">
          <p className="text-sm text-slate-600">Re-enter <b>your own</b> account password to continue. This access is logged.</p>
          <ErrorMsg>{err}</ErrorMsg>
          <Field label="Your password"><Input autoFocus required type="password" autoComplete="current-password" value={pw} onChange={e => setPw(e.target.value)} /></Field>
          <div className="flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary">Reveal</Button></div>
        </form>
      ) : (
        <div className="space-y-3">
          <code className="block break-all rounded bg-slate-100 p-3 text-sm">{secret || '(empty)'}</code>
          <div className="flex justify-end gap-2">
            <Button onClick={() => navigator.clipboard?.writeText(secret)}>Copy</Button>
            <Button variant="primary" onClick={onClose}>Done</Button>
          </div>
        </div>
      )}
    </Modal>
  )
}

export default function VaultPage() {
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const q = useDebounced(search)
  const { data, loading, error, reload } = useFetch(() => get<Page<Credential>>(`/vault/credentials/?page=${page}&search=${encodeURIComponent(q)}`), [q, page])
  const [editing, setEditing] = useState<Form | null>(null)
  const [reveal, setReveal] = useState<Credential | null>(null)
  const [err, setErr] = useState('')

  async function remove(c: Credential) {
    if (!confirm(`Delete credential for "${c.application_name}"?`)) return
    try { await del(`/vault/credentials/${c.id}/`); reload() } catch (e) { setErr(e instanceof Error ? e.message : 'Failed') }
  }

  return (
    <>
      <PageHeader title="Credentials Vault" subtitle="Passwords are encrypted at rest and every reveal is audited"
        actions={<Button variant="primary" onClick={() => setEditing({ application_name: '' })}><Plus size={15} /> Add credential</Button>} />
      <Input className="mb-4 max-w-xs" placeholder="Search…" value={search} onChange={e => { setSearch(e.target.value); setPage(1) }} />
      <ErrorMsg>{error || err}</ErrorMsg>
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading && !data ? <Spinner /> : !data?.results.length ? <Empty>No credentials stored.</Empty> : (
          <Table head={['Application', 'Username', 'Password', 'Hosting', 'Domain', 'Added by', '']}>
            {data.results.map(c => (
              <tr key={c.id}>
                <td className="px-3 py-2 font-medium">{c.application_name}</td>
                <td className="px-3 py-2">{c.username || '—'}</td>
                <td className="px-3 py-2">{c.has_password ? <span className="tracking-widest">••••••••</span> : '—'}</td>
                <td className="px-3 py-2">{c.hosting_provider || '—'}</td>
                <td className="px-3 py-2">{c.domain_provider || '—'}</td>
                <td className="px-3 py-2 text-xs">{c.created_by_username || '—'}</td>
                <td className="px-3 py-2"><div className="flex justify-end gap-1">
                  {c.has_password && <Button variant="ghost" title="Reveal password" onClick={() => setReveal(c)}><Eye size={15} /></Button>}
                  <Button variant="ghost" title="Edit" onClick={() => setEditing(c)}><Pencil size={15} /></Button>
                  <Button variant="ghost" title="Delete" onClick={() => remove(c)}><Trash2 size={15} className="text-red-600" /></Button>
                </div></td>
              </tr>
            ))}
          </Table>
        )}
      </div>
      {data && <Pager count={data.count} page={page} onPage={setPage} />}
      {editing && <CredForm initial={editing} onClose={() => setEditing(null)} onDone={() => { setEditing(null); reload() }} />}
      {reveal && <RevealDialog cred={reveal} onClose={() => setReveal(null)} />}
    </>
  )
}
