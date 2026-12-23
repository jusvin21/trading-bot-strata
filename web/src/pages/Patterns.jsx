// Patterns.jsx - "when oil rises, who gains and who loses?" measured on 5 years of prices.
import { useMemo } from 'react'
import { num, pct, tone, useApi } from '../api'
import Chart, { COLORS } from '../components/Chart'
import StockLink from '../components/StockLink'
import Term from '../components/Term'
import { Async, Card, Honest, Page } from '../components/ui'

export default function Patterns() {
  const st = useApi('/api/patterns')
  return (
    <Page title="Patterns: what outside forces move each stock"
      subtitle="Measured, not assumed. For each force we ask: in weeks when it rose 1%, how much more (or less) than the market did each stock move?">
      <Async state={st} text="Measuring 49 stocks against 4 forces...">
        {(d) => !d.ready ? <Card>{d.note}</Card> : (
          <>
            <Honest>{d.method} With 49 stocks, about 2 or 3 links per force look real by pure luck, so a force only counts if it beats that and holds in both halves.</Honest>
            {d.factors.map((f) => <Factor key={f.factor} f={f} />)}
            <p className="text-xs text-muted">Learn: <Term id="factor_sensitivity" />, <Term id="t_stat" />, <Term id="correlation" />, <Term id="exporter_importer" />. Data to {d.as_of}.</p>
          </>
        )}
      </Async>
    </Page>
  )
}

// Decoration only: each outside force gets its own colour and emoji.
const LOOK = { oil: ['#fb923c', '🛢️'], usdinr: ['#22d3ee', '💱'], nasdaq: ['#a78bfa', '💻'], gold: ['#fbbf24', '🪙'] }

function Factor({ f }) {
  const [color, emoji] = LOOK[f.factor] || [COLORS.bot, '📈']
  const s = f.stats
  const real = s.stable
  const shown = f.stocks.filter((x) => x.status !== 'none')
  const max = Math.max(...shown.map((x) => Math.abs(x.beta)), 0.01)
  const series = useMemo(() => [{ type: 'line', title: `${f.label} (start = 100)`, color, data: f.series }], [f, color])
  return (
    <Card>
      <div className="flex flex-wrap items-baseline justify-between gap-3">
        <h2 className="flex items-center gap-3 text-xl font-bold">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl text-xl" style={{ background: `${color}22`, boxShadow: `0 0 20px ${color}33` }}>{emoji}</span>
          {f.label} <span className="text-xs font-normal text-muted">({f.ticker})</span>
        </h2>
        <span className={`rounded-full px-3 py-1 text-xs font-semibold ${real ? 'bg-good/15 text-good ring-1 ring-good/40' : 'bg-panel-2 text-muted'}`}>
          {real ? '✓ Real, stable pattern' : '✗ Mostly luck: not shown on cards'}
        </span>
      </div>
      <p className="mt-1 text-sm text-muted">
        {num(s.clear_full, 0)} of 49 stocks show a clear link (luck alone gives about {num(s.expected_by_luck, 1)}).
        First half vs second half agreement: {num(s.corr_first_vs_second, 2)} (1 = perfect, 0 = none).
        {' '}{f.label} moved <b className={tone(f.move_3m_pct)}>{pct(f.move_3m_pct)}</b> in the last 3 months.
      </p>
      <div className="mt-4 grid gap-6 lg:grid-cols-[1fr_1fr]">
        <div>
          <div className="mb-2 text-xs text-muted">Last 52 weeks</div>
          <Chart series={series} height={200} />
        </div>
        <div className={real ? '' : 'opacity-60'}>
          <div className="mb-2 text-xs text-muted">Stocks with a link that held in both halves ({real ? 'clear' : 'possible, treat with caution'})</div>
          {shown.length ? (
            <ul className="space-y-1.5">
              {shown.map((x) => {
                const w = (Math.abs(x.beta) / max) * 45
                return (
                  <li key={x.symbol} className="grid grid-cols-[110px_1fr_70px] items-center gap-2 text-xs"
                    title={`${x.symbol}: ${x.beta > 0 ? '+' : ''}${x.beta.toFixed(2)}% per 1% ${f.label} move, t = ${x.t.toFixed(1)}`}>
                    <StockLink symbol={x.symbol} />
                    <div className="relative h-3">
                      <div className="absolute top-0 h-3 w-px bg-line" style={{ left: '50%' }} />
                      <div className={`absolute top-0 h-3 rounded-full ${x.beta > 0 ? 'bar-good' : 'bar-bad'}`}
                        style={{ left: x.beta > 0 ? '50%' : `${50 - w}%`, width: `${w}%` }} />
                    </div>
                    <span className={`num text-right ${tone(x.beta)}`}>{x.beta > 0 ? '+' : ''}{x.beta.toFixed(2)}%</span>
                  </li>
                )
              })}
            </ul>
          ) : <p className="text-sm text-muted">No stock passed both checks.</p>}
          <p className="mt-2 text-[11px] text-muted">Green: moves with {f.label.toLowerCase()}. Red: moves against it. Per 1% move, beyond the market.</p>
        </div>
      </div>
    </Card>
  )
}
