// Pipeline.jsx - "How it runs": the nightly pipeline drawn as a flow (sources -> steps -> app pages),
// with each step coloured by its LIVE status, read from the files it writes (/api/pipeline).
// Green = done for the newest NSE close, amber = only an older output, red = never written,
// grey = waiting for its first run (the watch-list grading starts the evening after the first list).
// The page never runs a step; "Update data" in the top bar does.
import { Link } from 'react-router-dom'
import { AlarmClock, ArrowDown, ArrowRight, CheckCircle2, CircleAlert, CircleDashed, Database, FileText, Rss } from 'lucide-react'
import { useApi } from '../api'
import { Async, Card, Honest, Page } from '../components/ui'
import BuildReports, { useReportsVersion } from '../components/BuildReports'

const ST = {
  done: { ring: 'border-good/50', dot: 'bg-good', text: 'text-good', label: 'Done', Icon: CheckCircle2 },
  old: { ring: 'border-warn/50', dot: 'bg-warn', text: 'text-warn', label: 'Not for the newest close', Icon: CircleAlert },
  missing: { ring: 'border-bad/50', dot: 'bg-bad', text: 'text-bad', label: 'Never ran', Icon: CircleDashed },
  waiting: { ring: 'border-line', dot: 'bg-muted', text: 'text-muted', label: 'Waiting for its first run', Icon: CircleDashed },
}
const SOURCES = [
  ['NSE bhavcopy', 'Every share\'s open, high, low, close and volume for the day', Database],
  ['NSE index closes', 'Every NSE index: sectors, PSU, banks, VIX', Database],
  ['NSE filings (RSS)', 'Announcements, results, board meetings, corporate actions, insider trades', Rss],
  ['ET + Business Standard (RSS)', 'Headline and link only', Rss],
]
const PAGES = [
  ['/', 'Daily insights', 'story, themes, movers, watch lists, news'],
  ['/by-risk', 'Stocks by risk', 'Low / Medium / High'],
  ['/stocks500', '500 stocks', 'ranks and why a share is out'],
  ['/books', 'Momentum books', 'the 4 paper books'],
  ['/reports', 'Reports', 'every file, CSV and PDF'],
]
const when = (iso) => (iso ? new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '-')
const fileUrl = (rel) => `/api/reports/file/${rel}`

export default function Pipeline() {
  const v = useReportsVersion()
  const st = useApi(`/api/pipeline?v=${v}`)
  return (
    <Page title="How it runs"
      subtitle="The nightly pipeline as a flow: where the data comes from, each step in order, and the pages it fills. Every step is coloured by what it actually wrote, so a missed night shows up here."
      actions={<BuildReports />}>
      <Async state={st} text="Reading the pipeline's files...">{(d) => <Flow d={d} />}</Async>
    </Page>
  )
}

function Flow({ d }) {
  const allDone = d.to_fix === 0
  return (
    <>
      <div className={`rounded-2xl border p-5 ${allDone && !d.any_error ? 'border-good/40 bg-good/5' : 'border-warn/40 bg-warn/5'}`}>
        <div className="font-display text-2xl font-extrabold">
          {d.done} of {d.total} steps done{d.waiting ? ` (${d.waiting} waiting)` : ''}{d.newest_close ? <> for the close of <span className="text-gradient">{d.newest_close}</span></> : ''}
        </div>
        <p className="mt-1 text-sm text-muted">
          Next automatic run: <b className="text-ink">{when(d.next_daily_run)}</b>.
          {d.any_error && <span className="text-bad"> A log shows an error: see "Run logs" at the bottom.</span>}
          {!allDone && ' Press "Update data" in the top bar to run the missing steps now.'}
        </p>
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        {d.schedule.map((s) => (
          <div key={s.task} className="flex items-start gap-4 rounded-2xl border border-line/70 bg-panel/70 p-4">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-accent/15 text-accent"><AlarmClock size={20} /></span>
            <div>
              <div className="font-semibold">{s.time} · {s.days}</div>
              <div className="text-sm text-muted">{s.does}</div>
              <div className="mt-1 font-mono text-xs text-muted">{s.runs}</div>
            </div>
          </div>
        ))}
      </div>

      <div className="grid items-start gap-6 lg:grid-cols-[1fr_auto_2fr_auto_1fr]">
        <Column title="1 · Data in">
          {SOURCES.map(([t, s, Icon]) => (
            <div key={t} className="rounded-xl border border-line/70 bg-panel-2/50 p-3">
              <div className="flex items-center gap-2 text-sm font-semibold"><Icon size={15} className="text-cyan" />{t}</div>
              <div className="mt-0.5 text-xs text-muted">{s}</div>
            </div>
          ))}
        </Column>
        <Arrow />
        <Column title="2 · Steps, in order">
          {d.steps.map((s, i) => <Step key={s.id} s={s} n={i + 1} last={i === d.steps.length - 1} />)}
        </Column>
        <Arrow />
        <Column title="3 · What you see">
          {PAGES.map(([to, t, s]) => (
            <Link key={to} to={to} className="block rounded-xl border border-line/70 bg-panel-2/50 p-3 transition hover:border-accent/60">
              <div className="text-sm font-semibold">{t} →</div>
              <div className="text-xs text-muted">{s}</div>
            </Link>
          ))}
        </Column>
      </div>

      <Card title="Run logs" note="The last line of each log in data/live. A Python traceback with no later 'Done' line counts as an error.">
        <div className="grid gap-3 md:grid-cols-2">
          {Object.entries(d.logs).map(([k, l]) => (
            <div key={k} className={`rounded-xl border p-3 text-xs ${l.error ? 'border-bad/50 bg-bad/5' : 'border-line/70 bg-panel-2/40'}`}>
              <div className="flex justify-between font-semibold"><span className="font-mono">{l.file}</span><span className={l.error ? 'text-bad' : 'text-muted'}>{l.error ? 'error' : l.exists ? when(l.updated) : 'not created yet'}</span></div>
              <div className="mt-1 truncate font-mono text-muted" title={l.last || ''}>{l.last || '-'}</div>
            </div>
          ))}
        </div>
      </Card>

      <Honest>{d.note}</Honest>
    </>
  )
}

function Column({ title, children }) {
  return (
    <div>
      <div className="mb-3 text-[11px] font-bold uppercase tracking-[0.14em] text-muted">{title}</div>
      <div className="space-y-3">{children}</div>
    </div>
  )
}

function Arrow() {
  return (
    <div className="flex items-center justify-center self-start pt-10 text-muted lg:pt-24">
      <ArrowRight size={28} className="hidden lg:block" />
      <ArrowDown size={28} className="lg:hidden" />
    </div>
  )
}

function Step({ s, n, last }) {
  const t = ST[s.status] || ST.missing
  return (
    <div className="relative">
      <div className={`rounded-2xl border-2 ${t.ring} bg-panel/80 p-4`}>
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-bold text-bg ${t.dot}`}>{n}</span>
            <span className="font-semibold">{s.title}</span>
          </div>
          <span className={`flex shrink-0 items-center gap-1 text-xs font-semibold ${t.text}`}><t.Icon size={14} />{t.label}</span>
        </div>
        <p className="mt-2 text-sm leading-relaxed text-muted">{s.what}</p>
        <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          <span>from: {s.source}</span>
          <span className="font-mono">{s.script}</span>
          {s.updated && <span>last written {when(s.updated)}</span>}
          {s.output_day && <span>for {s.output_day}</span>}
          {s.counts?.watch != null && <span>Watch 10: {s.counts.watch} names · Week: {s.counts.week_watch}</span>}
          {s.graded && Object.entries(s.graded).map(([k, v]) => <span key={k}>{k}: {v} graded</span>)}
          {s.extra_files?.map((f) => <span key={f.name} className={f.ok ? 'text-good' : 'text-warn'}>{f.ok ? '✓' : '✗'} {f.name}</span>)}
        </div>
        {s.note && <p className="mt-2 text-xs text-warn">{s.note}</p>}
        <div className="mt-2 flex gap-3 text-xs">
          {s.view && <a href={fileUrl(s.view)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent hover:underline"><FileText size={13} />open output</a>}
          {s.page && <Link to={s.page} className="text-accent hover:underline">see it in the app →</Link>}
        </div>
      </div>
      {!last && <div className="mx-auto h-3 w-0.5 bg-line" />}
    </div>
  )
}
