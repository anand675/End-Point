import { Pencil, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { del, get, patch, post } from '../api'
import { useAuth } from '../auth'
import { Button, Empty, ErrorMsg, Field, Input, Modal, PageHeader, Pager, Select, Spinner, Table } from '../components/ui'
import { useFetch } from '../hooks'
import type { Page, Role, User } from '../types'

const ROLES: [Role, string][] = [['SUPER_ADMIN', 'Super Admin'], ['ADMIN', 'Admin'], ['DEVOPS', 'DevOps Engineer'], ['DEVELOPER', 'Developer'], ['VIEWER', 'Viewer']]
type Form = Partial<User> & { password?: string }

function UserForm({ initial, onClose, onDone }: { initial: Form; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState<Form>(initial)
  const [err, setErr] = useState('')
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF(p => ({ ...p, [k]: v }))
  async function submit(e: FormEvent) {
    e.preventDefault(); setErr('')
    const body = { ...f }
    if (!body.password) delete body.password
    try { await (f.id ? patch(`/auth/users/${f.id}/`, body) : post('/auth/users/', body)); onDone() }
    catch (x) { setErr(x instanceof Error ? x.message : 'Save failed') }
  }
  return (
    <Modal title={f.id ? `Edit ${initial.username}` : 'Add user'} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <ErrorMsg>{err}</ErrorMsg>
        <Field label="Username *"><Input required disabled={!!f.id} value={f.username ?? ''} onChange={e => set('username', e.target.value)} /></Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="First name"><Input value={f.first_name ?? ''} onChange={e => set('first_name', e.target.value)} /></Field>
          <Field label="Last name"><Input value={f.last_name ?? ''} onChange={e => set('last_name', e.target.value)} /></Field>
        </div>
        <Field label="Email"><Input type="email" value={f.email ?? ''} onChange={e => set('email', e.target.value)} /></Field>
        <Field label="Department"><Input value={f.department ?? ''} onChange={e => set('department', e.target.value)} /></Field>
        <Field label="Role"><Select value={f.role} onChange={e => set('role', e.target.value as Role)}>{ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></Field>
        <Field label={f.id ? 'New password' : 'Password *'} hint={f.id ? 'Leave blank to keep unchanged' : 'Min 8 characters'}>
          <Input type="password" autoComplete="new-password" required={!f.id} value={f.password ?? ''} onChange={e => set('password', e.target.value)} />
        </Field>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.can_access_credentials} onChange={e => set('can_access_credentials', e.target.checked)} /> Can access Credentials Vault</label>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_active ?? true} onChange={e => set('is_active', e.target.checked)} /> Active</label>
        <div className="flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary">Save</Button></div>
      </form>
    </Modal>
  )
}

export default function UsersPage() {
  const { user: me } = useAuth()
  const [page, setPage] = useState(1)
  const { data, loading, error, reload } = useFetch(() => get<Page<User>>(`/auth/users/?page=${page}`), [page])
  const [editing, setEditing] = useState<Form | null>(null)
  const [err, setErr] = useState('')

  async function remove(u: User) {
    if (!confirm(`Delete user "${u.username}"?`)) return
    try { await del(`/auth/users/${u.id}/`); reload() } catch (e) { setErr(e instanceof Error ? e.message : 'Failed') }
  }

  return (
    <>
      <PageHeader title="Users" subtitle="Manage accounts and roles"
        actions={<Button variant="primary" onClick={() => setEditing({ role: 'VIEWER', is_active: true, can_access_credentials: false })}><Plus size={15} /> Add user</Button>} />
      <ErrorMsg>{error || err}</ErrorMsg>
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading && !data ? <Spinner /> : !data?.results.length ? <Empty>No users.</Empty> : (
          <Table head={['User', 'Role', 'Department', 'Vault', 'Active', '']}>
            {data.results.map(u => (
              <tr key={u.id}>
                <td className="px-3 py-2"><div className="font-medium">{u.username}</div><div className="text-xs text-slate-500">{u.email}</div></td>
                <td className="px-3 py-2">{u.role_display}</td>
                <td className="px-3 py-2">{u.department || '—'}</td>
                <td className="px-3 py-2">{u.has_credential_access ? 'Yes' : 'No'}</td>
                <td className="px-3 py-2">{u.is_active ? 'Yes' : <span className="text-red-600">No</span>}</td>
                <td className="px-3 py-2"><div className="flex justify-end gap-1">
                  <Button variant="ghost" title="Edit" onClick={() => setEditing(u)}><Pencil size={15} /></Button>
                  {u.id !== me?.id && <Button variant="ghost" title="Delete" onClick={() => remove(u)}><Trash2 size={15} className="text-red-600" /></Button>}
                </div></td>
              </tr>
            ))}
          </Table>
        )}
      </div>
      {data && <Pager count={data.count} page={page} onPage={setPage} />}
      {editing && <UserForm initial={editing} onClose={() => setEditing(null)} onDone={() => { setEditing(null); reload() }} />}
    </>
  )
}
