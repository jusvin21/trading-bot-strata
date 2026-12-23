// StatusBar.jsx - the strip at the top of every page: how fresh the data is and when
// the bot last ran. Turns amber if prices are more than 1 trading day old.
// JS IDEA: Date arithmetic. getDay() gives 0 = Sunday ... 6 = Saturday.

function tradingDaysBetween(from, to) {
  let n = 0
  const d = new Date(from)
  for (;;) {
    d.setDate(d.getDate() + 1)
    if (d > to) break
    if (d.getDay() !== 0 && d.getDay() !== 6) n += 1
  }
  return n
}

const nice = (iso) => (iso ? new Date(iso).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' }) : '-')

import { Link } from 'react-router-dom'
import { useApi } from '../api'
import BuildReports from './BuildReports'

export default function StatusBar({ health }) {
  if (!health) return null
  const today = new Date()
  const m = health.momentum || {}
  // Momentum books are the main product now; the old Nifty 50 bot is a control.
  // Today's close only counts once the evening run could have happened (after 7 PM, the schedule).
  const last = m.last_day || health.last_candle
  const behind = Math.max(0, tradingDaysBetween(last, today) - (today.getHours() < 19 ? 1 : 0))
  const stale = behind > 1
  return (
    <div className={`sticky top-0 z-30 flex flex-wrap items-center gap-2 border-b px-6 py-2.5 text-xs backdrop-blur-xl lg:px-10 ${
      stale ? 'border-warn/30 bg-warn/10' : 'border-line/60 bg-bg/70'}`}>
      <span className={`rounded-full px-3 py-1 ring-1 ${stale ? 'bg-warn/10 ring-warn/40' : 'bg-good/10 ring-good/30'}`}
        title={m.nse_file_day ? `Newest NSE daily file: ${nice(m.nse_file_day)}` : 'No NSE daily file found yet'}>
        <span className={`mr-1.5 inline-block h-2 w-2 rounded-full ${stale ? 'bg-warn' : 'bg-good'}`} />
        Momentum books up to <b className="text-ink">{nice(last)}</b>
      </span>
      <span className="rounded-full bg-accent/10 px-3 py-1 text-muted ring-1 ring-accent/30">
        {m.books || 4} paper books · top 500 NSE shares · paper money only
      </span>
      {/* Day 23: this slot used to show the failed old bot; now it points at today's lists. */}
      <Link to="/" className="rounded-full bg-warn/10 px-3 py-1 text-warn ring-1 ring-warn/30 hover:bg-warn/20"
        title="Today's Watch 10 and Week watch 10: untested rules, graded live. Lists to monitor, not to buy.">
        Today's watch lists →
      </Link>
      <Link to="/by-risk" className="rounded-full bg-panel-2/70 px-3 py-1 text-muted ring-1 ring-line hover:text-ink">
        Low · Medium · High risk →
      </Link>
      <NseChip nse={health.nse} />
      <PipeChip />
      {stale && <span className="text-warn">⚠ The books are {behind} trading days behind. Press Update data.</span>}
      <span className="ml-auto"><BuildReports compact /></span>
    </div>
  )
}

// Day 11: prices are cross-checked against NSE's own end-of-day files (bot/nse_data.py).
// Green = NSE's closes match ours; amber = some differ (hover to see which); grey = not checked yet.
function NseChip({ nse }) {
  if (!nse) return <span className="rounded-full bg-panel-2/70 px-3 py-1 text-muted ring-1 ring-line" title="Runs with the next price update">NSE check: later</span>
  const when = nse.checked_at ? new Date(nse.checked_at).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''
  const tip = [`Checked ${when}`, nse.summary, ...(nse.problems || [])].join('\n')
  return (
    <span title={tip} className={`cursor-help rounded-full px-3 py-1 ring-1 ${nse.ok ? 'bg-good/10 text-good ring-good/30' : 'bg-warn/10 text-warn ring-warn/40'}`}>
      {nse.ok ? '✓ NSE match' : '⚠ NSE check'}
    </span>
  )
}

// Day 24: the watchdog's view in the top bar. Green = every step done for the newest close;
// amber = something did not run (click for the "How it runs" page).
function PipeChip() {
  const st = useApi('/api/pipeline')
  const d = st.data
  if (!d) return null
  const ok = d.to_fix === 0 && !d.any_error
  return (
    <Link to="/pipeline" title={ok ? `All steps done for ${d.newest_close}` : `${d.to_fix} step(s) not done for ${d.newest_close}${d.any_error ? '; a log shows an error' : ''}`}
      className={`rounded-full px-3 py-1 ring-1 ${ok ? 'bg-good/10 text-good ring-good/30' : 'bg-bad/10 text-bad ring-bad/40'}`}>
      {ok ? '✓ Last run complete' : `⚠ Last run: ${d.to_fix + (d.any_error ? 1 : 0)} problem(s)`}
    </Link>
  )
}
