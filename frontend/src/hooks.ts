import { useCallback, useEffect, useState } from 'react'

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

  // quiet background refresh: no spinner, keeps the current data if a refresh fails
  useEffect(() => {
    if (!refreshMs) return
    const silent = () => {
      if (document.visibilityState !== 'visible') return
      run().then(d => { setData(d); setError(''); setUpdatedAt(new Date()) }).catch(() => { /* keep showing the last data */ })
    }
    const t = setInterval(silent, refreshMs)
    document.addEventListener('visibilitychange', silent)
    return () => { clearInterval(t); document.removeEventListener('visibilitychange', silent) }
  }, [run, refreshMs])

  return { data, error, loading, reload, updatedAt }
}

export function useDebounced<T>(value: T, ms = 300) {
  const [v, setV] = useState(value)
  useEffect(() => { const t = setTimeout(() => setV(value), ms); return () => clearTimeout(t) }, [value, ms])
  return v
}
