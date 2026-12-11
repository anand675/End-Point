import { KeyRound, Pencil, Plus, Trash2 } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { del, get, patch, post } from '../api'
import { useAuth } from '../auth'
import { Button, Empty, ErrorMsg, Field, Input, Modal, PageHeader, Pager, Select, Spinner, Table } from '../components/ui'
import { useFetch } from '../hooks'
import type { Page, Role, ServerOption, User } from '../types'

const ROLES: [Role, string][] = [['SUPER_ADMIN', 'Super Admin'], ['ADMIN', 'Admin'], ['DEVOPS', 'DevOps Engineer'], ['DEVELOPER', 'Developer'], ['VIEWER', 'Viewer']]
type Form = Partial<User> & { password?: string }

function UserForm({ initial, onClose, onDone }: { initial: Form; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState<Form>(initial)
  const { data: servers } = useFetch(() => get<ServerOption[]>('/endpoints/servers/options/'), [])
  const isAdminRole = f.role === 'SUPER_ADMIN' || f.role === 'ADMIN'
  const picked = new Set(f.allowed_servers ?? [])
  const toggleServer = (id: number) => setF(p => {
    const cur = new Set(p.allowed_servers ?? [])
    if (cur.has(id)) cur.delete(id); else cur.add(id)
    return { ...p, allowed_servers: [...cur] }
  })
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
        <div className="rounded-lg border border-slate-200 p-3">
          <div className="mb-2 text-sm font-semibold">What this user can see and do</div>
          {isAdminRole ? (
            <p className="text-sm text-slate-600">Admins see and manage every server and website.</p>
          ) : (
            <div className="space-y-3">
              <div>
                <div className="mb-1 text-xs font-medium text-slate-600">Servers they can see (and the websites on them)</div>
                {!servers?.length ? <p className="text-sm text-slate-500">No servers exist yet. Add a server first.</p> : (
                  <div className="max-h-40 space-y-1 overflow-y-auto rounded-md border border-slate-200 p-2">
                    {servers.map(sv => (
                      <label key={sv.id} className="flex items-center gap-2 text-sm">
                        <input type="checkbox" checked={picked.has(sv.id)} onChange={() => toggleServer(sv.id)} /> {sv.name} <span className="text-xs text-slate-400">{sv.host}</span>
                      </label>
                    ))}
                  </div>
                )}
                {picked.size === 0 && <p className="mt-1 text-xs text-amber-700">With no server selected this user sees nothing.</p>}
              </div>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.can_add_websites} onChange={e => set('can_add_websites', e.target.checked)} /> Can add / edit / delete websites on those servers</label>
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!f.can_add_servers} onChange={e => set('can_add_servers', e.target.checked)} /> Can add new servers (and manage the ones they add)</label>
            </div>
          )}
        </div>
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

  async function resetPassword(u: User) {
    const pw = prompt(`New password for "${u.username}" (min 8 characters).\nThey will use it at their next sign-in:`)
    if (!pw) return
    try { await post(`/auth/users/${u.id}/reset_password/`, { new_password: pw }); setErr(''); alert(`Password reset for ${u.username}.`) }
    catch (e) { setErr(e instanceof Error ? e.message : 'Reset failed') }
  }

  return (
    <>
      <PageHeader title="Users" subtitle="Manage accounts, and choose which servers each person can see and what they may add"
        actions={<Button variant="primary" onClick={() => setEditing({ role: 'VIEWER', is_active: true, can_access_credentials: false, can_add_websites: false, can_add_servers: false, allowed_servers: [] })}><Plus size={15} /> Add user</Button>} />
      <ErrorMsg>{error || err}</ErrorMsg>
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading && !data ? <Spinner /> : !data?.results.length ? <Empty>No users.</Empty> : (
          <Table head={['User', 'Role', 'Access', 'Department', 'Vault', 'Active', '']}>
            {data.results.map(u => (
              <tr key={u.id}>
                <td className="px-3 py-2"><div className="font-medium">{u.username}</div><div className="text-xs text-slate-500">{u.email}</div></td>
                <td className="px-3 py-2">{u.role_display}</td>
                <td className="px-3 py-2 text-xs">{u.has_full_access ? 'Everything' : (
                  <>{u.allowed_servers.length} server{u.allowed_servers.length === 1 ? '' : 's'}
                    {(u.can_add_websites || u.can_add_servers) && <div className="text-slate-500">can add: {[u.can_add_websites && 'websites', u.can_add_servers && 'servers'].filter(Boolean).join(', ')}</div>}</>
                )}</td>
                <td className="px-3 py-2">{u.department || '—'}</td>
                <td className="px-3 py-2">{u.has_credential_access ? 'Yes' : 'No'}</td>
                <td className="px-3 py-2">{u.is_active ? 'Yes' : <span className="text-red-600">No</span>}</td>
                <td className="px-3 py-2"><div className="flex justify-end gap-1">
                  <Button variant="ghost" title="Reset password" onClick={() => resetPassword(u)}><KeyRound size={15} /></Button>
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
