import { useState } from 'react'
import { get } from '../api'
import { Empty, ErrorMsg, Input, PageHeader, Pager, Spinner, Table, fmtDate } from '../components/ui'
import { useDebounced, useFetch } from '../hooks'
import type { ActivityLog, Page } from '../types'

export default function ActivityPage() {
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const q = useDebounced(search)
  const { data, loading, error } = useFetch(() => get<Page<ActivityLog>>(`/auth/activity-logs/?page=${page}&search=${encodeURIComponent(q)}`), [q, page])
  return (
    <>
      <PageHeader title="Activity Log" subtitle="Audit trail of changes and sign-ins" />
      <Input className="mb-4 max-w-xs" placeholder="Search action, user, details…" value={search} onChange={e => { setSearch(e.target.value); setPage(1) }} />
      <ErrorMsg>{error}</ErrorMsg>
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading && !data ? <Spinner /> : !data?.results.length ? <Empty>No activity recorded.</Empty> : (
          <Table head={['When', 'User', 'Action', 'Resource', 'Details', 'IP']}>
            {data.results.map(l => (
              <tr key={l.id}>
                <td className="px-3 py-2 whitespace-nowrap text-xs">{fmtDate(l.created_at)}</td>
                <td className="px-3 py-2">{l.username}</td>
                <td className="px-3 py-2"><code className="text-xs">{l.action}</code></td>
                <td className="px-3 py-2 text-xs">{l.resource_type}{l.resource_id && ` #${l.resource_id}`}</td>
                <td className="px-3 py-2 text-xs text-slate-600">{l.details}</td>
                <td className="px-3 py-2 text-xs">{l.ip_address ?? '—'}</td>
              </tr>
            ))}
          </Table>
        )}
      </div>
      {data && <Pager count={data.count} page={page} onPage={setPage} />}
    </>
  )
}
