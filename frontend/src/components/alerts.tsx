import { Bell, BellRing, CheckCheck, CircleAlert, CircleCheck, Volume2, VolumeX, X } from 'lucide-react'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { get, post } from '../api'

export interface Note { id: number; website: number | null; kind: 'DOWN' | 'RECOVERED'; title: string; message: string; is_read: boolean; created_at: string }
interface Feed { unread: number; results: Note[] }
interface Toast { id: number; kind: Note['kind']; title: string; message: string }

interface Ctx {
  feed: Feed
  soundOn: boolean
  setSoundOn: (v: boolean) => void
  /** false until the browser has allowed sound/voice (needs one click on the page) */
  audioReady: boolean
  enableAudio: () => void
  markAll: () => Promise<void>
  test: () => void
  /** increases each time a new alert arrives, so pages can refresh their data */
  version: number
}
const AlertsCtx = createContext<Ctx | null>(null)
export const useAlerts = () => { const c = useContext(AlertsCtx); if (!c) throw new Error('AlertsProvider missing'); return c }

const POLL_MS = 10000
const SOUND_KEY = 'ep_alert_sound'

// ---------------------------------------------------------------------------------------------
// Sound + voice. Browsers (Chrome/Edge/Safari) refuse to play sound or speak until the person has
// clicked or pressed a key on the page at least once. When an alert arrives before that, we keep it
// and play it the moment they interact, and we show a clear "enable" prompt instead of staying silent.
// ---------------------------------------------------------------------------------------------
let audio: AudioContext | null = null
function audioCtx() {
  if (!audio) {
    const A = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
    if (A) audio = new A()
  }
  if (audio?.state === 'suspended') void audio.resume()
  return audio
}
const userHasInteracted = () =>
  (navigator as Navigator & { userActivation?: { hasBeenActive: boolean } }).userActivation?.hasBeenActive ?? false

function beeps(kind: Note['kind']) {
  const a = audioCtx(); if (!a) return
  const seq = kind === 'DOWN' ? [880, 660, 880, 660] : [523, 659, 784]      // urgent alarm vs. friendly rising chime
  seq.forEach((f, i) => {
    const o = a.createOscillator(); const g = a.createGain()
    o.type = kind === 'DOWN' ? 'square' : 'sine'; o.frequency.value = f
    const t = a.currentTime + i * 0.22
    g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.25, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.2)
    o.connect(g).connect(a.destination); o.start(t); o.stop(t + 0.21)
  })
}
const spokenName = (n: string) => n.replace(/[-_.]+/g, ' ').replace(/([a-z])([A-Z])/g, '$1 $2').replace(/[^\x20-\x7E]/g, '').replace(/\s+/g, ' ').trim()
function speak(text: string) {
  const synth = window.speechSynthesis
  if (!synth) return
  synth.resume()                                  // Chrome can leave the engine paused
  const u = new SpeechSynthesisUtterance(text)
  u.rate = 0.95; u.lang = 'en-US'; u.volume = 1
  const voices = synth.getVoices()                // may be empty on the very first call; the default voice is used then
  const v = voices.find(x => /natural|neural|online/i.test(x.name) && x.lang.startsWith('en')) ?? voices.find(x => x.lang.startsWith('en'))
  if (v) u.voice = v
  synth.speak(u)
}
function announce(kind: Note['kind'], name: string) {
  beeps(kind)
  const who = spokenName(name) || 'An application'
  setTimeout(() => speak(kind === 'DOWN' ? `Attention. ${who} is down.` : `${who} is back up.`), 900)
}
const nameOf = (title: string) => title.replace(/ is (DOWN|back UP)$/, '')

export function timeAgo(iso: string): string {
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000))
  if (s < 45) return 'just now'
  if (s < 3600) return `${Math.max(1, Math.round(s / 60))} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return new Date(iso).toLocaleDateString(undefined, { day: 'numeric', month: 'short' }) + ', ' + new Date(iso).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
}

type Pending = { kind: Note['kind']; name: string }

export function AlertsProvider({ children }: { children: ReactNode }) {
  const [feed, setFeed] = useState<Feed>({ unread: 0, results: [] })
  const [toasts, setToasts] = useState<Toast[]>([])
  const [version, setVersion] = useState(0)
  const [soundOn, setSoundState] = useState(() => localStorage.getItem(SOUND_KEY) !== '0')
  const [audioReady, setAudioReady] = useState(userHasInteracted)
  const [waiting, setWaiting] = useState(0)             // alerts held back until the browser allows sound
  const seen = useRef<Set<number> | null>(null)
  const soundRef = useRef(soundOn)
  soundRef.current = soundOn
  const readyRef = useRef(audioReady)
  readyRef.current = audioReady
  const pending = useRef<Pending[]>([])

  const play = useCallback((items: Pending[]) => {
    if (items.length > 3) { beeps('DOWN'); setTimeout(() => speak(`${items.length} website alerts. Please check the dashboard.`), 900); return }
    items.forEach((n, i) => setTimeout(() => announce(n.kind, n.name), i * 3500))
  }, [])

  const enableAudio = useCallback(() => {
    audioCtx(); window.speechSynthesis?.getVoices()
    setAudioReady(true); readyRef.current = true
    const held = pending.current; pending.current = []; setWaiting(0)
    if (held.length && soundRef.current) play(held)
  }, [play])

  const setSoundOn = useCallback((v: boolean) => {
    localStorage.setItem(SOUND_KEY, v ? '1' : '0'); setSoundState(v)
    if (v) { enableAudio(); speak('Sound and voice alerts are on.') } else window.speechSynthesis?.cancel()
  }, [enableAudio])

  // the first click / key press anywhere unlocks audio (and plays anything that arrived while it was locked)
  useEffect(() => {
    if (audioReady) { audioCtx(); return }
    const unlock = () => enableAudio()
    window.addEventListener('pointerdown', unlock, { once: true }); window.addEventListener('keydown', unlock, { once: true })
    return () => { window.removeEventListener('pointerdown', unlock); window.removeEventListener('keydown', unlock) }
  }, [audioReady, enableAudio])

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
      if (!soundRef.current) return
      const items = fresh.map(n => ({ kind: n.kind, name: nameOf(n.title) }))
      if (readyRef.current || userHasInteracted()) { if (!readyRef.current) { setAudioReady(true); readyRef.current = true } play(items) }
      else { pending.current.push(...items); setWaiting(pending.current.length) }   // played on the first click
    } catch { /* offline or signed out: try again next tick */ }
  }, [play])

  useEffect(() => {
    load()
    const t = setInterval(load, POLL_MS)
    return () => clearInterval(t)
  }, [load])

  const markAll = useCallback(async () => { await post('/endpoints/notifications/mark_read/', { all: true }); await load() }, [load])
  const test = useCallback(() => { enableAudio(); announce('DOWN', 'Cafe App'); setTimeout(() => announce('RECOVERED', 'Cafe App'), 4500) }, [enableAudio])
  const value = useMemo(() => ({ feed, soundOn, setSoundOn, audioReady, enableAudio, markAll, test, version }), [feed, soundOn, setSoundOn, audioReady, enableAudio, markAll, test, version])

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
        {waiting > 0 && (
          <button onClick={enableAudio} className="pointer-events-auto flex items-center gap-3 rounded-xl border border-indigo-200 bg-indigo-600 p-3 text-left text-sm text-white shadow-lg">
            <BellRing size={18} className="shrink-0" />
            <span><b>{waiting} alert{waiting > 1 ? 's' : ''} waiting.</b> Click here to turn on sound and voice.</span>
          </button>
        )}
        {toasts.map(t => (
          <div key={t.id} role="alert" className={`pointer-events-auto flex gap-3 rounded-xl border p-4 shadow-lg ${t.kind === 'DOWN' ? 'border-red-200 bg-red-50' : 'border-emerald-200 bg-emerald-50'}`}>
            {t.kind === 'DOWN' ? <CircleAlert className="mt-0.5 shrink-0 text-red-600" /> : <CircleCheck className="mt-0.5 shrink-0 text-emerald-600" />}
            <div className="min-w-0 flex-1">
              <div className={`text-sm font-semibold ${t.kind === 'DOWN' ? 'text-red-800' : 'text-emerald-800'}`}>{t.title}</div>
              <div className="line-clamp-3 break-words text-xs text-slate-700">{t.message}</div>
            </div>
            <button aria-label="Dismiss" onClick={() => setToasts(x => x.filter(y => y.id !== t.id))} className="self-start text-slate-400 hover:text-slate-700"><X size={16} /></button>
          </div>
        ))}
      </div>
    </AlertsCtx.Provider>
  )
}

function Row({ n }: { n: Note }) {
  const down = n.kind === 'DOWN'
  return (
    <li className={`relative flex gap-3 border-l-4 px-4 py-3 ${down ? 'border-l-red-500' : 'border-l-emerald-500'} ${n.is_read ? 'bg-white' : down ? 'bg-red-50/70' : 'bg-emerald-50/70'}`}>
      <span className={`mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full ${down ? 'bg-red-100 text-red-600' : 'bg-emerald-100 text-emerald-600'}`}>
        {down ? <CircleAlert size={17} /> : <CircleCheck size={17} />}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline justify-between gap-2">
          <span className="truncate text-sm font-semibold text-slate-900" title={n.title}>{nameOf(n.title)}</span>
          <span className="shrink-0 text-[11px] text-slate-400">{timeAgo(n.created_at)}</span>
        </div>
        <div className={`text-xs font-medium ${down ? 'text-red-600' : 'text-emerald-600'}`}>{down ? 'Went down' : 'Back up'}</div>
        <div className="mt-0.5 line-clamp-2 break-words text-xs text-slate-500" title={n.message}>{n.message}</div>
      </div>
      {!n.is_read && <span className="absolute right-3 top-1/2 h-2 w-2 -translate-y-1/2 rounded-full bg-indigo-500" aria-label="Unread" />}
    </li>
  )
}

export function NotificationBell() {
  const { feed, soundOn, setSoundOn, audioReady, enableAudio, markAll, test } = useAlerts()
  const [open, setOpen] = useState(false)
  const [perm, setPerm] = useState<NotificationPermission | 'none'>('Notification' in window ? Notification.permission : 'none')
  const boxRef = useRef<HTMLDivElement>(null)

  const close = useCallback(() => { setOpen(false); if (feed.unread > 0) void markAll() }, [feed.unread, markAll])  // reading = closing the panel
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => { if (!boxRef.current?.contains(e.target as Node)) close() }
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') close() }
    document.addEventListener('mousedown', onDown); document.addEventListener('keydown', onKey)
    return () => { document.removeEventListener('mousedown', onDown); document.removeEventListener('keydown', onKey) }
  }, [open, close])

  const fresh = feed.results.filter(n => !n.is_read)
  const earlier = feed.results.filter(n => n.is_read)

  return (
    <div ref={boxRef} className="relative">
      <button aria-label={`Notifications${feed.unread ? `, ${feed.unread} unread` : ''}`} onClick={() => (open ? close() : setOpen(true))} className="relative rounded-md p-2 text-slate-300 hover:bg-slate-800 hover:text-white">
        <Bell size={18} />
        {feed.unread > 0 && <span className="absolute -right-0.5 -top-0.5 min-w-4 rounded-full bg-red-500 px-1 text-center text-[10px] font-bold leading-4 text-white">{feed.unread > 99 ? '99+' : feed.unread}</span>}
      </button>
      {open && (
        <div className="fixed left-3 right-3 top-14 z-50 overflow-hidden rounded-2xl border border-slate-200 bg-white text-slate-800 shadow-2xl ring-1 ring-black/5 sm:left-auto sm:right-auto sm:w-[26rem] lg:left-[17rem] lg:top-3">
          <div className="flex items-center justify-between gap-3 px-4 py-3">
            <div className="flex items-center gap-2">
              <h2 className="text-base font-semibold">Alerts</h2>
              {feed.unread > 0 && <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-semibold text-red-700">{feed.unread} new</span>}
            </div>
            {feed.unread > 0 && <button onClick={markAll} className="flex items-center gap-1 text-xs font-medium text-indigo-600 hover:text-indigo-800"><CheckCheck size={14} /> Mark all read</button>}
          </div>

          <div className="max-h-[24rem] overflow-y-auto border-y border-slate-100">
            {feed.results.length === 0 ? (
              <div className="px-6 py-12 text-center">
                <Bell className="mx-auto mb-2 text-slate-300" size={28} />
                <div className="text-sm font-medium text-slate-700">No alerts yet</div>
                <div className="text-xs text-slate-500">You will be told here the moment an application goes down or comes back.</div>
              </div>
            ) : (
              <>
                {fresh.length > 0 && <div className="bg-slate-50 px-4 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">New</div>}
                <ul className="divide-y divide-slate-100">{fresh.map(n => <Row key={n.id} n={n} />)}</ul>
                {earlier.length > 0 && <div className="bg-slate-50 px-4 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">Earlier</div>}
                <ul className="divide-y divide-slate-100">{earlier.map(n => <Row key={n.id} n={n} />)}</ul>
              </>
            )}
          </div>

          <div className="space-y-2 bg-slate-50 px-4 py-3">
            <div className="flex items-center justify-between gap-3">
              <div className="flex items-center gap-2 text-sm font-medium text-slate-700">
                {soundOn ? <Volume2 size={16} className="text-indigo-600" /> : <VolumeX size={16} className="text-slate-400" />}
                Sound &amp; voice
              </div>
              <div className="flex items-center gap-3">
                <button onClick={test} className="text-xs font-medium text-indigo-600 hover:text-indigo-800">Play test</button>
                <button role="switch" aria-checked={soundOn} aria-label="Sound and voice alerts" onClick={() => setSoundOn(!soundOn)}
                  className={`relative h-5 w-9 rounded-full transition-colors ${soundOn ? 'bg-indigo-600' : 'bg-slate-300'}`}>
                  <span className={`absolute top-0.5 h-4 w-4 rounded-full bg-white shadow transition-all ${soundOn ? 'left-[1.1rem]' : 'left-0.5'}`} />
                </button>
              </div>
            </div>
            {soundOn && !audioReady && (
              <button onClick={enableAudio} className="w-full rounded-md bg-amber-100 px-3 py-2 text-left text-xs font-medium text-amber-900">Your browser is blocking sound until you click. Click here to enable voice alerts.</button>
            )}
            {perm === 'default' && (
              <button onClick={async () => setPerm(await Notification.requestPermission())} className="w-full rounded-md bg-indigo-50 px-3 py-2 text-left text-xs font-medium text-indigo-700">Turn on desktop pop-ups to be alerted even from another tab</button>
            )}
          </div>
          <Link to="/websites" onClick={close} className="block border-t border-slate-100 px-4 py-2.5 text-center text-xs font-medium text-indigo-600 hover:bg-slate-50">Open websites</Link>
        </div>
      )}
    </div>
  )
}
