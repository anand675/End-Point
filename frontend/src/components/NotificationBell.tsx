import { Bell, CheckCheck, CircleAlert, CircleCheck } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { get, post } from '../api'
import { fmtDate } from './ui'

interface Note { id: number; website: number | null; kind: 'DOWN' | 'RECOVERED'; title: string; message: string; is_read: boolean; created_at: string }
interface Feed { unread: number; results: Note[] }

const POLL_MS = 15000

export default function NotificationBell() {
  const [feed, setFeed] = useState<Feed>({ unread: 0, results: [] })
  const [open, setOpen] = useState(false)
  const seen = useRef<Set<number> | null>(null)  // ids already shown, so a desktop popup fires once per alert
  const boxRef = useRef<HTMLDivElement>(null)

  const load = useCallback(async () => {
    try {
      const f = await get<Feed>('/endpoints/notifications/')
      setFeed(f)
      const ids = new Set(f.results.map(n => n.id))
      if (seen.current === null) { seen.current = ids; return }   // first load: do not replay old alerts
      for (const n of f.results) {
        if (!seen.current.has(n.id) && !n.is_read && 'Notification' in window && Notification.permission === 'granted') {
          new Notification(n.title, { body: n.message, tag: `ep-${n.id}` })
        }
      }
      seen.current = ids
    } catch { /* offline or signed out: try again on the next tick */ }
  }, [])

  useEffect(() => {
    load()
    const t = setInterval(load, POLL_MS)
    return () => clearInterval(t)
  }, [load])

  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => { if (!boxRef.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])

  async function markAll() { await post('/endpoints/notifications/mark_read/', { all: true }); load() }
  async function enableDesktop() { if ('Notification' in window) { await Notification.requestPermission(); setOpen(o => o) } }

  const canAsk = 'Notification' in window && Notification.permission === 'default'

  return (
    <div ref={boxRef} className="relative">
      <button aria-label="Notifications" onClick={() => setOpen(o => !o)} className="relative rounded-md p-2 text-slate-300 hover:bg-slate-800 hover:text-white lg:text-slate-300">
        <Bell size={18} />
        {feed.unread > 0 && <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-red-500 px-1 text-center text-[10px] font-bold leading-4 text-white">{feed.unread > 99 ? '99+' : feed.unread}</span>}
      </button>
      {open && (
        <div className="fixed left-4 top-16 z-50 w-96 max-w-[calc(100vw-2rem)] rounded-xl border border-slate-200 bg-white text-slate-800 shadow-xl lg:left-[17rem] lg:top-4">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <span className="text-sm font-semibold">Alerts</span>
            {feed.unread > 0 && <button onClick={markAll} className="flex items-center gap-1 text-xs text-indigo-600"><CheckCheck size={14} /> Mark all read</button>}
          </div>
          {canAsk && <button onClick={enableDesktop} className="w-full border-b border-slate-100 bg-indigo-50 px-4 py-2 text-left text-xs text-indigo-700">Turn on desktop pop-ups so you are alerted even in another tab</button>}
          <ul className="max-h-96 divide-y divide-slate-100 overflow-y-auto">
            {feed.results.length === 0 && <li className="px-4 py-8 text-center text-sm text-slate-500">No alerts yet. You will be told here the moment a website goes down.</li>}
            {feed.results.map(n => (
              <li key={n.id} className={`flex gap-3 px-4 py-3 ${n.is_read ? '' : 'bg-red-50/40'}`}>
                {n.kind === 'DOWN' ? <CircleAlert size={18} className="mt-0.5 shrink-0 text-red-500" /> : <CircleCheck size={18} className="mt-0.5 shrink-0 text-emerald-500" />}
                <div className="min-w-0">
                  <div className="text-sm font-medium">{n.title}</div>
                  <div className="break-words text-xs text-slate-600">{n.message}</div>
                  <div className="mt-0.5 text-xs text-slate-400">{fmtDate(n.created_at)}</div>
                </div>
              </li>
            ))}
          </ul>
          <Link to="/websites" onClick={() => setOpen(false)} className="block border-t border-slate-100 px-4 py-2 text-center text-xs text-indigo-600">Open websites</Link>
        </div>
      )}
    </div>
  )
}
