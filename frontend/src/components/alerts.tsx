import { Bell, CheckCheck, CircleAlert, CircleCheck, Volume2, VolumeX, X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { get, post } from '../api'
import { fmtDate } from './ui'

export interface Note { id: number; website: number | null; kind: 'DOWN' | 'RECOVERED'; title: string; message: string; is_read: boolean; created_at: string }
interface Feed { unread: number; results: Note[] }
interface Toast { id: number; kind: Note['kind']; title: string; message: string }

interface Ctx {
  feed: Feed
  soundOn: boolean
  setSoundOn: (v: boolean) => void
  markAll: () => Promise<void>
  test: () => void
  /** increases each time a new alert arrives, so pages can refresh their data */
  version: number
}
const AlertsCtx = createContext<Ctx | null>(null)
export const useAlerts = () => { const c = useContext(AlertsCtx); if (!c) throw new Error('AlertsProvider missing'); return c }

const POLL_MS = 10000
const SOUND_KEY = 'ep_alert_sound'

// ---- sound + voice (browser built-ins; browsers only allow them after the first click on the page) ----
let audio: AudioContext | null = null
function ctx() {
  if (!audio) { const A = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext; if (A) audio = new A() }
  if (audio?.state === 'suspended') void audio.resume()
  return audio
}
function beeps(kind: Note['kind']) {
  const a = ctx(); if (!a) return
  const seq = kind === 'DOWN' ? [880, 660, 880, 660] : [523, 659, 784]      // urgent alarm vs. friendly rising chime
  seq.forEach((f, i) => {
    const o = a.createOscillator(); const g = a.createGain()
    o.type = kind === 'DOWN' ? 'square' : 'sine'; o.frequency.value = f
    const t = a.currentTime + i * 0.22
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.2)
    o.connect(g).connect(a.destination); o.start(t); o.stop(t + 0.21)
  })
}
const spokenName = (n: string) => n.replace(/[-_.]+/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/\s+/g, ' ').trim()
function speak(text: string) {
  if (!('speechSynthesis' in window)) return
  const u = new SpeechSynthesisUtterance(text)
  u.rate = 0.95; u.lang = 'en-US'
  const voices = window.speechSynthesis.getVoices()
  const v = voices.find(x => /natural|neural|online/i.test(x.name) && x.lang.startsWith('en')) ?? voices.find(x => x.lang.startsWith('en'))
  if (v) u.voice = v
  window.speechSynthesis.speak(u)
}
function announce(n: Pick<Note, 'kind' | 'title'>, name: string) {
  beeps(n.kind)
  const who = spokenName(name)
  setTimeout(() => speak(n.kind === 'DOWN' ? `Attention. ${who} is down.` : `${who} is back up.`), 900)
}
const nameOf = (title: string) => title.replace(/ is (DOWN|back UP)$/, '')

export function AlertsProvider({ children }: { children: ReactNode }) {
  const [feed, setFeed] = useState<Feed>({ unread: 0, results: [] })
  const [toasts, setToasts] = useState<Toast[]>([])
  const [version, setVersion] = useState(0)
  const [soundOn, setSoundState] = useState(() => localStorage.getItem(SOUND_KEY) !== '0')
  const seen = useRef<Set<number> | null>(null)
  const soundRef = useRef(soundOn)
  soundRef.current = soundOn

  const setSoundOn = useCallback((v: boolean) => {
    localStorage.setItem(SOUND_KEY, v ? '1' : '0'); setSoundState(v)
    if (v) { ctx(); speak('Sound and voice alerts are on.') } else window.speechSynthesis?.cancel()
  }, [])

  // browsers keep audio locked until the user interacts with the page: unlock on the first click/key press
  useEffect(() => {
    const unlock = () => { ctx(); window.speechSynthesis?.getVoices() }
    window.addEventListener('pointerdown', unlock, { once: true }); window.addEventListener('keydown', unlock, { once: true })
    return () => { window.removeEventListener('pointerdown', unlock); window.removeEventListener('keydown', unlock) }
  }, [])

  const load = useCallback(async () => {
    try {
      const f = await get<Feed>('/endpoints/notifications/')
      setFeed(f)
      const ids = new Set(f.results.map(n => n.id))
      if (seen.current === null) { seen.current = ids; return }       // first load: don't replay old alerts
      const fresh = f.results.filter(n => !seen.current!.has(n.id) && !n.is_read).reverse()
      seen.current = ids
      if (!fresh.length) return
      setVersion(v => v + 1)
      setToasts(t => [...t, ...fresh.map(n => ({ id: n.id, kind: n.kind, title: n.title, message: n.message }))].slice(-5))
      if ('Notification' in window && Notification.permission === 'granted') {
        fresh.forEach(n => new Notification(n.title, { body: n.message, tag: `ep-${n.id}` }))
      }
      if (soundRef.current) {
        if (fresh.length > 3) { beeps('DOWN'); setTimeout(() => speak(`${fresh.length} website alerts. Please check the dashboard.`), 900) }
        else fresh.forEach((n, i) => setTimeout(() => announce(n, nameOf(n.title)), i * 3500))
      }
    } catch { /* offline or signed out: try again next tick */ }
  }, [])

  useEffect(() => {
    load()
    const t = setInterval(load, POLL_MS)
    return () => clearInterval(t)
  }, [load])

  const markAll = useCallback(async () => { await post('/endpoints/notifications/mark_read/', { all: true }); await load() }, [load])
  const test = useCallback(() => { announce({ kind: 'DOWN', title: 'Cafe App is DOWN' }, 'Cafe App'); setTimeout(() => announce({ kind: 'RECOVERED', title: 'Cafe App is back UP' }, 'Cafe App'), 4500) }, [])
  const value = useMemo(() => ({ feed, soundOn, setSoundOn, markAll, test, version }), [feed, soundOn, setSoundOn, markAll, test, version])

  // toasts disappear on their own: recoveries quickly, outages stay longer
  useEffect(() => {
    if (!toasts.length) return
    const timers = toasts.map(t => setTimeout(() => setToasts(x => x.filter(y => y.id !== t.id)), t.kind === 'DOWN' ? 30000 : 12000))
    return () => timers.forEach(clearTimeout)
  }, [toasts])

  return (
    <AlertsCtx.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed right-4 top-4 z-[60] flex w-96 max-w-[calc(100vw-2rem)] flex-col gap-2" aria-live="assertive">
        {toasts.map(t => (
          <div key={t.id} role="alert" className={`pointer-events-auto flex gap-3 rounded-xl border p-4 shadow-lg ${t.kind === 'DOWN' ? 'border-red-200 bg-red-50' : 'border-emerald-200 bg-emerald-50'}`}>
            {t.kind === 'DOWN' ? <CircleAlert className="mt-0.5 shrink-0 text-red-600" /> : <CircleCheck className="mt-0.5 shrink-0 text-emerald-600" />}
            <div className="min-w-0 flex-1">
              <div className={`text-sm font-semibold ${t.kind === 'DOWN' ? 'text-red-800' : 'text-emerald-800'}`}>{t.title}</div>
              <div className="break-words text-xs text-slate-700">{t.message}</div>
            </div>
            <button aria-label="Dismiss" onClick={() => setToasts(x => x.filter(y => y.id !== t.id))} className="self-start text-slate-400 hover:text-slate-700"><X size={16} /></button>
          </div>
        ))}
      </div>
    </AlertsCtx.Provider>
  )
}

export function NotificationBell() {
  const { feed, soundOn, setSoundOn, markAll, test } = useAlerts()
  const [open, setOpen] = useState(false)
  const [perm, setPerm] = useState<NotificationPermission | 'none'>('Notification' in window ? Notification.permission : 'none')
  const boxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!open) return
    const close = (e: MouseEvent) => { if (!boxRef.current?.contains(e.target as Node)) setOpen(false) }
    document.addEventListener('mousedown', close)
    return () => document.removeEventListener('mousedown', close)
  }, [open])

  return (
    <div ref={boxRef} className="relative">
      <button aria-label="Notifications" onClick={() => setOpen(o => !o)} className="relative rounded-md p-2 text-slate-300 hover:bg-slate-800 hover:text-white">
        <Bell size={18} />
        {feed.unread > 0 && <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-red-500 px-1 text-center text-[10px] font-bold leading-4 text-white">{feed.unread > 99 ? '99+' : feed.unread}</span>}
      </button>
      {open && (
        <div className="fixed left-4 top-16 z-50 w-96 max-w-[calc(100vw-2rem)] rounded-xl border border-slate-200 bg-white text-slate-800 shadow-xl lg:left-[17rem] lg:top-4">
          <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
            <span className="text-sm font-semibold">Alerts</span>
            {feed.unread > 0 && <button onClick={markAll} className="flex items-center gap-1 text-xs text-indigo-600"><CheckCheck size={14} /> Mark all read</button>}
          </div>
          <div className="flex items-center justify-between gap-2 border-b border-slate-100 bg-slate-50 px-4 py-2 text-xs">
            <button onClick={() => setSoundOn(!soundOn)} className="flex items-center gap-1.5 font-medium text-slate-700">
              {soundOn ? <Volume2 size={15} className="text-indigo-600" /> : <VolumeX size={15} className="text-slate-400" />} Sound &amp; voice: {soundOn ? 'On' : 'Off'}
            </button>
            <button onClick={test} className="text-indigo-600">Test</button>
          </div>
          {perm === 'default' && <button onClick={async () => setPerm(await Notification.requestPermission())} className="w-full border-b border-slate-100 bg-indigo-50 px-4 py-2 text-left text-xs text-indigo-700">Turn on desktop pop-ups so you are alerted even in another tab</button>}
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
