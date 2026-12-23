// Screen500.jsx - "500 stocks": every share the momentum rule looks at, ranked, with the numbers
// behind each rank, why a share is left out, and which paper books hold it.
// Data: /api/screen500 (written by "Build reports", step20_reports.py or run_daily.bat).
// REACT IDEAS: useMemo for filter + search + sort on ~600 rows, clickable column headers.
import { useMemo, useState } from 'react'
import { ArrowDown, ArrowUp, Download, FileText, Search } from 'lucide-react'
import { Link } from 'react-router-dom'
import { pct, useApi } from '../api'
import { Async, Card, Honest, Page, RiskBadge, Segmented, Stat } from '../components/ui'
import BuildReports, { useReportsVersion } from '../components/BuildReports'

const ZONE = {
  'Top 20': 'bg-good/15 text-good ring-good/30',
  'Watch 21-35': 'bg-warn/15 text-warn ring-warn/30',
  Eligible: 'bg-panel-2 text-muted ring-line',
  Excluded: 'bg-bad/10 text-bad ring-bad/30',
}
const BOOK = { mom: 'Mom', mom_buf35: 'Buf35', mom_cap10: 'Cap10', mom_volt: 'Volt' }
const FILTERS = [
  { value: 'top', label: 'Top 20' }, { value: 'watch', label: 'Watch 21-35' }, { value: 'held', label: 'Held by books' },
  { value: 'all', label: 'All eligible' }, { value: 'out', label: 'Left out' },
]
const KEEP = {
  top: (x) => x.zone === 'Top 20', watch: (x) => x.zone === 'Watch 21-35', held: (x) => x.held_by?.length,
  all: (x) => x.rank != null, out: (x) => x.rank == null,
}
const sgn = (v) => (v == null ? 'text-muted' : v > 0 ? 'text-good' : v < 0 ? 'text-bad' : '')

export default function Screen500() {
  const v = useReportsVersion()
  const st = useApi(`/api/screen500?v=${v}`)
  return (
    <Page
      title="500 stocks"
      subtitle="Every share the momentum rule looks at: the 500 most traded on NSE that day, ranked by their return from 12 months ago to 1 month ago. The top 20 are what the paper books hold; 21 to 35 is the watch zone."
      actions={<div className="flex flex-col items-end gap-2"><BuildReports /><Link to="/books" className="text-sm text-muted hover:text-ink">← Back to the momentum books</Link></div>}
    >
      <Async state={st} text="Loading the 500-stock screen...">
        {(d) => (d.ready ? <Screen d={d} /> : <Card title="No screen yet">{d.reason}</Card>)}
      </Async>
    </Page>
  )
}

function Screen({ d }) {
  const [filter, setFilter] = useState('all')
  const [q, setQ] = useState('')
  const [risk, setRisk] = useState('any')
  const [sort, setSort] = useState({ key: 'rank', dir: 1 })
  const m = d.summary

  const rows = useMemo(() => {
    const qq = q.trim().toUpperCase()
    const r = d.rows.filter(KEEP[filter]).filter((x) => risk === 'any' || x.risk === risk).filter((x) => !qq || x.symbol.includes(qq) || (x.industry || '').toUpperCase().includes(qq))
    const k = sort.key
    return [...r].sort((a, b) => {
      const x = a[k], y = b[k]
      if (x == null && y == null) return 0
      if (x == null) return 1
      if (y == null) return -1
      return (typeof x === 'string' ? x.localeCompare(y) : x - y) * sort.dir
    })
  }, [d.rows, filter, q, sort, risk])

  const counts = Object.fromEntries(FILTERS.map((f) => [f.value, d.rows.filter(KEEP[f.value]).length]))
  const file = (ext, dl) => `/api/reports/file/reports/screen500_${d.day}.${ext}${dl ? '?download=true' : ''}`

  return (
    <>
      <Honest>{d.honesty} Returns use adjusted closes; the price column is the raw NSE close and stays blank when that file is missing.</Honest>

      <div className="grid gap-4 md:grid-cols-4">
        <Stat label="Eligible shares" value={m.eligible} sub={`${d.universe}, close of ${d.day}`} />
        <Stat label="Line to enter the top 20" value={pct(m.top20_cutoff_pct)} sub={`rank 35 line: ${pct(m.rank35_cutoff_pct)}`} />
        <Stat label="Shares rising (12-1)" value={`${m.positive_momentum_pct ?? '-'}%`} sub={`median ${pct(m.median_momentum_pct)}`}
          subClass={sgn(m.median_momentum_pct)} />
        <Stat label="Held by the paper books" value={m.held_symbols}
          sub={m.held_outside_top35?.length ? `${m.held_outside_top35.length} now outside the top 35` : 'all inside the top 35'}
          subClass={m.held_outside_top35?.length ? 'text-warn' : 'text-muted'} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented value={filter} onChange={setFilter}
          options={FILTERS.map((f) => ({ value: f.value, label: `${f.label} (${counts[f.value]})` }))} />
        <div className="flex flex-wrap items-center gap-2">
          {d.rows.some((x) => x.risk) && (
            <Segmented value={risk} onChange={setRisk}
              options={[{ value: 'any', label: 'Any risk' }, { value: 'Low', label: 'Low' }, { value: 'Medium', label: 'Medium' }, { value: 'High', label: 'High' }]} />
          )}
          <label className="flex items-center gap-2 rounded-full border border-line bg-panel/80 px-3 py-1.5 text-sm">
            <Search size={15} className="text-muted" />
            <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search symbol or industry"
              className="w-48 bg-transparent outline-none placeholder:text-muted" />
          </label>
          <a href={file('csv', true)} className="inline-flex items-center gap-1.5 rounded-full border border-line bg-panel/80 px-4 py-1.5 text-sm font-semibold hover:border-accent/60">
            <Download size={15} /> CSV (Excel)
          </a>
          <a href={file('md')} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1.5 rounded-full border border-line bg-panel/80 px-4 py-1.5 text-sm font-semibold hover:border-accent/60">
            <FileText size={15} /> Summary
          </a>
        </div>
      </div>

      <Card title={`${FILTERS.find((f) => f.value === filter).label}: ${rows.length} shares`}
        note="Click a column to sort. 12-1 momentum = return from 12 months ago to 1 month ago (the last month is skipped on purpose). Vol = yearly volatility.">
        <SortTable rows={rows} sort={sort} setSort={setSort}
          cols={filter === 'out' ? COLS.filter((c) => !['rank', 'zone', 'held_by'].includes(c.key)) : COLS.filter((c) => c.key !== 'why_out')} />
      </Card>

      {m.top20_sectors?.some((s) => s.industry !== 'Unknown') && (
        <Card title="Top 20 by industry" note="Momentum often crowds into one or two industries; the rule does not limit that. Industries come from today's Nifty 500 list, so shares not on it show as Unknown.">
          <div className="flex flex-wrap gap-2">
            {m.top20_sectors.map((s) => (
              <span key={s.industry} className={`rounded-full px-3 py-1 text-sm ${s.industry === 'Unknown' ? 'bg-panel-2/50 text-muted' : 'bg-panel-2'}`}>{s.industry} <b>{s.count}</b></span>
            ))}
          </div>
        </Card>
      )}
    </>
  )
}

const COLS = [
  { key: 'rank', label: 'Rank', align: 'right', render: (v) => v ?? '-' },
  { key: 'symbol', label: 'Share', render: (v) => <b>{v}</b> },
  { key: 'zone', label: 'Zone', render: (v) => <span className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ${ZONE[v]}`}>{v}</span> },
  { key: 'risk_score', label: 'Risk', render: (v, r) => (r.risk ? <span title={`Risk score ${v} of 100`}><RiskBadge group={r.risk} /></span> : <span className="text-muted">-</span>) },
  { key: 'mom_12_1_pct', label: '12-1 mom', align: 'right', render: (v) => <span className={sgn(v)}>{pct(v)}</span> },
  { key: 'ret_1m_pct', label: '1 month', align: 'right', render: (v) => <span className={sgn(v)}>{pct(v)}</span> },
  { key: 'ret_3m_pct', label: '3 months', align: 'right', render: (v) => <span className={sgn(v)}>{pct(v)}</span> },
  { key: 'ret_6m_pct', label: '6 months', align: 'right', render: (v) => <span className={sgn(v)}>{pct(v)}</span> },
  { key: 'vol_pct', label: 'Vol', align: 'right', render: (v) => (v == null ? '-' : `${v.toFixed(0)}%`) },
  { key: 'traded_cr', label: '₹ cr/day', align: 'right', render: (v) => (v == null ? '-' : v.toLocaleString('en-IN')) },
  { key: 'price', label: 'Price', align: 'right', render: (v) => (v == null ? '-' : `₹${v.toLocaleString('en-IN')}`) },
  { key: 'industry', label: 'Industry', render: (v) => <span className="text-muted">{v || '-'}</span> },
  { key: 'held_by', label: 'Held by', render: (v) => (v?.length ? (
    <span className="flex gap-1">{v.map((b) => <span key={b} className="rounded bg-accent/15 px-1.5 text-xs font-semibold text-accent">{BOOK[b] || b}</span>)}</span>
  ) : <span className="text-muted">-</span>) },
  { key: 'why_out', label: 'Why left out', render: (v) => <span className="whitespace-nowrap text-xs text-warn">{v || ''}</span> },
]

function SortTable({ rows, sort, setSort, cols }) {
  if (!rows.length) return <p className="text-sm text-muted">No shares match.</p>
  const click = (key) => setSort((s) => (s.key === key ? { key, dir: -s.dir } : { key, dir: key === 'rank' || key === 'symbol' ? 1 : -1 }))
  return (
    <div className="overflow-auto rounded-xl border border-line/70" style={{ maxHeight: 640 }}>
      <table className="w-full text-sm">
        <thead className="sticky top-0 z-10 bg-panel-2/95 text-xs uppercase tracking-wide text-muted backdrop-blur">
          <tr>
            {cols.map((c) => (
              <th key={c.key} onClick={() => click(c.key)}
                className={`cursor-pointer select-none whitespace-nowrap px-3 py-2 font-medium hover:text-ink ${c.align === 'right' ? 'text-right' : 'text-left'}`}>
                {c.label}
                {sort.key === c.key && (sort.dir > 0 ? <ArrowUp size={12} className="ml-1 inline" /> : <ArrowDown size={12} className="ml-1 inline" />)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.symbol} className={`border-t border-line/60 transition-colors hover:bg-accent/5 ${r.rank === 20 || r.rank === 35 ? 'border-b-2 border-b-accent/40' : ''}`}>
              {cols.map((c) => (
                <td key={c.key} className={`num px-3 py-2 ${c.align === 'right' ? 'text-right' : ''}`}>
                  {c.render ? c.render(r[c.key], r) : r[c.key] ?? '-'}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
