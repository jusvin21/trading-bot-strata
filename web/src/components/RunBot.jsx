// RunBot.jsx - the "Run bot now" button. It does what run_daily.bat does (download today's
// prices, let the paper bot trade any new day, rewrite the founder's note) and shows each
// step while it works. Simulated money only: nothing here talks to a broker.
//
// REACT IDEAS: polling a status endpoint with setInterval inside useEffect, and a custom
// window event ('bot-ran') so other parts of the app (the status strip) can refresh.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { CheckCircle2, Loader2, Play, TriangleAlert } from 'lucide-react'
import { api } from '../api'

export default function RunBot({ big = false }) {
  const [job, setJob] = useState(null)
  const [open, setOpen] = useState(false)

  // Pick up a run that is already going (e.g. started from another page).
  // Also listen for a run started by the OTHER Run button (top bar vs Live page).
  useEffect(() => {
    const sync = () => api('/api/run/status').then(setJob).catch(() => {})
    sync()
    window.addEventListener('bot-started', sync)
    return () => window.removeEventListener('bot-started', sync)
  }, [])

  useEffect(() => {
    if (!job?.running) return
    const t = setInterval(async () => {
      const s = await api('/api/run/status').catch(() => null)
      if (!s) return
      setJob(s)
      if (!s.running) window.dispatchEvent(new Event('bot-ran'))
    }, 1500)
    return () => clearInterval(t)
  }, [job?.running])

  const start = async () => {
    setOpen(true)
    try { setJob(await api('/api/run?update_prices=true', { method: 'POST' })); window.dispatchEvent(new Event('bot-started')) }
    catch (e) { setJob({ running: false, error: e.message, log: [] }) }
  }

  const running = job?.running
  const last = job?.log?.[job.log.length - 1]?.slice(10)
  const done = job && !running && job.finished

  return (
    <div className="relative">
      <button onClick={running ? () => setOpen((o) => !o) : start}
        title="Download today's prices, let the paper bot trade, rewrite the founder's note"
        className={`bar-accent inline-flex items-center gap-2 rounded-full font-semibold text-white shadow-lg shadow-accent/30 transition hover:brightness-110 ${
          big ? 'px-5 py-2.5 text-sm' : 'px-3.5 py-1 text-xs'}`}>
        {running ? <Loader2 size={big ? 16 : 13} className="animate-spin" /> : <Play size={big ? 16 : 13} fill="currentColor" />}
        {running ? 'Bot running...' : 'Run bot now'}
      </button>

      {open && job && (
        <div className={`hovercard absolute right-0 z-40 mt-2 w-[min(440px,90vw)] rounded-2xl border border-line/80 bg-panel/95 p-4 text-xs shadow-2xl shadow-black/70 backdrop-blur-xl`}>
          <div className="mb-2 flex items-center justify-between gap-2">
            <b className="flex items-center gap-1.5 text-sm">
              {running ? <Loader2 size={15} className="animate-spin text-accent" />
                : job.error ? <TriangleAlert size={15} className="text-bad" /> : <CheckCircle2 size={15} className="text-good" />}
              {running ? 'Working (about 1 minute)' : job.error ? 'Run failed' : 'Run finished'}
            </b>
            <button onClick={() => setOpen(false)} className="rounded-full px-2 text-muted hover:text-ink" aria-label="Close">✕</button>
          </div>
          {running && last && <p className="mb-2 text-ink">{last}</p>}
          <pre className="max-h-56 overflow-y-auto whitespace-pre-wrap rounded-xl bg-bg/70 p-3 font-mono text-[11px] leading-relaxed text-muted">
            {(job.log || []).join('\n') || job.error}
          </pre>
          {done && !job.error && (
            <div className="mt-3 flex flex-wrap gap-2">
              <Link to="/live" onClick={() => setOpen(false)} className="rounded-full bg-accent/15 px-3 py-1.5 font-semibold text-accent ring-1 ring-accent/30">Open live account</Link>
              <Link to="/note" onClick={() => setOpen(false)} className="rounded-full bg-violet/15 px-3 py-1.5 font-semibold text-violet ring-1 ring-violet/30">Read today's note</Link>
            </div>
          )}
          <p className="mt-3 text-[11px] text-muted">Paper money only. Before 3:45 PM IST it uses yesterday's close, because today's candle is still moving.</p>
        </div>
      )}
    </div>
  )
}
