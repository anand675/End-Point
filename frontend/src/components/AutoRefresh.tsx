import { Pause, Play, RefreshCw } from 'lucide-react'
import { useEffect, useState, useSyncExternalStore } from 'react'
import { refreshAll, refresherCount, subscribeRefreshers } from '../hooks'

const PERIOD = 30
const KEY = 'ep_autorefresh_paused'

/** Floating "Auto-refresh: 27s" pill. Counts down, reloads the current page's data at zero, can be paused. */
export default function AutoRefresh() {
  const active = useSyncExternalStore(subscribeRefreshers, refresherCount) > 0
  const [left, setLeft] = useState(PERIOD)
  const [paused, setPaused] = useState(() => localStorage.getItem(KEY) === '1')
  const [spin, setSpin] = useState(false)

  useEffect(() => {
    if (!active || paused) return
    const t = setInterval(() => {
      if (document.visibilityState !== 'visible') return
      setLeft(l => {
        if (l > 1) return l - 1
        refreshAll(); setSpin(true); setTimeout(() => setSpin(false), 900)
        return PERIOD
      })
    }, 1000)
    return () => clearInterval(t)
  }, [active, paused])

  // coming back to the tab after a while: refresh straight away
  useEffect(() => {
    const onVisible = () => { if (document.visibilityState === 'visible' && !paused && active) { refreshAll(); setLeft(PERIOD) } }
    document.addEventListener('visibilitychange', onVisible)
    return () => document.removeEventListener('visibilitychange', onVisible)
  }, [paused, active])

  if (!active) return null
  const togglePause = () => { const v = !paused; setPaused(v); localStorage.setItem(KEY, v ? '1' : '0'); if (!v) setLeft(PERIOD) }
  const now = () => { refreshAll(); setLeft(PERIOD); setSpin(true); setTimeout(() => setSpin(false), 900) }

  return (
    <div className="fixed bottom-4 right-4 z-40 flex items-center gap-2 rounded-full border border-slate-200 bg-white/95 py-1.5 pl-3 pr-1.5 text-sm shadow-lg backdrop-blur" role="status" aria-live="off">
      <span className={`h-2.5 w-2.5 rounded-full ${paused ? 'bg-slate-400' : 'animate-pulse bg-emerald-500'}`} />
      <span className="min-w-28 font-medium tabular-nums text-slate-700">{paused ? 'Auto-refresh paused' : `Auto-refresh: ${left}s`}</span>
      <button onClick={now} title="Refresh now" aria-label="Refresh now" className="rounded-full p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800">
        <RefreshCw size={14} className={spin ? 'animate-spin' : ''} />
      </button>
      <button onClick={togglePause} title={paused ? 'Resume auto-refresh' : 'Pause auto-refresh'} aria-label={paused ? 'Resume auto-refresh' : 'Pause auto-refresh'} className="rounded-full p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-800">
        {paused ? <Play size={14} /> : <Pause size={14} />}
      </button>
    </div>
  )
}
