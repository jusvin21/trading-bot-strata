// Analysts.jsx - every stock's score from every analyst today, with a search box and filter.
// REACT IDEA: derived data. We never store the filtered list; we compute it from the
// full list + the search text on every render.
import { useState } from 'react'
import { num, useApi } from '../api'
import { Async, Page, Segmented, Table } from '../components/ui'
import StockLink from '../components/StockLink'

const NAMES = ['Trend', 'Relative strength', 'RSI', 'Market breadth', 'Fundamentals']

function Cell({ v, why }) {
  if (v == null) return <span className="text-muted">-</span>
  const c = v > 0.2 ? 'text-good' : v < -0.2 ? 'text-bad' : 'text-muted'
  return <span className={c} title={why}>{num(v)}</span>
}

export default function Analysts() {
  const st = useApi('/api/analysts')
  const [q, setQ] = useState('')
  const [only, setOnly] = useState('all')
  return (
    <Page title="Analysts today" subtitle="Each analyst scores a stock from -1 (bearish) to +1 (bullish). Hover any score to read the analyst's reason. The panel score is their weighted vote.">
      <Async state={st} text="Asking the analysts...">
        {(rows) => {
          const shown = rows.filter((r) => r.Stock.includes(q.toUpperCase()) && (only === 'all' || r.Signal === 1))
          return (
            <>
              <div className="flex flex-wrap items-center gap-3">
                <input placeholder="Search stock" value={q} onChange={(e) => setQ(e.target.value)}
                  className="rounded-full border border-accent/40 bg-panel px-4 py-2 text-sm font-semibold outline-none focus:border-accent" />
                <Segmented value={only} onChange={setOnly}
                  options={[{ value: 'all', label: `All (${rows.length})` }, { value: 'buy', label: `Bot says BUY (${rows.filter((r) => r.Signal).length})` }]} />
              </div>
              <Table maxHeight={640} rows={shown} columns={[
                { key: 'Stock', label: 'Stock', render: (v) => <StockLink symbol={v} /> },
                { key: 'Signal', label: 'Signal', render: (v) => (v ? <span className="text-good">BUY</span> : <span className="text-muted">out</span>) },
                { key: 'Panel score', label: 'Panel', align: 'right', render: (v) => <b>{num(v)}</b> },
                ...NAMES.map((n) => ({ key: n, label: n, align: 'right', render: (v, r) => <Cell v={v} why={r[`${n} reason`]} /> })),
              ]} />
            </>
          )
        }}
      </Async>
    </Page>
  )
}
