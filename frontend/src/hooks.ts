import { useCallback, useEffect, useState } from 'react'

// ---- shared registry: every page that wants live data registers its quiet reload here ----
const refreshers = new Set<() => void>()
const listeners = new Set<() => void>()
const notify = () => listeners.forEach(l => l())
export function registerRefresher(fn: () => void) {
  refreshers.add(fn); notify()
  return () => { refreshers.delete(fn); notify() }
}
export const refreshAll = () => refreshers.forEach(fn => fn())
export const subscribeRefreshers = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l) } }
export const refresherCount = () => refreshers.size

/** Fetch on mount / when deps change; exposes reload and error.
 *  Pass `refreshMs` to also re-fetch quietly on a timer (and when the tab becomes visible again). */
export function useFetch<T>(fn: () => Promise<T>, deps: unknown[] = [], refreshMs?: number) {
  const [data, setData] = useState<T | null>(null)
  const [updatedAt, setUpdatedAt] = useState<Date | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const run = useCallback(fn, deps)

  const reload = useCallback(() => {
    setLoading(true)
    run().then(d => { setData(d); setError(''); setUpdatedAt(new Date()) }).catch(e => setError(e.message)).finally(() => setLoading(false))
  }, [run])

  useEffect(reload, [reload])

  // quiet background refresh, driven by the shared 30 s countdown pill (components/AutoRefresh.tsx)
  useEffect(() => {
    if (!refreshMs) return
    const silent = () => {
      run().then(d => { setData(d); setError(''); setUpdatedAt(new Date()) }).catch(() => { /* keep showing the last data */ })
    }
    return registerRefresher(silent)
  }, [run, refreshMs])

  return { data, error, loading, reload, updatedAt }
}

export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}
