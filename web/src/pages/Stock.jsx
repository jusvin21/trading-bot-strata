// Stock.jsx - one stock in depth: candles + moving averages, the analysts' reasons,
// its risk profile and fundamentals. The address (/stock/TCS) decides which stock.
// REACT IDEA: useParams reads :symbol from the address; useNavigate changes it.
import { useMemo } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { num, pct, rs, tone, useApi } from '../api'
import Chart, { COLORS } from '../components/Chart'
import { Async, Card, Page, RiskBadge, ScoreBar, Stat } from '../components/ui'

export default function Stock() {
  const { symbol } = useParams()
  const nav = useNavigate()
  const list = useApi('/api/stocks')
  const st = useApi(`/api/stocks/${symbol}`)
  return (
    <Page
      title={symbol}
      subtitle="Daily candles with the 20, 50 and 200-day moving averages. Hover the chart to read any day."
      actions={list.data && (
        <select value={symbol} onChange={(e) => nav(`/stock/${e.target.value}`)}
          className="rounded-full border border-accent/40 bg-panel px-4 py-2 text-sm font-semibold outline-none focus:border-accent">
          {list.data.map((s) => <option key={s.symbol} value={s.symbol}>{s.symbol} ({s.group})</option>)}
        </select>
      )}
    >
      <Async state={st} text={`Loading ${symbol}...`}>{(d) => <Detail d={d} />}</Async>
    </Page>
  )
}

function Detail({ d }) {
  const last = d.candles[d.candles.length - 1]
  const prev = d.candles[d.candles.length - 2]
  const chg = (last.close / prev.close - 1) * 100
  const price = useMemo(() => [
    { type: 'candles', title: 'Close', color: '#efefef', data: d.candles },
    { type: 'line', title: 'SMA 20', color: COLORS.sma20, width: 1, data: d.lines.sma20 },
    { type: 'line', title: 'SMA 50', color: COLORS.sma50, width: 1, data: d.lines.sma50 },
    { type: 'line', title: 'SMA 200', color: COLORS.sma200, width: 2, data: d.lines.sma200 },
    { type: 'histogram', color: COLORS.volume, scale: 'vol', data: d.candles.map((c) => ({ time: c.time, value: c.volume })) },
  ], [d])
  const rel = useMemo(() => [
    { type: 'line', title: d.symbol, color: COLORS.bot, data: d.relative.stock },
    { type: 'line', title: 'Nifty 50', color: COLORS.nifty, dashed: true, data: d.relative.nifty },
  ], [d])
  const r = d.risk, f = d.fundamentals

  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label={`Close on ${d.as_of}`} value={rs(last.close, 2)} sub={pct(chg, 2)} subClass={tone(chg)} />
        <Stat label="Bot signal today" value={d.signal ? 'BUY / HOLD' : 'OUT'} sub={`panel score ${num(d.panel_score)}`} />
        <Stat label="Risk group" value={r ? <RiskBadge group={r.group} /> : '-'} sub={r && `risk score ${num(r.risk_score, 0)} / 100`} />
        <Stat label="Volatility (1 yr)" value={r ? `${num(r.volatility * 100, 0)}%` : '-'} sub={r && `beta ${num(r.beta)}`} />
      </div>

      <Card><Chart series={price} height={420} /></Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="What each analyst says today">
          <ul className="space-y-4">
            {d.analysts.map((a) => (
              <li key={a.name}>
                <div className="mb-1 flex justify-between text-sm"><b>{a.name}</b><span className="num">{num(a.score)}</span></div>
                <ScoreBar score={a.score} />
                <p className="mt-1 text-xs text-muted">{a.reason}</p>
              </li>
            ))}
          </ul>
        </Card>
        <Card title="Stock vs Nifty 50" note="Both start at 100 on the first day shown, so you compare growth, not price.">
          <Chart series={rel} height={260} />
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {r && (
          <Card title="Risk profile (last 252 trading days)">
            <dl className="num grid grid-cols-2 gap-3 text-sm">
              <div><dt className="text-xs text-muted">Volatility</dt><dd>{num(r.volatility * 100, 1)}% a year</dd></div>
              <div><dt className="text-xs text-muted">Beta vs Nifty</dt><dd>{num(r.beta)}</dd></div>
              <div><dt className="text-xs text-muted">Worst fall from a peak</dt><dd className="text-bad">{pct(r.max_drawdown * 100, 1)}</dd></div>
              <div><dt className="text-xs text-muted">Traded per day (3 months)</dt><dd>₹{num(r.traded_value_cr, 0)} crore</dd></div>
              <div><dt className="text-xs text-muted">Usual 1-month swing</dt><dd>±{num(r.monthly_sigma * 100, 1)}%</dd></div>
            </dl>
          </Card>
        )}
        <Card title="Fundamentals" note="Today's snapshot only. Never used in backtests (that would be lookahead bias).">
          {f ? (
            <dl className="num grid grid-cols-2 gap-3 text-sm">
              <div><dt className="text-xs text-muted">P/E</dt><dd>{num(f.pe, 1)}</dd></div>
              <div><dt className="text-xs text-muted">ROE</dt><dd>{f.roe == null ? '-' : pct(f.roe * 100, 1, false)}</dd></div>
              <div><dt className="text-xs text-muted">Debt / equity</dt><dd>{f.debt_to_equity == null ? '-' : `${num(f.debt_to_equity, 0)}%`}</dd></div>
              <div><dt className="text-xs text-muted">Earnings growth</dt><dd className={tone(f.earnings_growth)}>{f.earnings_growth == null ? '-' : pct(f.earnings_growth * 100, 1)}</dd></div>
              <div><dt className="text-xs text-muted">Market cap</dt><dd>₹{Number(f.market_cap_cr || 0).toLocaleString('en-IN', { maximumFractionDigits: 0 })} cr</dd></div>
              <div><dt className="text-xs text-muted">Sector</dt><dd>{f.sector || '-'}</dd></div>
            </dl>
          ) : <p className="text-sm text-muted">No fundamentals saved. Run <code>python step2_get_data.py fundamentals</code>.</p>}
        </Card>
      </div>
    </>
  )
}
