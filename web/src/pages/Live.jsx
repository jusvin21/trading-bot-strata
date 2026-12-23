// Live.jsx - the real paper account that run_daily.bat updates every evening.
import { useMemo, useState } from 'react'
import Markdown from 'react-markdown'
import { pct, rs, tone, useApi } from '../api'
import Chart, { COLORS } from '../components/Chart'
import { Async, Card, Page, Stat, Table } from '../components/ui'
import StockLink from '../components/StockLink'
import RunBot from '../components/RunBot'

export default function Live() {
  const live = useApi('/api/live')
  return (
    <Page title="Live paper account" actions={<RunBot big />}
      subtitle="Updated every evening by run_daily.bat, or any time you press Run bot now. Orders placed today fill at tomorrow's open, like a real end-of-day trader.">
      <Async state={live} text="Opening the account...">
        {(d) => (d.started ? <Account d={d} /> : (
          <Card title="No account yet">Press <b>Run bot now</b> (top right) once to open it with ₹1,00,000.</Card>
        ))}
      </Async>
    </Page>
  )
}

function Account({ d }) {
  const [report, setReport] = useState(d.reports[0])
  const rep = useApi(report ? `/api/live/report/${report}` : null)
  const invested = d.positions.reduce((a, p) => a + p.value, 0)
  const equity = d.cash + invested
  const ret = (equity / d.start - 1) * 100
  const curve = useMemo(() => [{ type: 'area', title: 'Account value', color: COLORS.bot,
    data: d.equity.map((r) => ({ time: String(r.time).slice(0, 10), value: r.equity })) }], [d])

  return (
    <>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
        <Stat label="Account value" value={rs(equity)} sub={`${pct(ret, 2)} since start`} subClass={tone(ret)} />
        <Stat label="Cash" value={rs(d.cash)} />
        <Stat label="Invested" value={rs(invested)} sub={`${d.positions.length} stocks`} />
        <Stat label="Realised P&L" value={rs(d.realised_pnl)} subClass={tone(d.realised_pnl)} />
        <Stat label="Charges paid" value={rs(d.total_charges)} sub={`last run ${d.last_day}`} />
      </div>

      <Card title="Account value" note={d.equity.length < 5 ? 'Only a few days so far. This chart grows by one point every trading day.' : null}>
        <Chart series={curve} height={260} format={(v) => rs(v)} />
      </Card>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Holdings">
          <Table empty="No holdings yet. Pending orders fill at the next open." rows={d.positions} columns={[
            { key: 'symbol', label: 'Stock', render: (v) => <StockLink symbol={v} /> },
            { key: 'qty', label: 'Qty', align: 'right' },
            { key: 'avg_price', label: 'Avg', align: 'right', render: (v) => rs(v, 2) },
            { key: 'close', label: 'Close', align: 'right', render: (v) => rs(v, 2) },
            { key: 'pnl_pct', label: 'P&L', align: 'right', render: (v) => <span className={tone(v)}>{pct(v, 2)}</span> },
          ]} />
        </Card>
        <Card title="Orders waiting for the next open">
          <Table empty="No pending orders." rows={d.open_orders} columns={[
            { key: 'symbol', label: 'Stock', render: (v) => <StockLink symbol={v} /> },
            { key: 'side', label: 'Side', render: (v) => <span className={v === 'BUY' ? 'text-good' : 'text-bad'}>{v}</span> },
            { key: 'qty', label: 'Qty', align: 'right' },
            { key: 'kind', label: 'Type' },
            { key: 'price', label: 'Price', align: 'right', render: (v) => (v ? rs(v, 2) : 'market') },
          ]} />
        </Card>
      </div>

      <Card title="Daily report" note="Every decision with each analyst's reason.">
        <div className="mb-3 flex flex-wrap gap-2">
          {d.reports.map((r) => (
            <button key={r} onClick={() => setReport(r)}
              className={`rounded-md border px-2 py-1 text-xs ${r === report ? 'border-accent text-ink' : 'border-line text-muted'}`}>{r}</button>
          ))}
        </div>
        <Async state={rep}>{(x) => <div className="prose-report text-sm"><Markdown>{x.markdown}</Markdown></div>}</Async>
      </Card>

      <Card title="Closed trades">
        <Table empty="No closed trades yet." rows={d.trades} columns={[
          { key: 'symbol', label: 'Stock' },
          { key: 'entry_time', label: 'Bought', render: (v) => String(v).slice(0, 10) },
          { key: 'exit_time', label: 'Sold', render: (v) => String(v).slice(0, 10) },
          { key: 'qty', label: 'Qty', align: 'right' },
          { key: 'net_pnl', label: 'Net P&L', align: 'right', render: (v) => <span className={tone(v)}>{rs(v)}</span> },
          { key: 'return_pct', label: 'Return', align: 'right', render: (v) => <span className={tone(v)}>{pct(v, 2)}</span> },
        ]} />
      </Card>
    </>
  )
}
