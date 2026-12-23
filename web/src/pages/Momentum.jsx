// Momentum.jsx - the home page (Monthly Momentum Assistant, part 2).
// Shows the ONE rule that passed its exam: the four momentum paper books, what they hold,
// the latest order sheet (step19_order_sheet.py) and the evidence, with its limits.
// REACT IDEAS: one API call, useState for the chosen book, derived values with plain JS.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { pct, rs, tone, useApi } from '../api'
import { Async, Card, Honest, Page, Segmented, Stat, Table } from '../components/ui'

const LABEL = { mom: 'Momentum', mom_buf35: 'Rank buffer 35', mom_cap10: 'Cap 10%', mom_volt: 'Risk-sized' }
const ACTION = { SELL: 'text-bad', KEEP: 'text-muted', BUY: 'text-good' }

export default function Momentum() {
  const st = useApi('/api/momentum')
  return (
    <Page
      title="Momentum paper books"
      subtitle="The only rule that passed its exam: hold the 20 NSE shares with the strongest return from 12 months ago to 1 month ago, among the 500 most traded, and rebalance once a month. Four paper books of ₹1 lakh follow it from 1 Dec 2026."
    >
      <Async state={st} text="Opening the paper books...">
        {(d) => <Books d={d} />}
      </Async>
    </Page>
  )
}

function Books({ d }) {
  const [book, setBook] = useState('mom')
  const e = d.evidence
  if (!d.ready) {
    return <Card title="The forward test has not run yet">{d.reason}</Card>
  }
  const b = d.books[book] || {}
  const sheet = d.sheets[book]
  return (
    <>
      <Honest>{d.honesty} {d.not_judged}</Honest>

      <div className="grid gap-4 md:grid-cols-4">
        <Stat label="Backtest, unseen years" value={`${pct(e.momentum_cagr)} a year`} sub={`vs ${pct(e.benchmark_cagr)} for the top-500 basket`} />
        <Stat label="Luck test" value={`p = ${e.luck_p}`} sub="bar 0.05: a narrow pass" subClass="text-warn" />
        <Stat label="Worst fall in backtest" value={pct(e.worst_fall)} sub={`losing years: ${e.losing_years}`} subClass="text-bad" />
        <Stat label="Forward test" value={d.verdict?.replace('In progress: ', '') || '-'}
          sub={`data to ${d.last_day}${d.last_rebalance ? ` · last rebalance ${d.last_rebalance}` : ''}`} />
      </div>

      <Segmented value={book} onChange={setBook} options={Object.keys(d.books).map((k) => ({ value: k, label: LABEL[k] || k }))} />
      <p className="text-sm text-muted">{d.notes[book]}</p>

      <div className="grid gap-4 md:grid-cols-4">
        <Stat label="Book value" value={rs(b.value)} sub={`started with ${rs(d.capital)}`} />
        <Stat label="Since 1 Dec" value={pct(b.return_pct, 2)} subClass={tone(b.return_pct)} sub="too short to mean anything" />
        <Stat label="Cash" value={rs(b.cash)} sub={book === 'mom_volt' ? 'kept out on purpose by risk sizing' : 'left over from whole shares'} />
        <Stat label="Worst fall so far" value={pct(b.worst_drawdown_pct, 2)} sub={`alarm line ${pct(d.alarm_drawdown_pct)}`} />
      </div>

      {d.alarm_note && (
        <p className="text-xs text-muted"><b className="text-ink">How to read the alarm</b> (written {d.alarm_note.written_on}, before any fire): {d.alarm_note.text}</p>
      )}

      <div className="flex flex-wrap gap-2 text-sm">
        <Link to="/stocks500" className="rounded-full border border-line bg-panel/80 px-4 py-1.5 font-semibold hover:border-accent/60">See all 500 ranked →</Link>
        <Link to="/reports" className="rounded-full border border-line bg-panel/80 px-4 py-1.5 font-semibold hover:border-accent/60">Open reports →</Link>
        <Link to="/note" className="rounded-full border border-line bg-panel/80 px-4 py-1.5 font-semibold hover:border-accent/60">Today's insights →</Link>
      </div>

      <Card title="What the book holds now" note="Value at the last close. Weights drift between monthly rebalances; that is expected.">
        <Table
          columns={[
            { key: 'symbol', label: 'Share', render: (v) => <b>{v}</b> },
            { key: 'since', label: 'Held since' },
            { key: 'value', label: 'Value', align: 'right', render: (v) => rs(v) },
            { key: 'weight_pct', label: 'Weight', align: 'right', render: (v) => pct(v, 1, false) },
          ]}
          rows={[...(b.stocks || [])].sort((x, y) => (y.value || 0) - (x.value || 0))}
        />
      </Card>

      <Card
        title={sheet ? `Order sheet from the close of ${sheet.signal_day}` : 'Order sheet'}
        note="Made every evening by step20_reports.py (and the Build reports button). Only the sheet after a month's LAST close is acted on; any other day is a preview. Prices are the last close and trades fill at the next open, so quantities are estimates."
      >
        {sheet ? (
          <Table
            columns={[
              { key: 'action', label: 'Action', render: (v) => <b className={ACTION[v]}>{v}</b> },
              { key: 'symbol', label: 'Share', render: (v) => <b>{v}</b> },
              { key: 'rank', label: 'Rank', align: 'right' },
              { key: 'price', label: 'Price', align: 'right', render: (v) => rs(v, 2) },
              { key: 'shares', label: 'Shares', align: 'right' },
              { key: 'est_charges', label: 'Est. charges', align: 'right', render: (v) => rs(v, 2) },
              { key: 'why', label: 'Why' },
            ]}
            rows={sheet.rows}
          />
        ) : (
          <p className="text-sm text-muted">No order sheet yet. Press Update data at the top, or Build reports on the Reports page.</p>
        )}
      </Card>

      <Card title="Why this rule, and why only this one">
        <ul className="space-y-2 text-sm text-muted">
          <li><b className="text-ink">Tested on years it never saw:</b> {e.period}, after Indian costs, on every NSE share including ones that later died.</li>
          <li><b className="text-ink">Sharpe {e.momentum_sharpe} vs {e.benchmark_sharpe}:</b> more return for each unit of risk than the basket.</li>
          <li><b className="text-ink">Honest verdict:</b> {e.verdict}</li>
          <li><b className="text-ink">Everything else failed:</b> the old moving-average bot, the trained model, low volatility and the case-switching bot. Their pages stay for learning.</li>
        </ul>
      </Card>
    </>
  )
}
