// Backtest.jsx - replay the strategy on Jun 2022 to Nov 2025 with real costs.
// The holdout year stays locked on the server, so this page can never peek at it.
import { useMemo, useState } from 'react'
import { num, pct, rs, tone, useApi } from '../api'
import Chart, { COLORS } from '../components/Chart'
import { Async, Card, Honest, Page, Segmented, Stat, Table } from '../components/ui'

export default function Backtest() {
  const [kind, setKind] = useState('final')
  const [fast, setFast] = useState(20)
  const [slow, setSlow] = useState(200)
  const valid = fast < slow
  const st = useApi(valid ? `/api/backtest?kind=${kind}&fast=${fast}&slow=${slow}` : null)

  return (
    <Page title="Backtest" subtitle="All Nifty 50 stocks except TRENT, June 2022 to the holdout date, up to 10 stocks at once with real NSE charges and slippage.">
      <Honest>This is IN-SAMPLE: the settings were chosen by looking at this same period, so it flatters the bot. The honest numbers are on Research & holdout.</Honest>
      <div className="flex flex-wrap items-center gap-4">
        <Segmented value={kind} onChange={setKind} options={[{ value: 'final', label: 'Final bot' }, { value: 'baseline', label: 'Day 3 baseline' }]} />
        <Pick label="Fast" value={fast} set={setFast} opts={[10, 20, 30, 50]} />
        <Pick label="Slow" value={slow} set={setSlow} opts={[50, 100, 150, 200]} />
        {!valid && <span className="text-sm text-bad">Fast must be shorter than slow.</span>}
      </div>
      {valid && <Async state={st} text="Running the backtest (a few seconds)...">{(d) => <Result d={d} />}</Async>}
    </Page>
  )
}

function Pick({ label, value, set, opts }) {
  return (
    <label className="flex items-center gap-2 text-sm text-muted">
      {label}
      <select value={value} onChange={(e) => set(Number(e.target.value))}
        className="rounded-lg border border-line bg-panel px-2 py-1.5 text-ink outline-none focus:border-accent">
        {opts.map((o) => <option key={o} value={o}>{o} days</option>)}
      </select>
    </label>
  )
}

function Result({ d }) {
  const s = d.report.Strategy, n = d.report['Nifty 50 buy & hold']
  const eq = useMemo(() => [
    { type: 'line', title: 'Bot', color: COLORS.bot, data: d.equity },
    { type: 'line', title: 'Nifty 50 buy & hold', color: COLORS.nifty, dashed: true, data: d.nifty },
  ], [d])
  const dd = useMemo(() => [{ type: 'area', title: 'Below previous peak', color: COLORS.bad, data: d.drawdown }], [d])
  const rows = Object.keys(s).map((k) => ({ metric: k, bot: s[k], nifty: n[k] }))
  const diff = s['Total return %'] - n['Total return %']
  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Total return" value={pct(s['Total return %'])} sub={`${diff > 0 ? '+' : ''}${num(diff, 1)} pts vs Nifty`} subClass={tone(diff)} />
        <Stat label="Sharpe" value={num(s.Sharpe)} sub={`Nifty ${num(n.Sharpe)}`} />
        <Stat label="Max drawdown" value={pct(s['Max drawdown %'])} sub={`Nifty ${pct(n['Max drawdown %'])}`} />
        <Stat label="Win rate" value={`${num(s['Win rate %'], 0)}%`} sub={`${s.Trades} trades`} />
        <Stat label="Charges paid" value={rs(s['Charges Rs'])} />
      </div>
      <Card title="Account value vs Nifty 50" note="Both start at ₹1,00,000.">
        <Chart series={eq} height={340} format={(v) => rs(v)} />
      </Card>
      <Card title="Drawdown" note="How far below its previous high the account was each day.">
        <Chart series={dd} height={180} percent format={(v) => pct(v)} />
      </Card>
      <div className="grid gap-6 lg:grid-cols-[360px_1fr]">
        <Card title="Report card">
          <Table rows={rows} columns={[
            { key: 'metric', label: 'Measure' },
            { key: 'bot', label: 'Bot', align: 'right', render: (v) => num(v) },
            { key: 'nifty', label: 'Nifty', align: 'right', render: (v) => num(v) },
          ]} />
        </Card>
        <Card title={`Closed trades (${d.trades.length})`}>
          <Table rows={d.trades} columns={[
            { key: 'symbol', label: 'Stock' },
            { key: 'entry_time', label: 'Bought', render: (v) => String(v).slice(0, 10) },
            { key: 'exit_time', label: 'Sold', render: (v) => String(v).slice(0, 10) },
            { key: 'net_pnl', label: 'Net P&L', align: 'right', render: (v) => <span className={tone(v)}>{rs(v)}</span> },
            { key: 'return_pct', label: 'Return', align: 'right', render: (v) => <span className={tone(v)}>{pct(v, 1)}</span> },
          ]} />
        </Card>
      </div>
    </>
  )
}
