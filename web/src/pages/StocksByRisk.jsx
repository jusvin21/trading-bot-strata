// StocksByRisk.jsx - "Stocks by risk": the ~500 big NSE shares split into Low, Medium and High risk,
// each level described in plain numbers (how much a typical share swings, its worst fall, how much it
// follows the Nifty), with today's moves and the watch lists marked.
// Data: /api/screen500 (risk levels, written by "Update data") and /api/insights (today's moves).
// Risk = how bumpy the past year was. It says nothing about which way a share will go next.
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Search } from 'lucide-react'
import { RISK, pct, useApi } from '../api'
import { Async, Card, Honest, Page, RiskBadge } from '../components/ui'
import BuildReports, { useReportsVersion } from '../components/BuildReports'

const LEVELS = ['Low', 'Medium', 'High']
const sgn = (v) => (v == null ? 'text-muted' : v > 0 ? 'text-good' : v < 0 ? 'text-bad' : '')
const MEANS = {
  Low: 'Calmer shares: smaller daily swings, shallower falls. Usually large, heavily traded companies.',
  Medium: 'In between: moves noticeably with the market and its own news.',
  High: 'Bumpy shares: big swings both ways and deep falls in the past year. Small mistakes cost more here.',
}

export default function StocksByRisk() {
  const v = useReportsVersion()
  const sc = useApi(`/api/screen500?v=${v}`)
  const ins = useApi(`/api/insights?v=${v}`)
  return (
    <Page
      title="Stocks by risk"
      subtitle="The big NSE shares split into three equal groups by how bumpy their past year was. Risk tells you how hard a share can swing, not which way it will go."
      actions={<div className="flex flex-col items-end gap-2"><BuildReports /><Link to="/" className="text-sm text-muted hover:text-ink">Today's insights →</Link></div>}
    >
      <Async state={sc} text="Loading the risk levels...">
        {(d) => {
          if (!d.ready) return <Card title="No screen yet">{d.reason}</Card>
          if (!d.summary?.risk_levels) return <Card title="Risk levels not built yet">Press <b>Update data</b> (or <b>Build reports</b>) once: the risk levels are added when the 500-stock screen is rebuilt.</Card>
          return <ByRisk d={d} today={ins.data?.ready === false ? null : ins.data} />
        }}
      </Async>
    </Page>
  )
}

function ByRisk({ d, today }) {
  const [level, setLevel] = useState('Low')
  const [q, setQ] = useState('')
  const [sort, setSort] = useState({ key: 'rank', dir: 1 })
  const lv = d.summary.risk_levels

  // Join today's move and the watch lists onto the screen rows.
  const day = useMemo(() => Object.fromEntries((today?.all || []).map((x) => [x.symbol, x])), [today])
  const watch = new Set((today?.watch?.rows || []).map((x) => x.symbol))
  const week = new Set((today?.week_watch?.rows || []).map((x) => x.symbol))
  const elig = useMemo(() => d.rows.filter((x) => x.rank && x.risk).map((x) => ({
    ...x, day_pct: day[x.symbol]?.day_pct ?? null, week_pct: day[x.symbol]?.week_pct ?? null,
  })), [d.rows, day])

  const todayBy = (g) => {
    const xs = elig.filter((x) => x.risk === g && x.day_pct != null)
    if (!xs.length) return null
    const s = xs.map((x) => x.day_pct).sort((a, b) => a - b)
    return { up: xs.filter((x) => x.day_pct > 0).length, down: xs.filter((x) => x.day_pct < 0).length, mid: s[Math.floor(s.length / 2)] }
  }

  const rows = useMemo(() => {
    const qq = q.trim().toUpperCase()
    const r = elig.filter((x) => x.risk === level).filter((x) => !qq || x.symbol.includes(qq) || (x.industry || '').toUpperCase().includes(qq))
    return [...r].sort((a, b) => {
      const x = a[sort.key], y = b[sort.key]
      if (x == null) return 1
      if (y == null) return -1
      return (typeof x === 'string' ? x.localeCompare(y) : x - y) * sort.dir
    })
  }, [elig, level, q, sort])

  const cols = [
    ['symbol', 'Share'], ['industry', 'Industry'], ['day_pct', 'Today'], ['week_pct', 'Week'], ['ret_1m_pct', '1 month'],
    ['rank', 'Momentum rank'], ['vol_pct', 'Yearly swing'], ['worst_fall_pct', 'Worst fall (1y)'], ['beta', 'Follows Nifty'],
  ]
  const fmt = (k, v) => {
    if (v == null) return '-'
    if (k === 'vol_pct') return `${v.toFixed(0)}%`
    if (k === 'beta') return `${v.toFixed(2)}x`
    if (k.endsWith('_pct')) return <span className={sgn(v)}>{pct(v, k === 'worst_fall_pct' ? 0 : 2)}</span>
    return v
  }

  return (
    <>
      <div className="grid gap-4 md:grid-cols-3">
        {LEVELS.map((g) => {
          const x = lv[g] || {}
          const t = todayBy(g)
          const on = g === level
          return (
            <button key={g} onClick={() => setLevel(g)}
              className={`rounded-2xl border p-5 text-left transition ${on ? `${RISK[g].border} bg-gradient-to-br ${RISK[g].grad} to-transparent` : 'border-line/70 bg-panel/70 hover:border-line'}`}>
              <div className="flex items-center justify-between"><RiskBadge group={g} /><span className="text-xs text-muted">{x.count} shares</span></div>
              <p className="mt-3 text-sm leading-relaxed text-muted">{MEANS[g]}</p>
              <dl className="mt-4 grid grid-cols-2 gap-x-3 gap-y-2 text-sm">
                <dt className="text-muted">Typical yearly swing</dt><dd className="num text-right font-semibold">{x.typical_yearly_swing_pct ?? '-'}%</dd>
                <dt className="text-muted">Typical worst fall</dt><dd className="num text-right font-semibold text-bad">{pct(x.typical_worst_fall_pct, 0)}</dd>
                <dt className="text-muted">Follows the Nifty</dt><dd className="num text-right font-semibold">{x.typical_beta ?? '-'}x</dd>
                <dt className="text-muted">Typical last month</dt><dd className={`num text-right font-semibold ${sgn(x.typical_1m_pct)}`}>{pct(x.typical_1m_pct)}</dd>
                {t && <><dt className="text-muted">Today</dt><dd className="num text-right font-semibold"><span className="text-good">{t.up}↑</span> <span className="text-bad">{t.down}↓</span> <span className={sgn(t.mid)}>{pct(t.mid, 2)}</span></dd></>}
              </dl>
            </button>
          )
        })}
      </div>

      <Card title={`${RISK[level].label}: ${rows.length} shares`}
        note="Click a column to sort. Yearly swing = volatility; worst fall = the deepest drop from a high in the past year; 'follows Nifty' 1.5x = moves about 1.5% when the Nifty moves 1%. W = in today's Watch 10, WK = in the Week watch.">
        <label className="mb-3 flex w-72 items-center gap-2 rounded-full border border-line bg-panel/80 px-3 py-1.5 text-sm">
          <Search size={15} className="text-muted" />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search symbol or industry" className="w-full bg-transparent outline-none placeholder:text-muted" />
        </label>
        <div className="overflow-auto rounded-xl border border-line/70" style={{ maxHeight: 620 }}>
          <table className="w-full text-sm">
            <thead className="sticky top-0 z-10 bg-panel-2/95 text-xs uppercase tracking-wide text-muted backdrop-blur">
              <tr>{cols.map(([k, l]) => (
                <th key={k} onClick={() => setSort((s) => ({ key: k, dir: s.key === k ? -s.dir : (k === 'rank' || k === 'symbol' ? 1 : -1) }))}
                  className="cursor-pointer whitespace-nowrap px-3 py-2 text-left font-medium hover:text-ink">{l}{sort.key === k ? (sort.dir > 0 ? ' ↑' : ' ↓') : ''}</th>
              ))}</tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.symbol} className="border-t border-line/60 hover:bg-accent/5">
                  {cols.map(([k]) => (
                    <td key={k} className="num whitespace-nowrap px-3 py-2">
                      {k === 'symbol' ? (
                        <span className="flex items-center gap-1.5"><b>{r.symbol}</b>
                          {watch.has(r.symbol) && <span className="rounded bg-warn/15 px-1 text-[10px] font-bold text-warn" title="In today's Watch 10">W</span>}
                          {week.has(r.symbol) && <span className="rounded bg-cyan/15 px-1 text-[10px] font-bold text-cyan" title="In the Week watch 10">WK</span>}
                          {r.held_by?.length > 0 && <span className="rounded bg-accent/15 px-1 text-[10px] font-bold text-accent" title={`Held by: ${r.held_by.join(', ')}`}>BOOK</span>}
                        </span>
                      ) : k === 'industry' ? <span className="text-muted">{r.industry || '-'}</span> : fmt(k, r[k])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Honest>
        Risk levels use only the past year up to {d.day}: 40% how much the price swings, 25% how much it follows the Nifty, 25% its worst fall,
        10% how little it trades. The same recipe kept Low &lt; Medium &lt; High in every year when tested on Nifty 50 shares; on these 500 it has not
        been tested separately. A Low-risk share can still fall hard. Nothing here says what to buy or sell.
      </Honest>
    </>
  )
}
