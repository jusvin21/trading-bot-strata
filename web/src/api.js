// api.js - every page talks to FastAPI through these helpers.
//
// REACT IDEA: a custom hook. useApi(url) fetches JSON and gives back
// { data, error, loading }. When `url` changes (say a new stock is picked), it fetches again.
import { useEffect, useState } from 'react'

export async function api(url, options = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  })
  const json = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(json.detail || json.error || `HTTP ${res.status}`)
  return json
}

export function useApi(url) {
  const [state, setState] = useState({ data: null, error: null, loading: true })
  useEffect(() => {
    if (!url) return
    let alive = true                       // ignore a slow old answer if the url changed
    setState((s) => ({ ...s, loading: true, error: null }))
    api(url)
      .then((data) => alive && setState({ data, error: null, loading: false }))
      .catch((error) => alive && setState({ data: null, error, loading: false }))
    return () => { alive = false }
  }, [url])
  return state
}

// ---- number formatting (Indian style: 1,00,000) ----
const inr = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 })
const inr2 = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
export const rs = (v, dp = 0) => (v == null ? '-' : `₹${(dp ? inr2 : inr).format(v)}`)
export const pct = (v, dp = 1, sign = true) =>
  v == null ? '-' : `${sign && v > 0 ? '+' : ''}${Number(v).toFixed(dp)}%`
export const num = (v, dp = 2) => (v == null ? '-' : Number(v).toFixed(dp))
export const tone = (v) => (v == null || v === 0 ? 'text-ink' : v > 0 ? 'text-good' : 'text-bad')
export const RISK = {
  Low: { text: 'text-good', bg: 'bg-good', border: 'border-good/40', soft: 'bg-good/10', grad: 'from-good/25', label: 'Low risk' },
  Medium: { text: 'text-warn', bg: 'bg-warn', border: 'border-warn/40', soft: 'bg-warn/10', grad: 'from-warn/25', label: 'Medium risk' },
  High: { text: 'text-bad', bg: 'bg-bad', border: 'border-bad/40', soft: 'bg-bad/10', grad: 'from-bad/25', label: 'High risk' },
}
