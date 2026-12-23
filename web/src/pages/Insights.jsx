// Insights.jsx - "Daily insights" and "Monthly letter".
// Daily: what the market did at the close, where (industries), and why each big mover moved
// (market part, industry part, own part). Facts from NSE data only: no tips, no forecasts.
// Monthly: the letter to partners (8 sections), with a print-ready page for PDF.
// Data: /api/insights?day= and /api/letter?month= (written by "Update data" / step20_reports.py).
import { useMemo, useState } from 'react'
import { FileText, Printer } from 'lucide-react'
import { Link } from 'react-router-dom'
import { pct, useApi } from '../api'
import { Async, Card, Honest, Page, RiskBadge, Segmented, Stat, Table } from '../components/ui'
import BuildReports, { useReportsVersion } from '../components/BuildReports'

const sgn = (v) => (v == null ? 'text-muted' : v > 0 ? 'text-good' : v < 0 ? 'text-bad' : '')
const P = (v) => <span className={sgn(v)}>{pct(v, 2)}</span>
const WHY = {
  'company-specific move': 'bg-violet/15 text-violet ring-violet/30',
  'whole industry moved': 'bg-cyan/15 text-cyan ring-cyan/30',
  'moved with the market': 'bg-panel-2 text-muted ring-line',
}
const btn = 'inline-flex items-center gap-1.5 rounded-full border border-line bg-panel/80 px-4 py-1.5 text-sm font-semibold hover:border-accent/60'

export default function Insights() {
  const [tab, setTab] = useState('daily')
  return (
    <Page
      title="Today"
      subtitle="What the market did today and why, measured from NSE's own data; and the monthly letter on the momentum paper books. Facts only: nothing here says what to buy or sell."
      actions={<div className="flex flex-col items-end gap-2"><BuildReports /><Link to="/by-risk" className="text-sm text-muted hover:text-ink">Stocks by risk →</Link></div>}
    >
      <Segmented value={tab} onChange={setTab} options={[{ value: 'daily', label: 'Daily insights' }, { value: 'letter', label: 'Monthly letter' }]} />
      {tab === 'daily' ? <Daily /> : <Letter />}
    </Page>
  )
}

function Daily() {
  const v = useReportsVersion()
  const [day, setDay] = useState('')
  const st = useApi(`/api/insights?v=${v}${day ? `&day=${day}` : ''}`)
  return (
    <Async state={st} text="Loading the day's insights...">
      {(d) => (d.ready ? <Day d={d} setDay={setDay} /> : <Card title="No insights yet">{d.reason}</Card>)}
    </Async>
  )
}

function Day({ d, setDay }) {
  const n = d.nifty, b = d.breadth
  const md = `/api/reports/file/reports/insights_${d.day}.md`
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <label className="flex items-center gap-2 text-sm text-muted">
          Day
          <select value={d.day} onChange={(e) => setDay(e.target.value)} className="rounded-full border border-line bg-panel px-3 py-1.5 text-ink">
            {(d.days?.length ? d.days : [d.day]).map((x) => <option key={x} value={x}>{x}</option>)}
          </select>
        </label>
        <a href={md} target="_blank" rel="noreferrer" className={btn}><FileText size={15} /> Text version</a>
      </div>

      <Card title={`What happened and why: ${d.day}`} note={d.universe}>
        <div className="space-y-2 text-[15px] leading-relaxed">{d.story.map((s, i) => <p key={i}>{s}</p>)}</div>
      </Card>

      <div className="grid gap-4 md:grid-cols-4">
        <Stat label="Nifty 50" value={P(n.day_pct)} sub={`week ${pct(n.week_pct, 2)} · month ${pct(n.month_pct, 2)}`} />
        <Stat label="Up / down" value={`${b.up} / ${b.down}`} sub={`middle share ${pct(b.median_move_pct, 2)}`} subClass={sgn(b.median_move_pct)} />
        <Stat label="Above 50-day average" value={`${b.above_50d_avg_pct ?? '-'}%`} sub={`${b.above_50d_avg_5d_ago_pct ?? '-'}% five sessions ago`} />
        <Stat label="52-week highs / lows" value={`${b.new_52w_highs} / ${b.new_52w_lows}`} sub={`${b.up_3pct_or_more} up 3%+, ${b.down_3pct_or_more} down 3%+`} />
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <WatchCard w={d.watch} kind="day" />
        <WatchCard w={d.week_watch} kind="week" />
      </div>

      {d.themes && <Themes t={d.themes} />}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Trend" note="Where the index and the 500 stand against their own averages.">
          <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed">{d.trend.map((t, i) => <li key={i}>{t}</li>)}</ul>
        </Card>
        <Card title="Risk notes" note="Rule-based readings of the day. They describe, they do not predict.">
          <ul className="list-disc space-y-1.5 pl-5 text-sm leading-relaxed">{d.risk_notes.map((t, i) => <li key={i}>{t}</li>)}</ul>
        </Card>
      </div>

      <Card title="Industries" note="Day = the middle share of each industry. Beyond market = what is left after each share's usual reaction to the Nifty.">
        <Table maxHeight={420} rows={d.sectors.all} columns={[
          { key: 'industry', label: 'Industry', render: (v) => <b>{v}</b> },
          { key: 'shares', label: 'Shares', align: 'right' },
          { key: 'day_pct', label: 'Day', align: 'right', render: P },
          { key: 'week_pct', label: 'Week', align: 'right', render: P },
          { key: 'beyond_market_pct', label: 'Beyond market', align: 'right', render: P },
          { key: 'up', label: 'Up', align: 'right', render: (v, r) => `${v} of ${r.shares}` },
        ]} />
      </Card>

      <div className="grid gap-6">
        <Card title="Biggest gainers"><Movers rows={d.gainers} /></Card>
        <Card title="Biggest losers"><Movers rows={d.losers} /></Card>
      </div>

      <div className="grid gap-6 2xl:grid-cols-2">
        <Card title="Gap up at the open (1% or more)" note="Gap kept = how much of the opening gap was still there at the close."><Movers rows={d.gap_up} gap /></Card>
        <Card title="Gap down at the open (1% or more)" note="Gap kept = how much of the opening gap was still there at the close."><Movers rows={d.gap_down} gap /></Card>
      </div>

      <Card title="Unusual volume" note="Traded value at least 3 times its 20-day median. Heavy trading says many people acted; it does not say which way the next move goes.">
        <Movers rows={d.volume_spikes} />
      </Card>

      <Card title="Momentum leaders today">
        <p className="text-sm">The current top {d.momentum_leaders.top20_count} by 12-1 momentum: middle share {P(d.momentum_leaders.top20_median_pct)},
          {' '}{d.momentum_leaders.top20_up} up ({d.momentum_leaders.vs_all_points == null ? '-' : `${d.momentum_leaders.vs_all_points > 0 ? '+' : ''}${d.momentum_leaders.vs_all_points}`} points vs all shares).</p>
        {(d.new_highs?.length > 0 || d.new_lows?.length > 0) && (
          <p className="mt-2 text-sm text-muted">New 52-week highs: {d.new_highs.join(', ') || 'none'}. New lows: {d.new_lows.join(', ') || 'none'}.</p>
        )}
      </Card>

      <News n={d.news} />

      {d.all?.length > 0 && <AllShares rows={d.all} />}

      <Honest>How "why" is measured: market part = the share's beta x the Nifty's move; industry part = the middle move of its industry peers beyond the market; own part = the rest. The largest part pushing the same way as the move names it. A label measures; it does not prove a cause, and it is not a tip.</Honest>
    </>
  )
}

// Risk level of each share, from the 500-stock screen of the same close (Day 23).
function useRiskMap() {
  const v = useReportsVersion()
  const st = useApi(`/api/screen500?v=${v}`)
  return useMemo(() => Object.fromEntries((st.data?.rows || []).filter((x) => x.risk).map((x) => [x.symbol, x.risk])), [st.data])
}

function WatchCard({ w, kind }) {
  const risk = useRiskMap()
  if (!w) return null
  const g = kind === 'day' ? w.graded_yesterday : w.graded_last_week
  return (
    <Card title={kind === 'day' ? `Watch 10 for the next session` : `Week watch 10 (next 5 sessions)`}
      note={`${w.rule} Untested rule written ${w.written_on}; graded live.`}>
      {w.rows.length ? (
        <ol className="space-y-1.5 text-sm">
          {w.rows.map((r, i) => (
            <li key={r.symbol} className="flex flex-wrap items-baseline gap-x-2">
              <span className="w-5 text-right text-muted">{i + 1}.</span>
              <b>{r.symbol}</b>
              {risk[r.symbol] && <RiskBadge group={risk[r.symbol]} />}
              <span className="text-xs text-muted">{r.industry || ''}</span>
              <span className="text-xs">{r.why_listed}</span>
            </li>
          ))}
        </ol>
      ) : <p className="text-sm text-muted">No share met the rule at this close.</p>}
      <div className="mt-4 rounded-xl border border-line/70 bg-panel-2/40 p-3 text-xs leading-relaxed">
        {g ? (
          <p>Previous list ({g.list_day}) on {g.graded_on}: average <span className={sgn(g.avg_pct)}>{pct(g.avg_pct, 2)}</span> vs
            the middle share {pct(g.median_share_pct, 2)} → <b className={sgn(g.edge_pts)}>{g.edge_pts > 0 ? '+' : ''}{g.edge_pts} points</b>,
            {' '}{g.beat_median} of {g.shares} beat the middle share.</p>
        ) : <p>No earlier list to grade yet.</p>}
        {w.score && <p className="mt-1 text-warn">{w.score.verdict}{w.score.days > 0 && w.score.avg_edge_pts != null ? ` Average so far ${w.score.avg_edge_pts > 0 ? '+' : ''}${w.score.avg_edge_pts} points over ${w.score.days}.` : ''}</p>}
        <p className="mt-1 text-muted">{w.not_tested}</p>
      </div>
    </Card>
  )
}

function Themes({ t }) {
  const [grp, setGrp] = useState('Key')
  const all = [...t.indices, ...t.etfs]
  const groups = ['Key', ...Array.from(new Set(all.map((x) => x.group)))]
  const KEY = ['Sector', 'Banks and finance', 'PSU / government', 'Gold ETFs', 'Silver ETFs', 'Volatility']
  const rows = all.filter((x) => (grp === 'Key' ? KEY.includes(x.group) : x.group === grp))
    .sort((a, b) => (b.week_pct ?? -999) - (a.week_pct ?? -999))
  return (
    <Card title="Themes: sectors, PSU, banks, gold and silver" note="NSE's own index closes and the most-traded gold and silver ETFs. Sorted by the 5-session move.">
      <ul className="mb-4 list-disc space-y-1 pl-5 text-sm leading-relaxed">{t.lines.map((l, i) => <li key={i}>{l}</li>)}</ul>
      <div className="mb-3 flex flex-wrap gap-2">
        {groups.map((g) => (
          <button key={g} onClick={() => setGrp(g)} className={`rounded-full px-3 py-1 text-xs font-semibold ${grp === g ? 'bar-accent text-white' : 'border border-line text-muted hover:text-ink'}`}>{g}</button>
        ))}
      </div>
      <Table maxHeight={420} rows={rows} columns={[
        { key: 'name', label: 'Index or ETF', render: (v) => <b>{v}</b> },
        { key: 'group', label: 'Group', render: (v) => <span className="text-xs text-muted">{v}</span> },
        { key: 'day_pct', label: 'Day', align: 'right', render: P },
        { key: 'week_pct', label: '5 sessions', align: 'right', render: P },
        { key: 'month_pct', label: '~Month', align: 'right', render: P },
      ]} />
    </Card>
  )
}

function AllShares({ rows }) {
  const [q, setQ] = useState('')
  const [sort, setSort] = useState({ key: 'day_pct', dir: -1 })
  const shown = useMemo(() => {
    const qq = q.trim().toUpperCase()
    const r = rows.filter((x) => !qq || x.symbol.includes(qq) || (x.industry || '').toUpperCase().includes(qq) || (x.label || '').toUpperCase().includes(qq))
    return [...r].sort((a, b) => {
      const x = a[sort.key], y = b[sort.key]
      if (x == null) return 1
      if (y == null) return -1
      return (typeof x === 'string' ? x.localeCompare(y) : x - y) * sort.dir
    })
  }, [rows, q, sort])
  const cols = [['symbol', 'Share'], ['industry', 'Industry'], ['day_pct', 'Day'], ['gap_pct', 'Gap'], ['open_to_close_pct', 'Open→close'],
    ['week_pct', 'Week'], ['traded_vs_20d', 'Volume'], ['label', 'Why'], ['own_part_pct', 'Own part'], ['momentum_rank', 'Mom rank']]
  const fmt = (k, v) => (v == null ? '-' : k.endsWith('_pct') ? <span className={sgn(v)}>{pct(v, 2)}</span> : k === 'traded_vs_20d' ? `${v}x` : v)
  return (
    <Card title={`Every share today (${rows.length})`} note="The whole list, not only the extremes. Search a symbol, industry or label (e.g. 'industry'); click a column to sort.">
      <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search symbol, industry or why"
        className="mb-3 w-72 rounded-full border border-line bg-panel/80 px-4 py-1.5 text-sm outline-none placeholder:text-muted" />
      <div className="overflow-auto rounded-xl border border-line/70" style={{ maxHeight: 560 }}>
        <table className="w-full text-sm">
          <thead className="sticky top-0 z-10 bg-panel-2/95 text-xs uppercase tracking-wide text-muted backdrop-blur">
            <tr>{cols.map(([k, l]) => (
              <th key={k} onClick={() => setSort((s) => ({ key: k, dir: s.key === k ? -s.dir : -1 }))}
                className="cursor-pointer whitespace-nowrap px-3 py-2 text-left font-medium hover:text-ink">{l}{sort.key === k ? (sort.dir > 0 ? ' ↑' : ' ↓') : ''}</th>
            ))}</tr>
          </thead>
          <tbody>{shown.map((r) => (
            <tr key={r.symbol} className="border-t border-line/60 hover:bg-accent/5">
              {cols.map(([k]) => <td key={k} className={`num whitespace-nowrap px-3 py-1.5 ${k === 'symbol' ? 'font-semibold' : ''}`}>{fmt(k, r[k])}</td>)}
            </tr>
          ))}</tbody>
        </table>
      </div>
    </Card>
  )
}

function News({ n }) {
  if (!n) return (
    <Card title="Filings and headlines near the moves" note="Exchange filings (NSE) and newspaper headlines, tagged to shares.">
      <p className="text-sm text-muted">No news for this day yet. It is read when the reports are built on the laptop (it needs the internet).</p>
    </Card>
  )
  const H = ({ h }) => (
    <li className="text-sm leading-relaxed">
      <span className={`mr-2 rounded px-1.5 py-0.5 text-xs font-semibold ${h.kind === 'filing' ? 'bg-good/15 text-good' : 'bg-panel-2 text-muted'}`}>{h.kind === 'filing' ? 'Filing' : 'News'}</span>
      {h.link ? <a href={h.link} target="_blank" rel="noreferrer" className="hover:text-accent hover:underline">{h.title}</a> : h.title}
      <span className="ml-2 text-xs text-muted">{h.source}{h.published ? `, ${h.published.slice(11, 16)}` : ''}</span>
    </li>
  )
  return (
    <Card title="Filings and headlines near the moves" note="From the previous close (3:30 PM) to this close. A headline near a move is a clue, not proof of the cause. Click to read it on the publisher's site.">
      <div className="space-y-1 text-sm">{n.lines.map((l, i) => <p key={i}>{l}</p>)}</div>
      {n.movers_with_news.map((m) => (
        <div key={m.symbol} className="mt-4">
          <p className="font-semibold">{m.symbol} <span className={sgn(m.day_pct)}>{pct(m.day_pct, 2)}</span> <span className="text-xs font-normal text-muted">{m.label}</span></p>
          <ul className="mt-1 space-y-1 pl-1">{m.headlines.map((h, i) => <H key={i} h={h} />)}</ul>
        </div>
      ))}
      {n.top?.length > 0 && (
        <details className="mt-4" open={!n.movers_with_news.length}>
          <summary className="cursor-pointer text-sm font-semibold">Filings and headlines naming a share on our list ({n.tagged})</summary>
          <ul className="mt-2 space-y-1">{n.top.map((h, i) => <H key={i} h={{ ...h, title: `${h.symbols.join(', ')}: ${h.title}${h.summary ? ` (${h.summary.slice(0, 120)})` : ''}` }} />)}</ul>
        </details>
      )}
      {Object.entries(n.catalysts || {}).map(([cat, xs]) => (
        <details key={cat} className="mt-4">
          <summary className="cursor-pointer text-sm font-semibold">{cat} ({xs.length})</summary>
          <ul className="mt-2 space-y-1">{xs.map((h, i) => <H key={i} h={{ ...h, title: `${h.symbols.join(', ')}: ${h.title}` }} />)}</ul>
        </details>
      ))}
    </Card>
  )
}

function Movers({ rows, gap }) {
  return (
    <Table maxHeight={460} rows={rows} empty="None today." columns={[
      { key: 'symbol', label: 'Share', render: (v, r) => <span><b>{v}</b>{r.industry && <span className="block text-xs text-muted">{r.industry}</span>}</span> },
      { key: 'day_pct', label: 'Day', align: 'right', render: P },
      { key: 'gap_pct', label: 'Gap', align: 'right', render: P },
      { key: 'open_to_close_pct', label: 'Open→close', align: 'right', render: P },
      ...(gap ? [{ key: 'gap_kept_pct', label: 'Gap kept', align: 'right', render: (v) => (v == null ? '-' : `${v}%`) }] : []),
      { key: 'traded_vs_20d', label: 'Volume', align: 'right', render: (v) => (v == null ? '-' : `${v}x`) },
      { key: 'label', label: 'Why', render: (v, r) => (
        <span title={`market ${pct(r.market_part_pct, 2)} · industry ${pct(r.sector_part_pct, 2)} · own ${pct(r.own_part_pct, 2)}`}
          className={`whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ${WHY[v] || ''}`}>{v}</span>
      ) },
      { key: 'own_part_pct', label: 'Mkt / ind / own', align: 'right', render: (v, r) => (
        <span className="whitespace-nowrap text-xs">{pct(r.market_part_pct, 1)} / {pct(r.sector_part_pct, 1)} / {pct(v, 1)}</span>
      ) },
      { key: 'momentum_rank', label: 'Mom rank', align: 'right', render: (v) => v ?? '-' },
    ]} />
  )
}

function Letter() {
  const v = useReportsVersion()
  const [month, setMonth] = useState('')
  const st = useApi(`/api/letter?v=${v}${month ? `&month=${month}` : ''}`)
  return (
    <Async state={st} text="Loading the letter...">
      {(L) => (L.ready ? (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <label className="flex items-center gap-2 text-sm text-muted">
              Month
              <select value={L.month} onChange={(e) => setMonth(e.target.value)} className="rounded-full border border-line bg-panel px-3 py-1.5 text-ink">
                {(L.months?.length ? L.months : [L.month]).map((x) => <option key={x} value={x}>{x}</option>)}
              </select>
            </label>
            <div className="flex gap-2">
              <a href={`/api/reports/file/reports/letter_${L.month}.html`} target="_blank" rel="noreferrer" className={btn}><Printer size={15} /> Print / PDF</a>
              <a href={`/api/reports/file/reports/letter_${L.month}.md`} target="_blank" rel="noreferrer" className={btn}><FileText size={15} /> Text</a>
            </div>
          </div>
          {!L.complete && <Honest>The month is not over: this is a draft, marked to {L.last_day}. The final letter is written after the month's last close.</Honest>}
          <article className="glass mx-auto max-w-3xl rounded-2xl border border-line/70 px-8 py-8 font-serif">
            <h2 className="text-2xl font-bold">Letter to partners: {L.month}</h2>
            <p className="mt-1 text-sm italic text-muted">Paper books marked to {L.last_day}.</p>
            {L.sections.map((s, i) => (
              <section key={s.title} className="mt-7">
                <h3 className="border-b border-line pb-1 text-lg font-bold">{i + 1}. {s.title}</h3>
                {['What we will not do', 'Mistakes and surprises', 'Risks'].includes(s.title) ? (
                  <ul className="mt-3 list-disc space-y-2 pl-5 leading-relaxed">{s.paragraphs.map((p, k) => <li key={k}>{p}</li>)}</ul>
                ) : s.paragraphs.map((p, k) => <p key={k} className="mt-3 leading-relaxed">{p}</p>)}
                {s.table && (
                  <div className="mt-3 overflow-auto font-sans">
                    <table className="w-full text-sm">
                      <thead><tr>{s.table.head.map((h) => <th key={h} className="border-b border-line px-2 py-1.5 text-left text-xs uppercase text-muted">{h}</th>)}</tr></thead>
                      <tbody>{s.table.rows.map((r, k) => <tr key={k}>{r.map((c, j) => <td key={j} className="num border-b border-line/50 px-2 py-1.5">{c}</td>)}</tr>)}</tbody>
                    </table>
                  </div>
                )}
              </section>
            ))}
            <p className="mt-8 border-t border-line pt-3 text-xs text-muted">Paper trading of frozen research rules. Not investment advice. Nothing here places an order.</p>
          </article>
        </>
      ) : <Card title="No letter yet">{L.reason}</Card>)}
    </Async>
  )
}
