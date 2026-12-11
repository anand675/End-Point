import { useState } from 'react'
import { Link } from 'react-router-dom'
import { get } from '../api'
import { Empty, ErrorMsg, Input, PageHeader, Pager, Select, Spinner, StatusBadge, Table, fmtDate } from '../components/ui'
import { useDebounced, useFetch } from '../hooks'
import { STATUS_LABEL, STATUSES, type HistoryItem, type Page } from '../types'

export default function ChecksPage() {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [source, setSource] = useState('')
  const [page, setPage] = useState(1)
  const q = useDebounced(search)

  const { data, loading, error } = useFetch(() => {
    const p = new URLSearchParams({ page: String(page) })
    if (q) p.set('search', q)
    if (status) p.set('status', status)
    if (source) p.set('check_source', source)
    return get<Page<HistoryItem>>(`/endpoints/history/?${p}`)
  }, [q, status, source, page], 30000)

  const reset = (fn: () => void) => { fn(); setPage(1) }

  return (
    <>
      <PageHeader
        title="All checks" subtitle="Every monitoring check, newest first"
        actions={<Link className="text-sm text-indigo-600 hover:underline" to="/">Back to dashboard</Link>}
      />
      <div className="mb-4 flex flex-wrap gap-3">
        <Input className="max-w-xs" placeholder="Search application or notes..." value={search} onChange={e => reset(() => setSearch(e.target.value))} />
        <Select className="max-w-44" value={status} onChange={e => reset(() => setStatus(e.target.value))}>
          <option value="">All statuses</option>
          {STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
        </Select>
        <Select className="max-w-52" value={source} onChange={e => reset(() => setSource(e.target.value))}>
          <option value="">All sources</option>
          <option value="AUTO">Automatic monitor</option>
          <option value="MANUAL">Manual check</option>
          <option value="STATUS_UPDATE">Manual status update</option>
          <option value="CHECKLIST">Daily checklist</option>
          <option value="EXCEL_IMPORT">Excel import</option>
        </Select>
      </div>
      <ErrorMsg>{error}</ErrorMsg>
      <div className="rounded-xl border border-slate-200 bg-white shadow-sm">
        {loading && !data ? <Spinner /> : !data?.results.length ? <Empty>No checks match.</Empty> : (
          <Table head={['When', 'Application', 'Status', 'HTTP', 'ms', 'Source', 'By', 'Details']}>
            {data.results.map(h => (
              <tr key={h.id} className="hover:bg-slate-50">
                <td className="px-3 py-2 whitespace-nowrap text-xs">{fmtDate(h.checked_at)}</td>
                <td className="px-3 py-2 font-medium">{h.application_name}</td>
                <td className="px-3 py-2"><StatusBadge status={h.status} /></td>
                <td className="px-3 py-2">{h.http_status_code ?? '-'}</td>
                <td className="px-3 py-2">{h.response_time_ms ?? '-'}</td>
                <td className="px-3 py-2 text-xs">{h.source_display}</td>
                <td className="px-3 py-2 text-xs">{h.checked_by_username}</td>
                <td className="px-3 py-2 max-w-72 truncate text-xs text-slate-500" title={h.error_message || h.notes}>{h.error_message || h.notes || '-'}</td>
              </tr>
            ))}
          </Table>
        )}
      </div>
      {data && <Pager count={data.count} page={page} onPage={setPage} />}
    </>
  )
}
