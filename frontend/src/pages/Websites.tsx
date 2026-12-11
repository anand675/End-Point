import { Pencil, Play, Plus, Trash2, History, ListPlus } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { del, get, patch, post, put } from '../api'
import { useAuth } from '../auth'
import BulkAdd from '../components/BulkAdd'
import { Button, ErrorMsg, Field, Input, Modal, Pager, PageHeader, Select, Spinner, StatusBadge, Table, Textarea, Empty, fmtDate } from '../components/ui'
import { useDebounced, useFetch } from '../hooks'
import { STATUS_LABEL, STATUSES, type HistoryItem, type Page, type ServerOption, type Status, type Website } from '../types'

type Form = Partial<Website>
const blank: Form = {
  application_name: '', website_url: '', endpoint_url: '', health_check_url: '', environment: 'PRODUCTION',
  application_type: 'Web Application', application_port: null,
  server: null, notes: '', monitoring_enabled: true, check_interval_minutes: null,
}

/** Add https:// when the user types a bare domain like "example.com". */
const fixUrl = (u?: string) => {
  const t = (u ?? '').trim()
  return t && !/^https?:\/\//i.test(t) ? `https://${t}` : t
}

function WebsiteForm({ initial, onDone, onClose }: { initial: Form; onDone: () => void; onClose: () => void }) {
  const [f, setF] = useState<Form>(initial)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [more, setMore] = useState(!!initial.id)
  const servers = useFetch(() => get<ServerOption[]>('/endpoints/servers/options/'))
  const { user: me } = useAuth()
  const owners = useFetch(() => me?.has_full_access ? get<{ id: number; username: string }[]>('/auth/users/options/') : Promise.resolve([]), [me?.id])
  const set = <K extends keyof Form>(k: K, v: Form[K]) => setF(p => ({ ...p, [k]: v }))
  const editing = !!f.id

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true); setErr('')
    const body: Form = {
      ...f,
      website_url: fixUrl(f.website_url),
      endpoint_url: fixUrl(f.endpoint_url),
      health_check_url: fixUrl(f.health_check_url),
      server: f.server || null,
    }
    try {
      await (editing ? put(`/endpoints/websites/${f.id}/`, body) : post('/endpoints/websites/', body))
      onDone()
    } catch (e2) { setErr(e2 instanceof Error ? e2.message : 'Save failed') } finally { setBusy(false) }
  }

  return (
    <Modal title={editing ? `Edit ${initial.application_name}` : 'Add website'} onClose={onClose} wide>
      <form onSubmit={submit} className="space-y-4">
        <ErrorMsg>{err}</ErrorMsg>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Application name *">
            <Input autoFocus required placeholder="e.g. Company Website" value={f.application_name ?? ''} onChange={e => set('application_name', e.target.value)} />
          </Field>
          <Field label="Website URL *" hint="https:// is added automatically">
            <Input required placeholder="example.com" value={f.website_url ?? ''} onChange={e => set('website_url', e.target.value)} />
          </Field>
          <Field label="Server" hint={servers.data?.length === 0 ? 'No servers yet. Add one on the Servers page first.' : 'Which server does this application run on?'}>
            <Select value={f.server ?? ''} onChange={e => set('server', e.target.value ? Number(e.target.value) : null)}>
              <option value="">- None -</option>
              {servers.data?.map(s => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.host}){s.last_test_ok === true ? ' - connected' : s.last_test_ok === false ? ' - connection failed' : ' - not tested'}
                </option>
              ))}
            </Select>
          </Field>
          {me?.has_full_access && (
            <Field label="Alert owner" hint="Gets this application's down/up popup and voice, along with admins">
              <Select value={f.created_by ?? ''} onChange={e => set('created_by', e.target.value ? Number(e.target.value) : null)}>
                <option value="">Me (default)</option>
                {owners.data?.map(u => <option key={u.id} value={u.id}>{u.username}</option>)}
              </Select>
            </Field>
          )}
          <Field label="Environment">
            <Select value={f.environment} onChange={e => set('environment', e.target.value as Website['environment'])}>
              <option value="PRODUCTION">Production</option><option value="TESTING">Testing</option><option value="DEVELOPMENT">Development</option>
            </Select>
          </Field>
        </div>

        <button type="button" onClick={() => setMore(m => !m)} className="text-sm font-medium text-indigo-600 hover:underline">
          {more ? 'Hide' : 'Show'} optional details
        </button>

        {more && (
          <>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Endpoint URL" hint="Leave blank to check the website URL">
                <Input placeholder="https://" value={f.endpoint_url ?? ''} onChange={e => set('endpoint_url', e.target.value)} />
              </Field>
              <Field label="Health check URL" hint="Optional; used instead of the endpoint">
                <Input value={f.health_check_url ?? ''} onChange={e => set('health_check_url', e.target.value)} />
              </Field>
              <Field label="Application type"><Input value={f.application_type ?? ''} onChange={e => set('application_type', e.target.value)} /></Field>
              <Field label="Application port"><Input type="number" min={1} max={65535} value={f.application_port ?? ''} onChange={e => set('application_port', e.target.value ? Number(e.target.value) : null)} /></Field>
              <Field label="Check interval (minutes)" hint="Leave empty to use the default from Monitoring Settings"><Input type="number" min={1} placeholder="Default" value={f.check_interval_minutes ?? ''} onChange={e => set('check_interval_minutes', e.target.value ? Number(e.target.value) : null)} /></Field>
              <label className="flex items-center gap-2 self-end pb-2 text-sm">
                <input type="checkbox" checked={!!f.monitoring_enabled} onChange={e => set('monitoring_enabled', e.target.checked)} /> Automatic monitoring enabled
              </label>
            </div>
            <Field label="Notes"><Textarea value={f.notes ?? ''} onChange={e => set('notes', e.target.value)} /></Field>
          </>
        )}

        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button type="submit" variant="primary" disabled={busy}>{busy ? 'Saving...' : 'Save'}</Button>
        </div>
      </form>
    </Modal>
  )
}

function StatusDialog({ site, onDone, onClose }: { site: Website; onDone: () => void; onClose: () => void }) {
  const [status, setStatus] = useState<Status>(site.current_status)
  const [notes, setNotes] = useState('')
  const [err, setErr] = useState('')
  async function submit(e: FormEvent) {
    e.preventDefault()
    try { await post(`/endpoints/websites/${site.id}/update_status/`, { status, notes }); onDone() }
    catch (x) { setErr(x instanceof Error ? x.message : 'Failed') }
  }
  return (
    <Modal title={`Update status - ${site.application_name}`} onClose={onClose}>
      <form onSubmit={submit} className="space-y-4">
        <ErrorMsg>{err}</ErrorMsg>
        <Field label="Status"><Select value={status} onChange={e => setStatus(e.target.value as Status)}>{STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}</Select></Field>
        <Field label="Notes / reason"><Textarea value={notes} onChange={e => setNotes(e.target.value)} /></Field>
        <div className="flex justify-end gap-2"><Button onClick={onClose}>Cancel</Button><Button type="submit" variant="primary">Update</Button></div>
      </form>
    </Modal>
  )
}

function HistoryDialog({ site, onClose }: { site: Website; onClose: () => void }) {
  const { data, loading, error } = useFetch(() => get<HistoryItem[]>(`/endpoints/websites/${site.id}/history/`), [site.id])
  return (
    <Modal title={`History - ${site.application_name}`} onClose={onClose} wide>
      {loading ? <Spinner /> : error ? <ErrorMsg>{error}</ErrorMsg> : !data?.length ? <Empty>No history yet.</Empty> : (
        <Table head={['When', 'Status', 'HTTP', 'ms', 'Source', 'By', 'Notes']}>
          {data.map(h => (
            <tr key={h.id}>
              <td className="px-3 py-2 whitespace-nowrap">{fmtDate(h.checked_at)}</td>
              <td className="px-3 py-2"><StatusBadge status={h.status} /></td>
              <td className="px-3 py-2">{h.http_status_code ?? '-'}</td>
              <td className="px-3 py-2">{h.response_time_ms ?? '-'}</td>
              <td className="px-3 py-2">{h.source_display}</td>
              <td className="px-3 py-2">{h.checked_by_username}</td>
              <td className="px-3 py-2 text-slate-500">{h.notes || h.error_message}</td>
            </tr>
          ))}
        </Table>
      )}
    </Modal>
  )
}

function DeleteDialog({ count, request, onClose, onDeleted }: {
  count: number; request: () => Promise<{ deleted: number }>; onClose: () => void; onDeleted: (n: number) => void
}) {
  const needsTyping = count >= 5
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  async function go() {
    setBusy(true); setErr('')
    try { onDeleted((await request()).deleted) } catch (e) { setErr(e instanceof Error ? e.message : 'Delete failed'); setBusy(false) }
  }
  return (
    <Modal title={`Delete ${count} website${count === 1 ? '' : 's'}?`} onClose={onClose}>
      <div className="space-y-4 text-sm">
        <ErrorMsg>{err}</ErrorMsg>
        <p>This permanently deletes the selected websites <b>and all their check history and daily records</b>. It cannot be undone.</p>
        {needsTyping && (
          <Field label="Type DELETE to confirm"><Input autoFocus value={text} onChange={e => setText(e.target.value)} /></Field>
        )}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>Cancel</Button>
          <Button variant="danger" disabled={busy || (needsTyping && text !== 'DELETE')} onClick={go}>{busy ? 'Deleting...' : `Delete ${count}`}</Button>
        </div>
      </div>
    </Modal>
  )
}

export default function WebsitesPage() {
  const { user } = useAuth()
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [env, setEnv] = useState('')
  const [page, setPage] = useState(1)
  const q = useDebounced(search)
  const { data, loading, error, reload } = useFetch(() => {
    const p = new URLSearchParams({ page: String(page) })
    if (q) p.set('search', q)
    if (status) p.set('current_status', status)
    if (env) p.set('environment', env)
    return get<Page<Website>>(`/endpoints/websites/?${p}`)
  }, [q, status, env, page], 30000)

  const [editing, setEditing] = useState<Form | null>(null)
  const [bulk, setBulk] = useState(false)
  const [selected, setSelected] = useState<Set<number>>(new Set())
  const [allMatching, setAllMatching] = useState(false)
  const [delOpen, setDelOpen] = useState(false)
  const clearSel = () => { setSelected(new Set()); setAllMatching(false) }
  const ownerList = useFetch(() => user?.has_full_access ? get<{ id: number; username: string }[]>('/auth/users/options/') : Promise.resolve([]), [user?.id])
  async function assignOwner(owner: number | null) {
    try {
      const body = allMatching ? { all: true, owner } : { ids: [...selected], owner }
      const qs = allMatching ? `?${new URLSearchParams({ ...(q ? { search: q } : {}), ...(status ? { current_status: status } : {}), ...(env ? { environment: env } : {}) })}` : ''
      const r = await post<{ updated: number }>(`/endpoints/websites/set_owner/${qs}`, body)
      setNotice(`Alert owner updated for ${r.updated} website(s).`); clearSel(); reload()
    } catch (e) { setNotice(e instanceof Error ? e.message : 'Could not set owner') }
  }
  const [statusSite, setStatusSite] = useState<Website | null>(null)
  const [historySite, setHistorySite] = useState<Website | null>(null)
  const [checking, setChecking] = useState<number | null>(null)
  const [notice, setNotice] = useState('')

  async function checkNow(w: Website) {
    setChecking(w.id)
    try { await post(`/endpoints/websites/${w.id}/check_now/`); reload() }
    catch (e) { setNotice(e instanceof Error ? e.message : 'Check failed') } finally { setChecking(null) }
  }
  async function remove(w: Website) {
    if (!confirm(`Delete "${w.application_name}" and all its history? This cannot be undone.`)) return
    try { await del(`/endpoints/websites/${w.id}/`); reload() } catch (e) { setNotice(e instanceof Error ? e.message : 'Delete failed') }
  }
  const filterQs = () => {
    const p = new URLSearchParams()
    if (q) p.set('search', q)
    if (status) p.set('current_status', status)
    if (env) p.set('environment', env)
    return p.toString()
  }
  const pageIds = data?.results.map(w => w.id) ?? []
  const allOnPage = pageIds.length > 0 && pageIds.every(id => selected.has(id))
  const selCount = allMatching ? (data?.count ?? 0) : selected.size
  function togglePage() {
    setAllMatching(false)
    setSelected(prev => {
      const n = new Set(prev)
      if (allOnPage) pageIds.forEach(id => n.delete(id)); else pageIds.forEach(id => n.add(id))
      return n
    })
  }
  function toggleOne(id: number) {
    setAllMatching(false)
    setSelected(prev => { const n = new Set(prev); if (n.has(id)) n.delete(id); else n.add(id); return n })
  }
  async function afterDelete(count: number) {
    setNotice(`Deleted ${count} website${count === 1 ? '' : 's'}.`)
    clearSel(); setDelOpen(false); setPage(1); reload()
  }

  async function toggleMonitoring(w: Website) {
    try { await patch(`/endpoints/websites/${w.id}/`, { monitoring_enabled: !w.monitoring_enabled }); reload() } catch (e) { setNotice(e instanceof Error ? e.message : 'Failed') }
  }

  return (
    <>
      <PageHeader
        title="Websites" subtitle="All registered applications and endpoints"
        actions={user?.can_manage_websites && <>
          <Button onClick={() => setBulk(true)}><ListPlus size={15} /> Bulk add</Button>
          <Button variant="primary" onClick={() => setEditing(blank)}><Plus size={15} /> Add website</Button>
        </>}
      />
      <div className="mb-4 flex flex-wrap gap-3">
        <Input className="max-w-xs" placeholder="Search name, URL, server..." value={search} onChange={e => { setSearch(e.target.value); setPage(1); clearSel() }} />
        <Select className="max-w-44" value={status} onChange={e => { setStatus(e.target.value); setPage(1); clearSel() }}>
          <option value="">All statuses</option>{STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
        </Select>
        <Select className="max-w-44" value={env} onChange={e => { setEnv(e.target.value); setPage(1); clearSel() }}>
          <option value="">All environments</option><option value="PRODUCTION">Production</option><option value="TESTING">Testing</option><option value="DEVELOPMENT">Development</option>
        </Select>
      </div>
      <ErrorMsg>{error}</ErrorMsg>
      {notice && <div className="mb-3 rounded-md bg-indigo-50 px-3 py-2 text-sm text-indigo-800">{notice}</div>}
      {user?.can_manage_websites && selCount > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-3 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-sm">
          <span className="font-medium text-indigo-900">
            {allMatching ? `All ${selCount} matching websites selected` : `${selCount} selected`}
          </span>
          {!allMatching && allOnPage && data && data.count > pageIds.length && (
            <button type="button" className="text-indigo-700 underline" onClick={() => setAllMatching(true)}>Select all {data.count} matching websites</button>
          )}
          <button type="button" className="text-slate-600 underline" onClick={clearSel}>Clear selection</button>
          {user?.has_full_access && (
            <select aria-label="Set alert owner" className="ml-auto rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm" value="" onChange={e => { if (e.target.value) void assignOwner(e.target.value === 'none' ? null : Number(e.target.value)) }}>
              <option value="">Set alert owner…</option>
              <option value="none">No owner</option>
              {ownerList.data?.map(u => <option key={u.id} value={u.id}>{u.username}</option>)}
            </select>
          )}
          <Button variant="danger" className={user?.has_full_access ? '' : 'ml-auto'} onClick={() => setDelOpen(true)}><Trash2 size={15} /> Delete {selCount}</Button>
        </div>
      )}
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading && !data ? <Spinner /> : !data?.results.length ? <Empty>No websites found.</Empty> : (
          <Table head={[user?.can_manage_websites ? <input key="all" type="checkbox" aria-label="Select all on this page" checked={allOnPage} onChange={togglePage} /> : '', '#', 'Application', 'Env', 'Owner', 'Status', 'HTTP / ms', 'SSL', 'Last checked', 'Monitor', '']}>
            {data.results.map(w => (
              <tr key={w.id} className={selected.has(w.id) || allMatching ? 'bg-indigo-50' : 'hover:bg-slate-50'}>
                <td className="px-3 py-2">
                  {user?.can_manage_websites && <input type="checkbox" aria-label={`Select ${w.application_name}`} checked={allMatching || selected.has(w.id)} onChange={() => toggleOne(w.id)} />}
                </td>
                <td className="px-3 py-2 text-slate-400">{w.serial_number}</td>
                <td className="px-3 py-2">
                  <div className="font-medium">{w.application_name}</div>
                  {w.server_label && <div className="text-xs text-slate-500">Server: {w.server_label}</div>}
                  <a className="text-xs text-indigo-600 hover:underline" href={w.website_url} target="_blank" rel="noreferrer noopener">{w.endpoint_url}</a>
                </td>
                <td className="px-3 py-2 text-xs">{w.environment_display}</td>
                <td className="px-3 py-2 text-xs text-slate-600">{w.created_by_username || <span className="text-slate-400">—</span>}</td>
                <td className="px-3 py-2">
                  <StatusBadge status={w.current_status} />
                  {w.last_error_message && <div className="mt-1 max-w-56 truncate text-xs text-red-600" title={w.last_error_message}>{w.last_error_message}</div>}
                </td>
                <td className="px-3 py-2 text-xs">{w.last_response_code ?? '-'} / {w.last_response_time_ms ?? '-'}</td>
                <td className={`px-3 py-2 text-xs ${w.ssl_days_remaining !== null && w.ssl_days_remaining < 14 ? 'font-medium text-red-600' : ''}`}>{w.ssl_days_remaining === null ? '-' : `${w.ssl_days_remaining}d`}</td>
                <td className="px-3 py-2 text-xs whitespace-nowrap">{fmtDate(w.last_checked_at)}</td>
                <td className="px-3 py-2">
                  <input type="checkbox" aria-label={`Monitoring for ${w.application_name}`} checked={w.monitoring_enabled} disabled={!user?.can_manage_websites} onChange={() => toggleMonitoring(w)} />
                </td>
                <td className="px-3 py-2">
                  <div className="flex justify-end gap-1">
                    {user?.can_update_status && <Button variant="ghost" title="Check now" disabled={checking === w.id} onClick={() => checkNow(w)}><Play size={15} /></Button>}
                    {user?.can_update_status && <Button variant="ghost" title="Update status" onClick={() => setStatusSite(w)}>Status</Button>}
                    <Button variant="ghost" title="History" onClick={() => setHistorySite(w)}><History size={15} /></Button>
                    {user?.can_manage_websites && <Button variant="ghost" title="Edit" onClick={() => setEditing(w)}><Pencil size={15} /></Button>}
                    {user?.can_manage_websites && <Button variant="ghost" title="Delete" onClick={() => remove(w)}><Trash2 size={15} className="text-red-600" /></Button>}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
      </div>
      {data && <Pager count={data.count} page={page} onPage={setPage} />}

      {delOpen && <DeleteDialog count={selCount} onClose={() => setDelOpen(false)} onDeleted={afterDelete}
        request={() => allMatching
          ? post<{ deleted: number }>(`/endpoints/websites/bulk_delete/?${filterQs()}`, { all: true })
          : post<{ deleted: number }>('/endpoints/websites/bulk_delete/', { ids: [...selected] })} />}
      {bulk && <BulkAdd onClose={() => setBulk(false)} onDone={reload} />}
      {editing && <WebsiteForm initial={editing} onClose={() => setEditing(null)} onDone={() => { setEditing(null); reload() }} />}
      {statusSite && <StatusDialog site={statusSite} onClose={() => setStatusSite(null)} onDone={() => { setStatusSite(null); reload() }} />}
      {historySite && <HistoryDialog site={historySite} onClose={() => setHistorySite(null)} />}
    </>
  )
}
