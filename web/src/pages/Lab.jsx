// Lab.jsx - the Strategy Lab. Tabs:
//   1. Your rules: build "IF ... THEN buy ..." and give it the exam (costs, vs Nifty, luck, halves, scenarios)
//   2. Trained model: a logistic regression on 13 clues, tested year by year (purged walk-forward)
//   Forward test (day 16): momentum in a paper account from Dec 2026, graded against the backtest engine
//   3. Low-vol portfolio (day 12): hold the calmest stocks, rebalanced monthly, vs Nifty and random portfolios
// Every number comes from /api/lab/* (bot/lab.py, bot/lab_model.py).
//
// REACT IDEAS: a form whose state is one object (the rule), lists of rows you can add/remove,
// controlled inputs, POSTing JSON, and showing a result only after the user asks for it.
import { useMemo, useState } from 'react'
import { Beaker, Brain, Dice5, Lock, Play, Plus, Trash2 } from 'lucide-react'
import { api, useApi } from '../api'
import Chart from '../components/Chart'
import { Async, Card, Page, Segmented, Stat, Table } from '../components/ui'
import StockLink from '../components/StockLink'

const TONE = { good: 'bg-good/15 text-good ring-good/40', warn: 'bg-warn/15 text-warn ring-warn/40', bad: 'bg-bad/15 text-bad ring-bad/40', muted: 'bg-panel-2 text-muted ring-line' }
const pc = (v, dp = 2) => (v == null ? '-' : `${v > 0 ? '+' : ''}${Number(v).toFixed(dp)}%`)
const tone = (v) => (v == null ? 'text-muted' : v > 0 ? 'text-good' : v < 0 ? 'text-bad' : 'text-ink')
const field = 'rounded-lg border border-line/70 bg-panel-2/80 px-2.5 py-1.5 text-sm text-ink outline-none focus:border-accent'

export default function Lab() {
  const [tab, setTab] = useState('rules')
  return (
    <Page title="Strategy Lab"
      subtitle="Write your own rule, or let a small model learn one, and give it the same exam: real costs, compared with the Nifty, a luck test, both halves of the years, rising and falling markets. Simulated money only.">
      <Segmented value={tab} onChange={setTab} options={[{ value: 'rules', label: 'Your rules' }, { value: 'model', label: 'Trained model' }, { value: 'factors', label: 'Strategies' }, { value: 'forward', label: 'Forward test' }, { value: 'lowvol', label: 'Low-vol portfolio' }, { value: 'log', label: 'Rules tested' }]} />
      {tab === 'rules' ? <Rules /> : tab === 'model' ? <Model /> : tab === 'factors' ? <Factors /> : tab === 'forward' ? <Forward /> : tab === 'lowvol' ? <LowVol /> : <Log />}
    </Page>
  )
}

// ---------------------------------------------------------------- your rules
const BLANK = { name: 'My rule', when: [{ series: 'oil', measure: 'change', days: 5, op: '<', value: -5 }], then: { stocks: ['ASIANPAINT'], hold: 10 } }

function Rules() {
  const meta = useApi('/api/lab/meta')
  return <Async state={meta} text="Opening the lab...">{(m) => <Builder m={m} />}</Async>
}

function Builder({ m }) {
  const [rule, setRule] = useState(BLANK)
  const [res, setRes] = useState(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState(null)
  const seriesOpts = [['NIFTY', 'Nifty 50 index'], ['SELF', 'SELF (each stock tests itself)'],
    ...m.factors.map((f) => [f.name, `${f.label}${f.available ? '' : ' (download in the morning)'}`]),
    ...m.stocks.map((s) => [s, `${s} (stock)`])]
  const target = rule.then.index ? 'index' : rule.then.sector ? 'sector' : rule.then.all ? 'all' : 'stocks'

  const setCond = (i, k, v) => setRule((r) => ({ ...r, when: r.when.map((c, j) => (j === i ? { ...c, [k]: v } : c)) }))
  const setThen = (patch) => setRule((r) => ({ ...r, then: { hold: r.then.hold, stop: r.then.stop, take: r.then.take, ...patch } }))
  const run = async (exam = false) => {
    setBusy(true); setErr(null)
    try { setRes(await api(`/api/lab/run${exam ? '?exam=true' : ''}`, { method: 'POST', body: rule })) } catch (e) { setErr(e.message) }
    setBusy(false)
  }

  return (
    <>
      <Card title="Start from an example" note="Each one is a question, not a claim. Click one, then press Run the exam.">
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {m.examples.map((x) => {
            const needs = x.when.map((c) => m.factors.find((f) => f.name === c.series)).filter((f) => f && !f.available)
            return (
              <button key={x.name} onClick={() => { setRule(JSON.parse(JSON.stringify(x))); setRes(null) }}
                className="lift rounded-xl border border-line/60 bg-panel-2/40 p-3 text-left hover:border-accent/50">
                <div className="flex items-center gap-2 text-sm font-semibold"><Beaker size={15} className="text-accent" />{x.name}</div>
                <p className="mt-1 text-xs leading-relaxed text-muted">{x.why}</p>
                {needs.length > 0 && <p className="mt-1 text-[11px] text-warn">Needs {needs.map((f) => f.label).join(', ')}: downloaded in the morning.</p>}
              </button>
            )
          })}
        </div>
      </Card>

      <Card title="Build the rule" note={`The rule decides at a day's close and buys at the next open. Foreign markets close after India, so it only sees their previous close. Costs: ${m.cost_pct}% per round trip on a Rs 10,000 trade.`}>
        <input value={rule.name} onChange={(e) => setRule({ ...rule, name: e.target.value })} className={`${field} mb-4 w-full max-w-md font-semibold`} />
        <div className="space-y-2">
          {rule.when.map((c, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2 rounded-xl border border-line/50 bg-panel-2/30 p-2.5">
              <span className="w-12 text-xs font-bold uppercase text-accent">{i === 0 ? 'IF' : 'AND'}</span>
              <select value={c.series} onChange={(e) => setCond(i, 'series', e.target.value)} className={`${field} max-w-[260px]`}>
                {seriesOpts.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              <select value={c.measure} onChange={(e) => setCond(i, 'measure', e.target.value)} className={`${field} max-w-[300px]`}>
                {Object.entries(m.measures).map(([k, l]) => <option key={k} value={k}>{l.replace('N days', `${c.days} days`).replace('N-day', `${c.days}-day`)}</option>)}
              </select>
              {c.measure !== 'level' && c.measure !== 'pctile' && (
                <label className="flex items-center gap-1 text-xs text-muted">N =<input type="number" min="1" max="250" value={c.days} onChange={(e) => setCond(i, 'days', +e.target.value)} className={`${field} w-16`} /></label>
              )}
              <select value={c.op} onChange={(e) => setCond(i, 'op', e.target.value)} className={field}>
                {m.ops.map((o) => <option key={o}>{o}</option>)}
              </select>
              <input type="number" step="0.5" value={c.value} onChange={(e) => setCond(i, 'value', +e.target.value)} className={`${field} w-24`} />
              {rule.when.length > 1 && <button onClick={() => setRule({ ...rule, when: rule.when.filter((_, j) => j !== i) })} className="ml-auto text-muted hover:text-bad" aria-label="Remove condition"><Trash2 size={15} /></button>}
            </div>
          ))}
          <button onClick={() => setRule({ ...rule, when: [...rule.when, { series: 'NIFTY', measure: 'vs_sma', days: 200, op: '>', value: 0 }] })}
            className="inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs text-accent ring-1 ring-accent/40 hover:bg-accent/10"><Plus size={13} />Add AND condition</button>
        </div>

        <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl border border-good/30 bg-good/5 p-2.5">
          <span className="w-12 text-xs font-bold uppercase text-good">THEN</span>
          <span className="text-sm">buy</span>
          <select value={target} className={field} onChange={(e) => {
            const v = e.target.value
            setThen(v === 'index' ? { index: true } : v === 'sector' ? { sector: m.sectors[0] } : v === 'all' ? { all: true } : { stocks: ['RELIANCE'] })
          }}>
            <option value="stocks">these stocks</option><option value="sector">a whole sector</option>
            <option value="all">all 49 stocks</option><option value="index">the Nifty index (ETF)</option>
          </select>
          {target === 'stocks' && <input value={rule.then.stocks.join(', ')} className={`${field} w-64`}
            onChange={(e) => setThen({ stocks: e.target.value.toUpperCase().split(/[ ,]+/).filter(Boolean) })} />}
          {target === 'sector' && <select value={rule.then.sector} onChange={(e) => setThen({ sector: e.target.value })} className={field}>{m.sectors.map((s) => <option key={s}>{s}</option>)}</select>}
          <label className="flex items-center gap-1 text-xs text-muted">hold<input type="number" min="1" max="120" value={rule.then.hold} onChange={(e) => setRule({ ...rule, then: { ...rule.then, hold: +e.target.value } })} className={`${field} w-16`} />days</label>
          <label className="flex items-center gap-1 text-xs text-muted">stop-loss<input type="number" min="0" step="0.5" value={rule.then.stop || ''} placeholder="none" onChange={(e) => setRule({ ...rule, then: { ...rule.then, stop: +e.target.value || undefined } })} className={`${field} w-20`} />%</label>
          <label className="flex items-center gap-1 text-xs text-muted">take profit<input type="number" min="0" step="0.5" value={rule.then.take || ''} placeholder="none" onChange={(e) => setRule({ ...rule, then: { ...rule.then, take: +e.target.value || undefined } })} className={`${field} w-20`} />%</label>
        </div>

        <div className="mt-5 flex flex-wrap items-center gap-3">
          <button onClick={() => run(false)} disabled={busy}
            className="bar-accent inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-accent/30 hover:brightness-110 disabled:opacity-60">
            <Play size={15} fill="currentColor" />{busy ? 'Testing...' : 'Run the exam'}
          </button>
          <span className="text-xs text-muted">Data to {m.data_to}. Fresh exam data from {m.exam_start} stays locked.</span>
        </div>
        {err && <p className="mt-3 rounded-xl border border-bad/40 bg-bad/10 p-3 text-sm">{err}</p>}
      </Card>

      {res && <RuleResult r={res} onExam={() => run(true)} busy={busy} />}
    </>
  )
}

function Verdict({ v, extra }) {
  return (
    <div className={`rounded-2xl p-5 ring-1 ${TONE[v.tone]}`}>
      <div className="font-display text-2xl font-extrabold">{v.word}</div>
      <p className="mt-1 text-sm text-ink/90">{v.text}</p>
      {extra}
    </div>
  )
}

function RuleResult({ r, onExam, busy }) {
  const s = r.stats
  const vs = r.benchmark === 'cash' ? 'cash' : 'Nifty'
  const curve = useMemo(() => [
    { type: 'line', title: 'Profit, Rs 10,000 per trade', color: '#4f8cff', data: r.curve.map((p) => ({ time: p.time, value: p.profit })) },
    { type: 'line', title: `Beat the ${vs} by`, color: '#a78bfa', data: r.curve.map((p) => ({ time: p.time, value: p.excess })) },
  ], [r, vs])
  const table = (rows) => (
    <Table rows={rows} columns={[
      { key: 'label', label: '' }, { key: 'trades', label: 'Trades', align: 'right' },
      { key: 'avg_net_pct', label: 'Avg after costs', align: 'right', render: (v) => <span className={tone(v)}>{pc(v)}</span> },
      { key: 'avg_excess_pct', label: `vs ${vs}`, align: 'right', render: (v) => <span className={`font-semibold ${tone(v)}`}>{pc(v)}</span> },
      { key: 'beat_nifty_rate', label: `Beat ${vs}`, align: 'right', render: (v) => (v == null ? '-' : `${v}%`) },
    ]} />
  )
  return (
    <>
      <Card title={r.exam ? 'Fresh exam result' : 'Exam result'} note={r.text}>
        <Verdict v={r.verdict} extra={
          <p className="mt-2 text-xs text-muted">You have tested {r.rules_tested} different rule{r.rules_tested === 1 ? '' : 's'}. By luck alone, about 1 in 20 rules passes a 5% luck test, so the more you try, the more "winners" are flukes.</p>} />
        {r.stats.trades > 0 && (
          <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-5">
            <Stat label="Trades" value={s.trades} sub={`${r.period[0]} to ${r.period[1]}`} />
            <Stat label="Average after costs" value={pc(s.avg_net_pct)} sub={`win rate ${s.win_rate}%`} subClass={tone(s.avg_net_pct)} />
            <Stat label={`vs ${vs}`} value={pc(s.avg_excess_pct)} sub={`same days: ${vs} ${pc(s.avg_nifty_pct)}`} subClass={tone(s.avg_excess_pct)} />
            <Stat label="Luck test" value={r.p_luck == null ? '-' : `${Math.round(r.p_luck * 100)}%`} sub="of random versions did as well" />
            <Stat label="Random days (base rate)" value={pc(r.base_rate_pct)} sub={`vs ${vs}, same stocks and hold`} />
          </div>
        )}
        {r.fires_today?.length > 0 && <p className="mt-3 text-sm">The rule fired on {r.fires_today_date} for: {r.fires_today.map((x) => <span key={x} className="mr-2">{x === 'NIFTY' ? 'the Nifty' : <StockLink symbol={x} />}</span>)}</p>}
        {!r.exam && r.verdict.tone === 'good' && (
          <button onClick={onExam} disabled={busy} className="mt-4 inline-flex items-center gap-2 rounded-full bg-warn/15 px-4 py-2 text-sm font-semibold text-warn ring-1 ring-warn/40">
            <Lock size={14} />Unlock the fresh exam for this rule (logged, use it once)
          </button>
        )}
      </Card>
      {r.stats.trades > 0 && (
        <>
          <Card title="Money over time" note={`If you had put Rs 10,000 into every trade. Blue: profit after costs. Violet: how much better than the ${vs} over the same days.`}>
            <Chart series={curve} height={260} format={(v) => `Rs ${Math.round(v).toLocaleString('en-IN')}`} />
          </Card>
          <div className="grid gap-6 lg:grid-cols-2">
            <Card title="Both halves" note="An edge that only shows up in one half is history, not an edge.">{table(r.halves)}</Card>
            <Card title="Scenarios" note="Measured on the day the rule fired.">{table(r.scenarios)}</Card>
          </div>
          <div className="grid gap-6 lg:grid-cols-2">
            <Card title="Year by year">{table(r.years)}</Card>
            <Card title="The luck test" note={`2,000 fake rules buying the same stocks on random days. The line is your rule: ${pc(s.avg_excess_pct)}.`}><Luck hist={r.luck_hist} obs={s.avg_excess_pct} /></Card>
          </div>
          <Card title="Trades" note="Newest first (up to 200).">
            <Table maxHeight={420} rows={r.trades} columns={[
              { key: 'symbol', label: 'Stock', render: (v) => (v === 'NIFTY' ? 'Nifty' : <StockLink symbol={v} />) },
              { key: 'entry_date', label: 'Bought' }, { key: 'exit_date', label: 'Sold' },
              { key: 'exit_reason', label: 'Why sold' },
              { key: 'net', label: 'After costs', align: 'right', render: (v) => <span className={tone(v)}>{pc(v)}</span> },
              { key: 'nifty', label: vs, align: 'right', render: (v) => pc(v) },
              { key: 'excess', label: 'Difference', align: 'right', render: (v) => <span className={`font-semibold ${tone(v)}`}>{pc(v)}</span> },
            ]} />
          </Card>
        </>
      )}
    </>
  )
}

function Luck({ hist, obs, fmt = pc, label = 'random rules' }) {
  if (!hist?.length) return null
  const max = Math.max(...hist.map((h) => h.n)), lo = hist[0].x, hi = hist[hist.length - 1].x
  const at = Math.max(0, Math.min(100, ((obs - lo) / (hi - lo || 1)) * 100))
  return (
    <div>
      <div className="relative flex h-40 items-end gap-[2px]">
        {hist.map((h, i) => <div key={i} className={`flex-1 rounded-t ${h.x >= obs ? 'bg-warn/60' : 'bg-line'}`} style={{ height: `${(h.n / max) * 100}%` }} title={`${fmt(h.x)}: ${h.n}`} />)}
        <div className="absolute inset-y-0 w-0.5 bg-accent shadow-[0_0_8px_#4f8cff]" style={{ left: `${at}%` }} />
      </div>
      <div className="mt-1 flex justify-between text-[11px] text-muted"><span>{fmt(lo)}</span><span className="flex items-center gap-1"><Dice5 size={12} />{label} (amber = did as well as yours)</span><span>{fmt(hi)}</span></div>
    </div>
  )
}

// ---------------------------------------------------------------- trained model
function Model() {
  const [v, setV] = useState(0)
  const st = useApi(`/api/lab/model${v ? '?refresh=true' : ''}`)
  return (
    <Async state={st} text="Training and testing the model year by year (a few seconds)...">
      {(d) => (!d.ready ? <Card title="Not ready">{d.reason}</Card> : <ModelResult d={d} onRetrain={() => setV(v + 1)} />)}
    </Async>
  )
}

function ModelResult({ d, onRetrain }) {
  const o = d.overall
  const curve = useMemo(() => [
    { type: 'line', title: `Model's top ${d.top}`, color: '#4f8cff', data: d.curve.map((p) => ({ time: p.time, value: p.model })) },
    { type: 'line', title: 'All 49 stocks', color: '#94a3b8', dashed: true, data: d.curve.map((p) => ({ time: p.time, value: p.all })) },
  ], [d])
  const maxW = Math.max(...d.weights.map((w) => Math.abs(w.weight)), 0.01)
  return (
    <>
      <Card title="What the model does" note={`Every ${d.hold} trading days it scores all stocks on ${d.clues} clues and buys the ${d.top} most likely to beat the Nifty over the next ${d.hold} days. It is trained only on years BEFORE each test year (purged walk-forward).`}>
        <Verdict v={d.verdict} />
        <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label={`Top ${d.top} vs Nifty`} value={pc(o.model_excess_pct)} sub={`per ${d.hold} days, after ${d.cost_pct}% costs`} subClass={tone(o.model_excess_pct)} />
          <Stat label="All stocks vs Nifty" value={pc(o.all_stocks_excess_pct)} sub="buying everything, same costs" />
          <Stat label="Luck test" value={`${Math.round(o.p_luck * 100)}%`} sub="of random 5-stock picks did as well" />
          <Stat label="Test years positive" value={o.positive_folds} sub={`${o.periods} trading rounds tested`} />
        </div>
      </Card>
      <Card title="Each test year" note="AUC: 0.5 = coin flip, 0.6 = useful, 1.0 = perfect. It measures whether the model ranks winners above losers at all.">
        <Table rows={d.folds} columns={[
          { key: 'year', label: 'Test year' }, { key: 'train_to', label: 'Trained up to' },
          { key: 'model_excess_pct', label: `Top ${d.top} vs Nifty`, align: 'right', render: (v) => <span className={`font-semibold ${tone(v)}`}>{pc(v)}</span> },
          { key: 'all_stocks_excess_pct', label: 'All stocks', align: 'right', render: (v) => pc(v) },
          { key: 'hit_rate', label: 'Rounds won', align: 'right', render: (v) => `${v}%` },
          { key: 'auc', label: 'AUC', align: 'right' },
          { key: 'p_luck', label: 'Luck test', align: 'right', render: (v) => `${Math.round(v * 100)}%` },
        ]} />
      </Card>
      <Card title="Money over time" note="Rs 10,000 per round, added up: how much the model's picks beat the Nifty vs buying all 49 stocks.">
        <Chart series={curve} height={240} format={(v) => `Rs ${Math.round(v).toLocaleString('en-IN')}`} />
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="What it learned" note="Weight of each clue (clues scaled to the same size). Right = more likely to beat the Nifty, left = less. Small weights mean the clue barely matters.">
          <ul className="space-y-1.5">
            {d.weights.map((w) => (
              <li key={w.clue} className="grid grid-cols-[1fr_140px_56px] items-center gap-2 text-xs">
                <span className="truncate" title={w.label}>{w.label}</span>
                <div className="relative h-2.5"><div className="absolute top-0 h-2.5 w-px bg-line" style={{ left: '50%' }} />
                  <div className={`absolute top-0 h-2.5 rounded-full ${w.weight >= 0 ? 'bar-good' : 'bar-bad'}`} style={{ left: w.weight >= 0 ? '50%' : `${50 - (Math.abs(w.weight) / maxW) * 50}%`, width: `${(Math.abs(w.weight) / maxW) * 50}%` }} /></div>
                <span className={`num text-right ${tone(w.weight)}`}>{w.weight.toFixed(3)}</span>
              </li>
            ))}
          </ul>
          {d.factors_missing.length > 0 && <p className="mt-3 text-[11px] text-warn">Not in the model yet (downloaded in the morning): {d.factors_missing.join(', ')}.</p>}
        </Card>
        <Card title={`Model's top 10 on ${d.today_date}`} note="Educational only. A model that failed its exam is not a reason to buy anything.">
          <Table rows={d.today} columns={[{ key: 'symbol', label: 'Stock', render: (v) => <StockLink symbol={v} /> }, { key: 'prob', label: 'Chance to beat Nifty', align: 'right', render: (v) => `${v}%` }]} />
        </Card>
      </div>
      <button onClick={onRetrain} className="inline-flex items-center gap-2 self-start rounded-full px-4 py-2 text-sm text-accent ring-1 ring-accent/40 hover:bg-accent/10"><Brain size={15} />Retrain on the latest data</button>
    </>
  )
}

// ---------------------------------------------------------------- factor strategies (day 14)
const NAMES = { lowvol: 'Calmest stocks', mom: 'Momentum 12-1', mom_lowvol: 'Momentum + calm', mom_switch: 'Momentum + market switch' }
const COLORS = { lowvol: '#94a3b8', mom: '#4f8cff', mom_lowvol: '#a78bfa', mom_switch: '#22c55e' }

function Factors() {
  const [v, setV] = useState(0)
  const [source, setSource] = useState('pit')
  const st = useApi(`/api/lab/factors?source=${source}${v ? '&refresh=true' : ''}`)
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Segmented value={source} onChange={setSource} options={[{ value: 'pit', label: 'Point-in-time top 500' }, { value: 'list', label: "Today's list (biased)" }]} />
        <span className="text-xs text-muted">Four rules written down on 1 Dec 2026 BEFORE any result was seen.</span>
      </div>
      <Async state={st} text="Testing 4 strategies against 4,000 random portfolios...">
        {(d) => (!d.ready ? <Card title="Not ready">{d.reason}</Card> : <FactorResult d={d} onRerun={() => setV(v + 1)} />)}
      </Async>
    </>
  )
}

function FactorResult({ d, onRerun }) {
  const curve = useMemo(() => [
    ...d.strategies.map((s) => ({ type: 'line', title: NAMES[s.key], color: COLORS[s.key], data: d.curves.time.map((t, i) => ({ time: t, value: d.curves[s.key][i] })) })),
    { type: 'line', title: 'Nifty 50', color: '#e2e8f0', dashed: true, data: d.curves.time.map((t, i) => ({ time: t, value: d.curves.nifty[i] })) },
  ], [d])
  const passed = d.strategies.filter((s) => s.verdict.word === 'Pass')
  return (
    <>
      <Card title={passed.length ? `${passed.length} of 4 passed` : 'None of the 4 passed'}
        note={`${d.universe}, ${d.period.from} to ${d.period.to} (${d.period.months} months), the ${d.top} best each month, every cost paid. Pass = luck test under ${(d.bar * 100).toFixed(2)}% (5% split across 4 strategies), plus beating the Nifty on Sharpe in both halves and on return.`}>
        <Table rows={d.strategies} columns={[
          { key: 'key', label: 'Strategy', render: (v, r) => <span title={r.rule} className="font-semibold">{NAMES[v]}</span> },
          { key: 'cagr_pct', label: 'A year', align: 'right', render: (v) => <span className={tone(v - d.nifty.cagr_pct)}>{pc(v)}</span> },
          { key: 'sharpe', label: 'Sharpe', align: 'right' },
          { key: 'max_dd_pct', label: 'Worst fall', align: 'right', render: (v) => pc(v) },
          { key: 'half1_sharpe', label: 'Half 1 / 2', align: 'right', render: (v, r) => `${v} / ${r.half2_sharpe}` },
          { key: 'p_luck', label: 'Luck', align: 'right', render: (v) => <span className={v < d.bar ? 'text-good font-semibold' : ''}>{(v * 100).toFixed(1)}%</span> },
          { key: 'verdict', label: 'Verdict', render: (v) => <span className={`rounded-full px-2 py-0.5 text-xs ring-1 ${TONE[v.tone]}`} title={v.why}>{v.word}</span> },
        ]} />
        <p className="mt-2 text-[11px] text-muted">Nifty 50: {pc(d.nifty.cagr_pct)} a year, Sharpe {d.nifty.sharpe} (halves {d.nifty_halves[0]} / {d.nifty_halves[1]}), worst fall {pc(d.nifty.max_dd_pct)}. Hover a verdict for the reason. {d.prereg.unchanged ? `Rules unchanged since ${d.prereg.registered_on}.` : 'WARNING: rules changed after pre-registration.'}</p>
      </Card>
      <Card title="Money over time" note="Rs 1,00,000 in each, after costs. Flat stretches on the green line = the switch held cash.">
        <Chart series={curve} height={280} format={rs} />
      </Card>
      <Card title={`What each rule would hold now (as of ${d.now.as_of})`} note={`Market switch: Nifty is ${d.now.risk_on ? 'ABOVE' : 'BELOW'} its 200-day average, so the switch says ${d.now.risk_on ? 'stay invested' : 'hold cash'}. Logged monthly for the forward test. Educational only: these are not recommendations.`}>
        <div className="grid gap-4 md:grid-cols-2">
          {d.strategies.map((s) => (
            <div key={s.key}>
              <div className="mb-1 text-xs font-semibold" style={{ color: COLORS[s.key] }}>{NAMES[s.key]}</div>
              <div className="flex flex-wrap gap-1.5">{(d.now.picks[s.key] || []).length ? d.now.picks[s.key].map((x) => <StockLink key={x} symbol={x} />) : <span className="text-xs text-muted">cash</span>}</div>
            </div>
          ))}
        </div>
      </Card>
      <button onClick={onRerun} className="inline-flex items-center gap-2 self-start rounded-full px-4 py-2 text-sm text-accent ring-1 ring-accent/40 hover:bg-accent/10"><Play size={15} />Re-run on the latest data</button>
    </>
  )
}

// ---------------------------------------------------------------- forward test (day 16)
const BOOKNAMES = { mom: 'Momentum 12-1 (official)', mom_buf35: '+ rank-35 buffer', mom_cap10: '+ 10% cap', mom_volt: 'Risk-sized momentum (day 17)' }
const yes = (v) => (v == null ? <span className="text-muted">-</span> : v ? <span className="text-good font-semibold">Yes</span> : <span className="text-bad font-semibold">No</span>)

function Forward() {
  const st = useApi('/api/lab/forward')
  return (
    <Async state={st} text="Loading the paper account...">
      {(d) => (
        <>
          {!d.ready ? <Card title="Not started">{d.reason}</Card> : <ForwardResult d={d} />}
          {d.addons?.ready && <Addons a={d.addons} />}
          <Card title="Rules written down on 1 Dec 2026, before the first trade" note={d.rules.forward.not_judged}>
            <ul className="list-disc space-y-1 pl-5 text-sm text-ink/90">
              {Object.entries(d.rules.forward.checks).map(([k, v]) => <li key={k}><b>{k.replace('_', ' ')}:</b> {v}</li>)}
              <li><b>whole shares:</b> {d.rules.forward.whole_shares}</li>
            </ul>
          </Card>
        </>
      )}
    </Async>
  )
}

function ForwardResult({ d }) {
  const vt = d.verdict.startsWith('Plumbing pass') ? 'good' : d.verdict.startsWith('In progress') ? 'muted' : 'bad'
  const mom = d.books.mom || { months: [], checks: {} }
  return (
    <>
      <div className={`rounded-2xl p-5 ring-1 ${TONE[vt]}`}>
        <div className="font-display text-2xl font-extrabold">{d.verdict}</div>
        <p className="mt-1 text-sm text-ink/90">Paper money only, up to {d.last_day}. Rules {d.prereg.hash} {d.prereg.unchanged ? 'unchanged since 1 Dec 2026' : 'CHANGED after registration'}.</p>
      </div>
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        {Object.entries(d.holdings).map(([b, h]) => (
          <Stat key={b} label={BOOKNAMES[b]} value={rs(h.value)} sub={`${h.stocks.length} stocks, cash ${rs(h.cash)}, worst fall ${pc(d.books[b]?.worst_drawdown_pct ?? 0)}`} />
        ))}
      </div>
      <Card title="Month by month: paper account vs the backtest engine" note="Same picks and a return gap under 1 point = the live code does what the backtest assumed.">
        <Table rows={mom.months} empty="The first month completes at the January 2027 rebalance." columns={[
          { key: 'entry', label: 'Month from' },
          { key: 'paper_return_pct', label: 'Paper', align: 'right', render: (v) => <span className={tone(v)}>{pc(v)}</span> },
          { key: 'engine_return_pct', label: 'Engine', align: 'right', render: (v) => pc(v) },
          { key: 'gap_pct', label: 'Gap', align: 'right', render: (v) => pc(v) },
          { key: 'same_picks', label: 'Same picks', render: yes },
          { key: 'paper_cost_rs', label: 'Costs paper / model', align: 'right', render: (v, r) => `${rs(v)} / ${rs(r.engine_cost_rs)}` },
          { key: 'nifty_pct', label: 'Nifty (not judged)', align: 'right', render: (v) => pc(v) },
        ]} />
      </Card>
      <Card title="Momentum book now" note="Educational only: a paper account, not a recommendation.">
        <Table rows={d.holdings.mom.stocks} columns={[
          { key: 'symbol', label: 'Stock', render: (v) => <StockLink symbol={v} /> },
          { key: 'since', label: 'Held since' },
          { key: 'value', label: 'Value', align: 'right', render: (v) => rs(v) },
          { key: 'weight_pct', label: 'Weight', align: 'right', render: (v) => `${v}%` },
        ]} />
      </Card>
    </>
  )
}

function Addons({ a }) {
  const rows = Object.entries(a.books).map(([k, o]) => ({ key: k, ...o, v: a.verdicts[k] }))
  return (
    <Card title="The two add-ons, judged on history" note={`${a.universe}, ${a.period.from} to ${a.period.to}. ${a.rule}`}>
      <Table rows={rows} columns={[
        { key: 'key', label: 'Book', render: (v) => <span className="font-semibold">{BOOKNAMES[v]}</span> },
        { key: 'cagr_pct', label: 'A year', align: 'right', render: (v) => pc(v) },
        { key: 'sharpe', label: 'Sharpe', align: 'right' },
        { key: 'max_dd_pct', label: 'Worst fall', align: 'right', render: (v) => pc(v) },
        { key: 'avg_swaps', label: 'Swaps a month', align: 'right' },
        { key: 'max_weight_after_rebalance_pct', label: 'Largest stock', align: 'right', render: (v) => `${v}%` },
        { key: 'total_cost_pct', label: 'All costs', align: 'right', render: (v) => `${v}%` },
        { key: 'v', label: 'Verdict', render: (v) => (v ? <span className={`rounded-full px-2 py-0.5 text-xs ring-1 ${TONE[v.adopt ? 'good' : 'bad']}`} title={v.why}>{v.adopt ? 'Adopt' : 'Do not adopt'}</span> : <span className="text-xs text-muted">baseline</span>) },
      ]} />
    </Card>
  )
}

// ---------------------------------------------------------------- low-vol portfolio (day 12)
function LowVol() {
  const [v, setV] = useState(0)
  const [source, setSource] = useState('pit')
  const st = useApi(`/api/lab/lowvol?source=${source}${v ? '&refresh=true' : ''}`)
  return (
    <>
      <div className="flex flex-wrap items-center gap-3">
        <Segmented value={source} onChange={setSource} options={[{ value: 'pit', label: 'Point-in-time top 500' }, { value: 'list', label: "Today's Nifty 500 list" }]} />
        <span className="text-xs text-muted">{source === 'pit' ? 'Each month, the 500 most traded shares AT THAT TIME, including later failures.' : 'Only companies that are big today: flatters the past (survivorship bias).'}</span>
      </div>
      <Async state={st} text="Running the low-vol exam with 1,000 random portfolios (up to a minute)...">
        {(d) => (!d.ready ? <Card title="Not ready">{d.reason}</Card> : <LowVolResult d={d} onRerun={() => setV(v + 1)} />)}
      </Async>
    </>
  )
}

const rs = (v) => `Rs ${Math.round(v).toLocaleString('en-IN')}`

function LowVolResult({ d, onRerun }) {
  const c = d.calm, n = d.nifty
  const curve = useMemo(() => [
    { type: 'line', title: `Calmest ${d.top}`, color: '#4f8cff', data: d.curve.map((p) => ({ time: p.time, value: p.calm })) },
    { type: 'line', title: 'Nifty 50', color: '#e2e8f0', data: d.curve.map((p) => ({ time: p.time, value: p.nifty })) },
    { type: 'line', title: `Wildest ${d.top}`, color: '#f59e0b', dashed: true, data: d.curve.map((p) => ({ time: p.time, value: p.wild })) },
  ], [d])
  const row = (name, s, note) => ({ name, note, ...s })
  const rows = [row(`Calmest ${d.top}`, c, 'after all costs'), row('Nifty 50', n, 'index, no costs'), row(`Wildest ${d.top}`, d.wild, 'after all costs'), row('Average stock', d.avg, 'equal money in every stock, no costs')]
  return (
    <>
      <Card title={`Calmest ${d.top} stocks: ${d.universe}, rebalanced every month`}
        note={`At each month's last close: liquid stocks (median traded value at least Rs ${d.rules.min_traded_cr} crore a day) with a year of history, ranked by how much they swung over ${d.rules.vol_days} days. Buy the ${d.top} calmest at the next open. Only stocks that drop out are sold (about ${d.avg_swaps} a month). Rs ${d.capital.toLocaleString('en-IN')} of simulated money, every cost paid.`}>
        <Verdict v={{ word: d.verdict.word, tone: d.verdict.tone, text: d.verdict.why }} />
        <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
          <Stat label="Calmest: return a year" value={pc(c.cagr_pct)} sub={`Nifty ${pc(n.cagr_pct)}`} subClass={tone(c.cagr_pct - n.cagr_pct)} />
          <Stat label="Sharpe (return per risk)" value={c.sharpe} sub={`Nifty ${n.sharpe}`} />
          <Stat label="Worst fall" value={pc(c.max_dd_pct)} sub={`Nifty ${pc(n.max_dd_pct)}`} />
          <Stat label="Luck test" value={`${Math.round(d.luck.p_sharpe * 100)}%`} sub={`of ${d.sims} random portfolios did as well`} />
        </div>
        <p className="mt-3 text-[11px] text-warn">{d.bias_note}</p>
      </Card>
      <Card title="Money over time" note={`${rs(d.capital)} started on ${d.period.from}. Months: ${d.period.months}.`}>
        <Chart series={curve} height={260} format={rs} />
      </Card>
      <Card title="Side by side" note="Sharpe = (return - 6.5% safe rate) / volatility. Beta 1 = moves like the Nifty; below 1 = calmer. Alpha = return the Nifty's moves do not explain.">
        <Table rows={rows} columns={[
          { key: 'name', label: 'Portfolio' }, { key: 'note', label: '' },
          { key: 'cagr_pct', label: 'A year', align: 'right', render: (v) => <span className={tone(v)}>{pc(v)}</span> },
          { key: 'vol_pct', label: 'Swings', align: 'right', render: (v) => `${v}%` },
          { key: 'sharpe', label: 'Sharpe', align: 'right' },
          { key: 'max_dd_pct', label: 'Worst fall', align: 'right', render: (v) => pc(v) },
          { key: 'beta', label: 'Beta', align: 'right', render: (v) => v ?? '-' },
          { key: 'alpha_pct', label: 'Alpha', align: 'right', render: (v) => (v == null ? '-' : pc(v)) },
        ]} />
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Luck test" note={`${d.sims} random portfolios from the same eligible stocks, swapping exactly as many stocks each month. Blue line = ours.`}>
          <Luck hist={d.luck.hist} obs={c.sharpe} fmt={(x) => x.toFixed(2)} label="Sharpe of random portfolios" />
        </Card>
        <Card title="Falling vs rising months" note="The promise of calm stocks is losing less when the market falls.">
          <Table rows={[
            { when: `Nifty fell (${c.down_months} months)`, calm: c.avg_in_falling_pct, nifty: c.nifty_in_falling_pct },
            { when: `Nifty rose (${c.months - c.down_months} months)`, calm: c.avg_in_rising_pct, nifty: c.nifty_in_rising_pct },
          ]} columns={[{ key: 'when', label: 'Month type' },
            { key: 'calm', label: 'Calmest, avg', align: 'right', render: (v) => <span className={tone(v)}>{pc(v)}</span> },
            { key: 'nifty', label: 'Nifty, avg', align: 'right', render: (v) => <span className={tone(v)}>{pc(v)}</span> }]} />
        </Card>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Both halves" note="Sharpe in each half. An edge that lives in one half only is history, not an edge.">
          <Table rows={d.halves.map((h) => ({ half: `${h.half} (${h.from} to ${h.to})`, calm: h.calm.sharpe, nifty: h.nifty.sharpe, wild: h.wild.sharpe }))} columns={[
            { key: 'half', label: 'Period' }, { key: 'calm', label: 'Calmest', align: 'right' }, { key: 'nifty', label: 'Nifty', align: 'right' }, { key: 'wild', label: 'Wildest', align: 'right' }]} />
        </Card>
        <Card title="Year by year" note="Return in each calendar year (part years at the ends).">
          <Table rows={d.years} columns={[
            { key: 'year', label: 'Year' }, { key: 'months', label: 'Months', align: 'right' },
            { key: 'calm_pct', label: 'Calmest', align: 'right', render: (v) => <span className={tone(v)}>{pc(v)}</span> },
            { key: 'nifty_pct', label: 'Nifty', align: 'right', render: (v) => <span className={tone(v)}>{pc(v)}</span> },
            { key: 'wild_pct', label: 'Wildest', align: 'right', render: (v) => pc(v) },
            { key: 'excess_pct', label: 'Calm - Nifty', align: 'right', render: (v) => <span className={`font-semibold ${tone(v)}`}>{pc(v)}</span> }]} />
        </Card>
      </div>
      <Card title={`What the rule would hold now (as of ${d.now.as_of})`} note="Logged once a month to data/lab/lowvol_picks.csv, so the coming months grade it on data nobody has seen (forward test). Educational only: a rule that failed its exam is not a reason to buy anything.">
        <Table rows={d.now.picks} columns={[
          { key: 'symbol', label: 'Stock', render: (v) => <StockLink symbol={v} /> }, { key: 'sector', label: 'Sector' },
          { key: 'vol_pct', label: 'Swings a year', align: 'right', render: (v) => `${v}%` },
          { key: 'traded_cr', label: 'Traded a day', align: 'right', render: (v) => `Rs ${v} cr` }]} />
        <p className="mt-2 text-[11px] text-muted">Sector mix last month: {d.sector_mix.map((s) => `${s.sector} ${s.stocks}`).join(' · ')}. Calm portfolios tend to pile into a few defensive sectors.</p>
      </Card>
      <button onClick={onRerun} className="inline-flex items-center gap-2 self-start rounded-full px-4 py-2 text-sm text-accent ring-1 ring-accent/40 hover:bg-accent/10"><Play size={15} />Re-run on the latest data</button>
    </>
  )
}

// ---------------------------------------------------------------- log
function Log() {
  const st = useApi('/api/lab/history')
  return (
    <Async state={st}>
      {(d) => (
        <Card title={`${d.tested} different rules tested`} note="Every exam is written down. If you test 20 rules, about 1 will pass the 5% luck test by pure chance: that is the multiple testing problem.">
          <Table rows={d.rows} empty="No rules tested yet." columns={[
            { key: 'time', label: 'When', render: (v) => String(v).replace('T', ' ').slice(0, 16) },
            { key: 'name', label: 'Name' }, { key: 'trades', label: 'Trades', align: 'right' },
            { key: 'avg_excess_pct', label: 'vs Nifty', align: 'right', render: (v) => <span className={tone(v)}>{pc(v)}</span> },
            { key: 'p_luck', label: 'Luck', align: 'right', render: (v) => (v == null || Number.isNaN(v) ? '-' : `${Math.round(v * 100)}%`) },
            { key: 'verdict', label: 'Verdict' },
          ]} />
        </Card>
      )}
    </Async>
  )
}


