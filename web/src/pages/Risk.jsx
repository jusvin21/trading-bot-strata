// Risk.jsx - how every stock was put in Low / Medium / High, and proof the groups work.
import { RISK, num, pct, useApi } from '../api'
import { Async, Card, Page, RiskBadge, Table } from '../components/ui'
import StockLink from '../components/StockLink'

export default function Risk() {
  const t = useApi('/api/risk-groups')
  const v = useApi('/api/risk-groups/validation')
  return (
    <Page title="Risk groups" subtitle="Risk score 0-100 from the last year: 40% volatility, 25% beta, 25% worst fall, 10% how little it trades. Bottom third = Low, middle = Medium, top = High.">
      <Card title="Do the groups really differ? (tested on history)"
        note="At every month-end since 2022 we grouped the stocks using only past data, then measured how much each group REALLY swung over the next month.">
        <Async state={v} text="Re-grouping every month since 2022 (about 10 seconds)...">
          {(d) => {
            const max = Math.max(...d.by_year.flatMap((y) => [y.Low, y.Medium, y.High]))
            return (
              <>
                <div className="grid grid-cols-2 gap-4 sm:grid-cols-5">
                  {d.by_year.map((y) => (
                    <div key={y.year}>
                      <div className="flex h-36 items-end gap-1 border-b border-line">
                        {['Low', 'Medium', 'High'].map((g) => (
                          <div key={g} className="flex flex-1 flex-col items-center justify-end" title={`${y.year} ${g}: ${y[g]}% a year`}>
                            <span className="num mb-1 text-[10px] text-muted">{num(y[g], 0)}</span>
                            <div className={`w-full rounded-t ${RISK[g].bg}`} style={{ height: `${(y[g] / max) * 100}px` }} />
                          </div>
                        ))}
                      </div>
                      <div className="mt-1 text-center text-xs text-muted">{y.year}</div>
                    </div>
                  ))}
                </div>
                <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-muted">
                  {['Low', 'Medium', 'High'].map((g) => <RiskBadge key={g} group={g} />)}
                  <span>Next-month volatility, % a year</span>
                </div>
                <p className={`mt-3 text-sm ${d.always_ordered ? 'text-good' : 'text-warn'}`}>
                  {d.always_ordered ? '✓ Low < Medium < High in every year. Risk is predictable enough to sort by.' : '⚠ The order broke in at least one year.'}
                </p>
              </>
            )
          }}
        </Async>
      </Card>

      <Card title="Every stock">
        <Async state={t}>
          {(d) => (
            <Table maxHeight={600} rows={d.stocks} columns={[
              { key: 'symbol', label: 'Stock', render: (v) => <StockLink symbol={v} /> },
              { key: 'group', label: 'Group', render: (v) => <RiskBadge group={v} /> },
              { key: 'risk_score', label: 'Risk score', align: 'right', render: (v) => num(v, 0) },
              { key: 'volatility', label: 'Volatility', align: 'right', render: (v) => `${num(v * 100, 0)}%` },
              { key: 'beta', label: 'Beta', align: 'right', render: (v) => num(v) },
              { key: 'max_drawdown', label: 'Worst fall', align: 'right', render: (v) => pct(v * 100, 0) },
              { key: 'traded_value_cr', label: '₹ cr / day', align: 'right', render: (v) => num(v, 0) },
            ]} />
          )}
        </Async>
      </Card>
    </Page>
  )
}
