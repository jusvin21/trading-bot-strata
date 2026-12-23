// BuildReports.jsx - the two report buttons, shared by the "500 stocks" and "Reports" pages.
//   Build reports          : re-rank the 500 stocks and rewrite every report from the data on disk (fast).
//   Update data + build    : first fetch today's NSE files and update the momentum paper books
//                            (what run_daily.bat does at 7 PM), then build the reports.
// Paper money only: nothing here talks to a broker.
// REACT IDEAS: polling a status endpoint, and a window event ('reports-built') so pages reload.
import { useEffect, useState } from 'react'
import { CheckCircle2, FileBarChart, Loader2, RefreshCw, TriangleAlert } from 'lucide-react'
import { api } from '../api'

export default function BuildReports({ compact = false }) {
  const [job, setJob] = useState(null)

  useEffect(() => { api('/api/reports/status').then(setJob).catch(() => {}) }, [])

  useEffect(() => {
    if (!job?.running) return
    const t = setInterval(async () => {
      const s = await api('/api/reports/status').catch(() => null)
      if (!s) return
      setJob(s)
      if (!s.running) window.dispatchEvent(new Event('reports-built'))
    }, 1500)
    return () => clearInterval(t)
  }, [job?.running])

  const start = async (update) => {
    try { setJob(await api(`/api/reports/build?update=${update}`, { method: 'POST' })) }
    catch (e) { setJob({ running: false, error: e.message, log: [] }) }
  }

  const running = job?.running
  const last = job?.log?.[job.log.length - 1]?.slice(10)
  if (compact) {
    return (
      <span className="flex items-center gap-2">
        {job && (job.running || job.error) && (
          <span className={`max-w-xs truncate ${job.error ? 'text-bad' : 'text-muted'}`} title={(job.log || []).join('\n')}>
            {job.error || last}
          </span>
        )}
        <button disabled={running} onClick={() => start(true)}
          title="Fetch today's NSE files, update the momentum paper books, then build every report"
          className="bar-accent inline-flex items-center gap-2 rounded-full px-3.5 py-1 text-xs font-semibold text-white shadow-lg shadow-accent/30 transition hover:brightness-110 disabled:opacity-60">
          {running ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}
          {running ? 'Updating...' : 'Update data'}
        </button>
      </span>
    )
  }
  return (
    <div className="flex flex-col items-end gap-2">
      <div className="flex flex-wrap gap-2">
        <button disabled={running} onClick={() => start(false)}
          title="Re-rank the 500 stocks and rewrite every report from the data already on this laptop"
          className="bar-accent inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-accent/30 transition hover:brightness-110 disabled:opacity-60">
          {running ? <Loader2 size={16} className="animate-spin" /> : <FileBarChart size={16} />}
          {running ? 'Working...' : 'Build reports'}
        </button>
        <button disabled={running} onClick={() => start(true)}
          title="Fetch today's NSE files, update the momentum paper books, then build every report"
          className="inline-flex items-center gap-2 rounded-full border border-line bg-panel/80 px-5 py-2.5 text-sm font-semibold text-ink transition hover:border-accent/60 disabled:opacity-60">
          <RefreshCw size={16} className={running ? 'animate-spin' : ''} />
          Update data + build
        </button>
      </div>
      {job && (job.running || job.finished) && (
        <div className="flex max-w-md items-center gap-1.5 text-xs text-muted">
          {running ? <Loader2 size={13} className="animate-spin text-accent" />
            : job.error ? <TriangleAlert size={13} className="text-bad" /> : <CheckCircle2 size={13} className="text-good" />}
          <span className={job.error ? 'text-bad' : ''}>{running ? last : job.error || last}</span>
        </div>
      )}
    </div>
  )
}

// Reload a page's data after a build finishes: const v = useReportsVersion(); useApi(`/api/x?v=${v}`)
export function useReportsVersion() {
  const [v, setV] = useState(0)
  useEffect(() => {
    const bump = () => setV((n) => n + 1)
    window.addEventListener('reports-built', bump)
    return () => window.removeEventListener('reports-built', bump)
  }, [])
  return v
}
