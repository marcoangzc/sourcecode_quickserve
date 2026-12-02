import { useCallback, useEffect, useRef, useState } from 'react'

// Live pages poll every 5 seconds (NFR-02). Pauses while the tab is hidden and
// refreshes at once when the tab comes back.
export function usePolling(load, deps = [], { interval = 5000, enabled = true } = {}) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(null)
  const [updatedAt, setUpdatedAt] = useState(null)
  const loadRef = useRef(load)
  loadRef.current = load
  const gone = useRef(false)          // 404 / 410: the thing does not exist any more, stop polling (#15)
  // Only the newest request may update the page: an older one (e.g. a poll sent with the old voucher
  // before Apply) that answers late is ignored (#50)
  const seq = useRef(0)

  const refresh = useCallback(async () => {
    const mine = ++seq.current
    try {
      const d = await loadRef.current()
      if (mine !== seq.current) return d
      gone.current = false
      setData(d); setError(null); setUpdatedAt(Date.now())
      return d
    } catch (e) {
      if (mine !== seq.current) return null
      gone.current = e.status === 404 || e.status === 410; setError(e); return null
    }
  }, [])

  useEffect(() => {
    if (!enabled) return
    let stop = false
    let timer
    const tick = async () => {
      if (stop) return
      if (document.visibilityState !== 'hidden') await refresh()
      if (!stop && !gone.current) timer = setTimeout(tick, interval)
    }
    tick()
    const onVis = () => { if (document.visibilityState === 'visible') refresh() }
    document.addEventListener('visibilitychange', onVis)
    return () => { stop = true; clearTimeout(timer); document.removeEventListener('visibilitychange', onVis) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [enabled, interval, ...deps])

  return { data, error, updatedAt, refresh, setData }
}

// Load once (non-live pages)
export function useLoad(load, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  const loadRef = useRef(load)
  loadRef.current = load
  const seq = useRef(0)                // newest request wins, as in usePolling (#50)
  const reload = useCallback(async () => {
    const mine = ++seq.current
    setState((s) => ({ ...s, loading: true }))
    try { const d = await loadRef.current(); if (mine === seq.current) setState({ data: d, error: null, loading: false }); return d }
    catch (e) { if (mine === seq.current) setState({ data: null, error: e, loading: false }); return null }
  }, [])
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { reload() }, deps)
  return { ...state, reload, setData: (d) => setState((s) => ({ ...s, data: typeof d === 'function' ? d(s.data) : d })) }
}
