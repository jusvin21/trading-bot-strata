// Costs.jsx - what one round trip really costs on NSE, line by line.
// REACT IDEA: send the form to the server (POST) whenever an input changes.
import { useEffect, useState } from 'react'
import { api, pct, rs, tone } from '../api'
import { Card, Page, Segmented, Stat, Table } from '../components/ui'

const LINES = [['brokerage', 'Brokerage'], ['stt', 'STT (securities transaction tax)'], ['exchange', 'NSE exchange charge'],
  ['sebi', 'SEBI fee'], ['gst', 'GST (18% on brokerage + exchange + SEBI)'], ['stamp', 'Stamp duty (buy only)'], ['dp', 'DP charge (delivery sell)']]

export default function Costs() {
  const [f, setF] = useState({ qty: 10, buy_price: 1500, sell_price: 1530, product: 'CNC' })
  const [res, setRes] = useState(null)
  const [err, setErr] = useState(null)
  useEffect(() => {
    const t = setTimeout(() => api('/api/costs', { method: 'POST', body: { ...f, qty: Number(f.qty), buy_price: Number(f.buy_price), sell_price: Number(f.sell_price) } })
      .then((r) => { setRes(r); setErr(null) }).catch(setErr), 250)   // wait until typing pauses
    return () => clearTimeout(t)
  }, [f])
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  const field = 'mt-1 w-full rounded-md border border-line bg-panel-2 px-3 py-2 text-sm outline-none focus:border-accent'

  return (
    <Page title="Cost calculator" subtitle="Small trades lose a surprising share to charges. Change the numbers and watch the break-even price.">
      <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
        <Card title="Trade">
          <Segmented value={f.product} onChange={(v) => setF({ ...f, product: v })}
            options={[{ value: 'CNC', label: 'Delivery (CNC)' }, { value: 'MIS', label: 'Intraday (MIS)' }]} />
          <label className="mt-4 block text-xs text-muted">Shares<input type="number" min="1" value={f.qty} onChange={set('qty')} className={field} /></label>
          <label className="mt-3 block text-xs text-muted">Buy price (₹)<input type="number" value={f.buy_price} onChange={set('buy_price')} className={field} /></label>
          <label className="mt-3 block text-xs text-muted">Sell price (₹)<input type="number" value={f.sell_price} onChange={set('sell_price')} className={field} /></label>
          {err && <p className="mt-3 text-xs text-bad">{String(err.message)}</p>}
        </Card>
        {res && (
          <div className="space-y-4">
            <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
              <Stat label="Profit before charges" value={rs(res.gross_pnl, 2)} subClass={tone(res.gross_pnl)} />
              <Stat label="Total charges" value={rs(res.total_charges, 2)} sub={`${pct(res.charges_pct, 2, false)} of trade value`} />
              <Stat label="Profit after charges" value={<span className={tone(res.net_pnl)}>{rs(res.net_pnl, 2)}</span>} />
              <Stat label="Break-even sell price" value={rs(res.breakeven_sell_price, 2)} sub="sell above this to make money" />
            </div>
            <Card title="Line by line">
              <Table rows={LINES.map(([k, l]) => ({ item: l, buy: res.buy[k], sell: res.sell[k] }))
                .concat([{ item: 'Total', buy: res.buy.total, sell: res.sell.total }])} columns={[
                { key: 'item', label: 'Charge' },
                { key: 'buy', label: 'Buy side', align: 'right', render: (v) => rs(v, 2) },
                { key: 'sell', label: 'Sell side', align: 'right', render: (v) => rs(v, 2) },
              ]} />
              <p className="mt-3 text-xs text-muted">Rates are in config.py (approximate discount-broker rates). Slippage of 0.05% per fill is added separately in backtests.</p>
            </Card>
          </div>
        )}
      </div>
    </Page>
  )
}
