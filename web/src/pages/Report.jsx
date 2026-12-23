// Report.jsx - the 5-minute company report: one page a beginner reads top to bottom.
// Every section says where its numbers come from and how old they are.
import { useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { num, pct, rs, tone, useApi } from '../api'
import Chart, { COLORS } from '../components/Chart'
import Term from '../components/Term'
import { Async, Card, Page, RiskBadge } from '../components/ui'

const cr = (v) => (v == null ? '-' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: 0 }))

export default function Report() {
  const { symbol } = useParams()
  const nav = useNavigate()
  const list = useApi('/api/stocks')
  const st = useApi(`/api/report/${encodeURIComponent(symbol)}`)
  return (
    <Page
      title={st.data?.company?.name || symbol}
      subtitle={`5-minute report on ${symbol}. Read top to bottom; every number says where it came from.`}
      actions={list.data && (
        <select value={symbol} onChange={(e) => nav(`/report/${encodeURIComponent(e.target.value)}`)}
          className="rounded-full border border-accent/40 bg-panel px-4 py-2 text-sm font-semibold outline-none focus:border-accent">
          {list.data.map((s) => <option key={s.symbol} value={s.symbol}>{s.symbol}</option>)}
        </select>
      )}
    >
      <Async state={st} text={`Writing the report on ${symbol}...`}>{(d) => <Body d={d} />}</Async>
    </Page>
  )
}

// Section numbers cycle through four gradients so the long page has rhythm.
const BADGE = ['bg-gradient-to-br from-accent to-violet', 'bg-gradient-to-br from-violet to-pink', 'bg-gradient-to-br from-cyan to-accent', 'bg-gradient-to-br from-pink to-warn']

function Section({ n, title, source, children }) {
  return (
    <Card>
      <div className="mb-4 flex items-center gap-3">
        <span className={`num font-display flex h-9 w-9 items-center justify-center rounded-xl text-sm font-bold text-white shadow-lg ${BADGE[(n - 1) % 4]}`}>{String(n).padStart(2, '0')}</span>
        <h2 className="text-lg font-bold">{title}</h2>
      </div>
      {children}
      {source && <p className="mt-3 text-[11px] text-muted">Source: {source}</p>}
    </Card>
  )
}

function firstSentences(text, n = 2, cap = 320) {
  if (!text) return ''
  const parts = text.match(/[^.!?]+[.!?]+(\s|$)/g) || [text]
  let out = parts.slice(0, n).join('').trim()
  if (out.length > cap) {
    const cut = out.slice(0, cap)
    out = cut.slice(0, cut.lastIndexOf(' ')).replace(/[,;:]$/, '') + '…'
  }
  return out
}

const band = (v, good, bad, higherBetter = true) => {
  if (v == null) return 'text-muted'
  const ok = higherBetter ? v >= good : v <= good
  const poor = higherBetter ? v < bad : v > bad
  return ok ? 'text-good' : poor ? 'text-bad' : 'text-warn'
}

function Body({ d }) {
  const [more, setMore] = useState(false)
  const c = d.company, v = d.verdict, val = d.valuation, s = d.strength, r = d.risk
  const price = useMemo(() => [
    { type: 'line', title: 'Close', color: COLORS.bot, data: d.price.close },
    { type: 'line', title: '50-day avg', color: COLORS.sma50, width: 1, data: d.price.sma50 },
    { type: 'line', title: '200-day avg', color: COLORS.sma200, width: 2, data: d.price.sma200 },
  ], [d])
  const years = d.financials.years
  const maxRev = Math.max(...years.map((y) => y.revenue_cr || 0), 1)
  const ceo = c.officers?.find((o) => (o.title || '').includes('CEO')) || c.officers?.[0]
  const fyRange = years.length ? `fiscal ${years[0].year}–${years.at(-1).year}` : ''
  const clearLinks = d.macro.filter((m) => m.status !== 'none')

  return (
    <>
      <div className="rounded-full border border-line/60 bg-panel-2/70 px-5 py-2 text-xs text-muted">
        Prices to {d.as_of} · company profile from {c.updated || '-'} · fundamentals from {d.fundamentals_updated || '-'} · {v.label}
      </div>

      <Section n={1} title="The company in brief" source={c.source}>
        <p className="text-sm leading-relaxed">{more ? c.summary : firstSentences(c.summary)}</p>
        {c.summary && c.summary.length > firstSentences(c.summary).length && (
          <button onClick={() => setMore(!more)} className="mt-1 text-xs text-accent">{more ? 'Show less' : 'Read the full description'}</button>
        )}
        <div className="mt-3 flex flex-wrap gap-2 text-xs">
          {[c.sector, c.industry, c.city].filter(Boolean).map((x) => <span key={x} className="rounded-full border border-line px-2 py-0.5 text-muted">{x}</span>)}
          {c.website && <a href={c.website} target="_blank" rel="noreferrer" className="rounded-full border border-line px-2 py-0.5 text-accent">{c.website.replace(/^https?:\/\//, '')}</a>}
        </div>
      </Section>

      <Section n={2} title="Who runs it" source={c.source}>
        {ceo && <p className="text-sm">Led by <b>{ceo.name}</b>, {ceo.title}.</p>}
        <ul className="mt-2 space-y-1 text-sm text-muted">
          {c.officers?.filter((o) => o !== ceo).map((o) => <li key={o.name}>{o.name}: {o.title}</li>)}
        </ul>
        {c.employees && <p className="mt-2 text-sm text-muted">{Number(c.employees).toLocaleString('en-IN')} employees.</p>}
      </Section>

      <Section n={3} title="The verdict" source="bot/verdict.py rules on the data above. Not a recommendation.">
        <div className="grid gap-5 md:grid-cols-[200px_1fr]">
          <div>
            <div className={`font-display text-5xl font-extrabold ${v.word === 'Strong' ? 'text-good' : v.word === 'Weak' ? 'text-bad' : 'text-warn'}`}>{v.word || '-'}</div>
            <div className="num text-sm text-muted">{v.score ?? '-'} / 100</div>
            {v.missing.length > 0 && <p className="mt-1 text-xs text-warn">Missing: {v.missing.join(', ')} (score uses the other parts)</p>}
          </div>
          <ul className="space-y-3">
            {v.checks.map((x) => (
              <li key={x.part}>
                <div className="mb-1 flex justify-between text-sm"><b>{x.part}</b><span className="num text-muted">{num(v.parts[x.part], 1)} / 25</span></div>
                <div className="h-2.5 w-full overflow-hidden rounded-full bg-panel-2">
                  <div className={`h-full rounded-full ${v.parts[x.part] >= 17.5 ? 'bar-good' : v.parts[x.part] >= 11 ? 'bar-warn' : 'bar-bad'}`} style={{ width: `${Math.max(0, Math.min(100, (v.parts[x.part] / 25) * 100))}%` }} />
                </div>
                <p className="mt-1 text-xs text-muted">{x.text}</p>
              </li>
            ))}
          </ul>
        </div>
      </Section>

      <Section n={4} title="Price story: last 2 years" source={`Daily closes to ${d.as_of} (Yahoo Finance via data/daily)`}>
        <Chart series={price} height={300} format={(x) => rs(x)} />
        <table className="num mt-4 w-full max-w-md text-sm">
          <thead className="text-xs text-muted"><tr><th className="text-left font-medium">Period</th><th className="text-right font-medium">{d.symbol}</th><th className="text-right font-medium">Nifty 50</th></tr></thead>
          <tbody>{d.price.returns.map((x) => (
            <tr key={x.period} className="border-t border-line"><td className="py-1">{x.period}</td>
              <td className={`text-right ${tone(x.stock)}`}>{pct(x.stock)}</td><td className={`text-right ${tone(x.nifty)}`}>{pct(x.nifty)}</td></tr>))}
          </tbody>
        </table>
      </Section>

      <Section n={5} title="Is the business growing?" source={`Yearly income statements, ${fyRange} (Yahoo Finance)`}>
        {years.length ? (
          <div className="grid gap-6 md:grid-cols-2">
            <div className="space-y-2">
              {years.map((y) => (
                <div key={y.fiscal_end} className="text-xs" title={`FY ending ${y.fiscal_end}`}>
                  <div className="mb-0.5 flex justify-between"><span className="text-muted">FY {y.year}</span>
                    <span className="num">Sales ₹{cr(y.revenue_cr)} cr · Profit <span className={tone(y.net_income_cr)}>₹{cr(y.net_income_cr)} cr</span></span></div>
                  <div className="h-2 rounded bg-panel-2"><div className="h-2 rounded bg-accent/70" style={{ width: `${(y.revenue_cr / maxRev) * 100}%` }} /></div>
                  <div className="mt-0.5 h-2 rounded bg-panel-2"><div className={`h-2 rounded ${y.net_income_cr >= 0 ? 'bg-good/70' : 'bg-bad/70'}`} style={{ width: `${Math.abs(y.net_income_cr / maxRev) * 100}%` }} /></div>
                </div>
              ))}
              <p className="text-[11px] text-muted">Blue = <Term id="revenue">sales</Term>, green = <Term id="net_profit">net profit</Term> (red if a loss), same scale.</p>
            </div>
            <dl className="num grid grid-cols-2 content-start gap-3 text-sm">
              <div><dt className="text-xs text-muted"><Term id="profit_margin" /></dt><dd>{d.financials.profit_margin == null ? '-' : pct(d.financials.profit_margin * 100, 1, false)}</dd></div>
              <div><dt className="text-xs text-muted"><Term id="revenue_growth" /></dt><dd className={tone(d.financials.revenue_growth)}>{d.financials.revenue_growth == null ? '-' : pct(d.financials.revenue_growth * 100)}</dd></div>
              <div><dt className="text-xs text-muted"><Term id="earnings_growth" /></dt><dd className={tone(d.financials.earnings_growth)}>{d.financials.earnings_growth == null ? '-' : pct(d.financials.earnings_growth * 100)}</dd></div>
            </dl>
          </div>
        ) : <p className="text-sm text-muted">No yearly figures saved.</p>}
      </Section>

      <Section n={6} title="Is it fairly priced?" source={`Today's snapshot; medians across the Nifty 50 stocks we track`}>
        <dl className="num grid grid-cols-2 gap-4 text-sm md:grid-cols-4">
          <div><dt className="text-xs text-muted"><Term id="pe" /></dt><dd className="text-lg">{num(val.pe, 1)}</dd>
            <dd className="text-xs text-muted">{val.sector} median {num(val.sector_pe, 1)} · Nifty median {num(val.nifty_pe, 1)}</dd></div>
          <div><dt className="text-xs text-muted"><Term id="pb" /></dt><dd className="text-lg">{num(val.pb, 1)}</dd><dd className="text-xs text-muted">Nifty median {num(val.nifty_pb, 1)}</dd></div>
          <div><dt className="text-xs text-muted"><Term id="dividend_yield" /></dt><dd className="text-lg">{val.dividend_yield == null ? '-' : `${num(val.dividend_yield, 2)}%`}</dd></div>
          <div><dt className="text-xs text-muted"><Term id="market_cap" /></dt><dd className="text-lg">₹{Number(val.market_cap_cr || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })} cr</dd></div>
        </dl>
      </Section>

      <Section n={7} title="Is it financially strong?" source="Today's snapshot (Yahoo Finance)">
        <dl className="num grid grid-cols-2 gap-4 text-sm">
          <div><dt className="text-xs text-muted"><Term id="roe" /></dt>
            <dd className={`text-lg ${band(s.roe, 0.18, 0.08)}`}>{s.roe == null ? '-' : pct(s.roe * 100, 1, false)}</dd>
            <dd className="text-xs text-muted">Green 18%+, red below 8%</dd></div>
          <div><dt className="text-xs text-muted"><Term id="debt_to_equity" /></dt>
            <dd className={`text-lg ${s.is_financial ? 'text-muted' : band(s.debt_to_equity, 50, 150, false)}`}>{s.debt_to_equity == null ? '-' : `${num(s.debt_to_equity, 0)}%`}</dd>
            <dd className="text-xs text-muted">{s.is_financial ? 'Lenders borrow by design, so this is not judged.' : 'Green below 50%, red above 150%'}</dd></div>
        </dl>
      </Section>

      <Section n={8} title="What outside forces move it" source="Our measurement: 5 years of weekly returns (step8_patterns.py). See the Patterns page for method.">
        {clearLinks.length ? (
          <ul className="space-y-2 text-sm">
            {clearLinks.map((m) => (
              <li key={m.factor}><span className={`mr-2 rounded px-1.5 py-0.5 text-[11px] ${m.status === 'clear' ? 'bg-accent/15 text-accent' : 'bg-panel-2 text-muted'}`}>{m.status}</span>{m.sentence}
                <span className="text-muted"> {m.label} moved {pct(m.move_3m_pct)} in the last 3 months.</span></li>
            ))}
          </ul>
        ) : <p className="text-sm text-muted">No clear link to oil, the rupee, US tech or gold. Its moves come from the market and its own news.</p>}
        <p className="mt-2 text-xs text-muted">Learn: <Term id="factor_sensitivity" />, <Term id="t_stat" />.</p>
      </Section>

      <Section n={9} title="Why it could grow, why it could be in danger" source="Rules in bot/verdict.py and sourced sector notes">
        <div className="grid gap-4 md:grid-cols-2">
          <div><h3 className="mb-2 text-sm font-semibold text-good">▲ Could grow</h3>
            {v.grow.length ? <ul className="list-disc space-y-1 pl-5 text-sm">{v.grow.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="text-sm text-muted">No strong growth signal in the data.</p>}</div>
          <div><h3 className="mb-2 text-sm font-semibold text-bad">▼ Could be in danger</h3>
            {v.danger.length ? <ul className="list-disc space-y-1 pl-5 text-sm">{v.danger.map((x) => <li key={x}>{x}</li>)}</ul> : <p className="text-sm text-muted">No red flag in the data.</p>}</div>
        </div>
        {v.notes.length > 0 && (
          <div className="mt-4 space-y-2">{v.notes.map((n) => (
            <div key={n.id} className="rounded-lg bg-panel-2 p-3 text-xs"><b>{n.title}.</b> {n.text} <a className="text-accent" href={n.source_url} target="_blank" rel="noreferrer">{n.source_title}</a> ({n.date})</div>))}
          </div>
        )}
      </Section>

      <Section n={10} title="How risky is it?" source="Last 252 trading days (bot/risk_groups.py)">
        {r ? (
          <dl className="num grid grid-cols-2 gap-4 text-sm md:grid-cols-5">
            <div><dt className="text-xs text-muted">Risk group</dt><dd><RiskBadge group={r.group} /></dd></div>
            <div><dt className="text-xs text-muted"><Term id="volatility" /></dt><dd>{num(r.volatility * 100, 0)}% a year</dd></div>
            <div><dt className="text-xs text-muted"><Term id="beta" /></dt><dd>{num(r.beta)}</dd></div>
            <div><dt className="text-xs text-muted"><Term id="max_drawdown" /></dt><dd className="text-bad">{pct(r.max_drawdown * 100, 0)}</dd></div>
            <div><dt className="text-xs text-muted">Typical 1-month range</dt><dd>{rs(r.last_close * (1 - r.monthly_sigma))} to {rs(r.last_close * (1 + r.monthly_sigma))}</dd></div>
          </dl>
        ) : <p className="text-sm text-muted">Not enough history.</p>}
      </Section>

      <Section n={11} title="What our bot is doing with it" source="Live paper account (data/live/state.json) and today's analyst panel">
        <p className="text-sm">
          {d.bot.held ? <b className="text-good">Holding it in the paper account. </b> : d.bot.pending.length ? <b className="text-accent">Order waiting for the next open: {d.bot.pending.map((o) => `${o.side} ${o.qty}`).join(', ')}. </b> : <span className="text-muted">Not held. </span>}
          Today's signal: <b>{d.bot.signal ? 'in (trend rules met)' : 'out'}</b>, panel score {num(d.bot.panel_score)}. <Link className="text-accent" to={`/stock/${encodeURIComponent(d.symbol)}`}>Candle chart and analysts →</Link>
        </p>
      </Section>

      <Section n={12} title="Learn 3 terms from this report">
        <div className="grid gap-3 md:grid-cols-3">
          {d.terms.map((t) => (
            <Link key={t.id} to={`/learn#${t.id}`} className="rounded-lg border border-line p-3 hover:border-accent">
              <div className="text-sm font-semibold">{t.term}</div>
              <p className="mt-1 text-xs text-muted">{t.one_line}</p>
            </Link>
          ))}
        </div>
      </Section>
    </>
  )
}
