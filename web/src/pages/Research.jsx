// Research.jsx - the honest evidence: what each improvement did out-of-sample,
// the walk-forward test, and the one-shot holdout exam.
import { useMemo, useState } from 'react'
import { num, pct, tone, useApi } from '../api'
import Chart, { COLORS } from '../components/Chart'
import { Async, Card, Page, Stat, Table } from '../components/ui'

export default function Research() {
  const cmp = useApi('/api/comparison')
  const hold = useApi('/api/holdout')
  const [runWf, setRunWf] = useState(false)
  return (
    <Page title="Research & holdout" subtitle="Backtests flatter. These three tests are the ones that tell the truth, in order of strictness.">
      <Card title="1. The final exam: holdout (run once, can't be re-taken)"
        note="The last 12 months were locked away until the strategy was final, then tested exactly once. Every run is logged, so re-takes would show.">
        <Async state={hold}>
          {(h) => h.runs.length ? (
            <>
              {(() => {
                const r = h.runs[0]
                return (
                  <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                    <Stat label="Holdout return" value={pct(r['Total return %'], 2)} subClass={tone(r['Total return %'])} sub={`from ${h.start}`} />
                    <Stat label="Sharpe" value={num(r.Sharpe)} />
                    <Stat label="Max drawdown" value={pct(r['Max drawdown %'])} />
                    <Stat label="Times run" value={h.runs.length} sub={h.runs.length === 1 ? 'clean: used once' : 'warning: re-taken'} subClass={h.runs.length === 1 ? 'text-good' : 'text-bad'} />
                  </div>
                )
              })()}
              <p className="mt-3 text-sm text-muted">Nifty 50 over the same holdout, at the time of the run: −0.10%, Sharpe −0.37. The bot lost to simply holding the index. That is the honest result, and it is why the predictor is the next step.</p>
            </>
          ) : <p className="text-sm text-muted">Holdout not run yet.</p>}
        </Async>
      </Card>

      <Card title="2. What each improvement did (walk-forward, unseen data)"
        note="Each change was kept only if it improved the out-of-sample Sharpe. Most ideas that sound smart did not.">
        <Async state={cmp}>
          {(rows) => <Table rows={rows} columns={[
            { key: 'Change', label: 'Change' },
            { key: 'Return %', label: 'Return', align: 'right', render: (v) => pct(v) },
            { key: 'Sharpe', label: 'Sharpe', align: 'right', render: (v) => num(v) },
            { key: 'Max DD %', label: 'Max DD', align: 'right', render: (v) => pct(v) },
            { key: 'Trades', label: 'Trades', align: 'right', render: (v) => (v == null ? '-' : num(v, 0)) },
            { key: 'Kept', label: 'Kept', render: (v) => <span className={v === 'yes' ? 'text-good' : 'text-muted'}>{v}</span> },
          ]} />}
        </Async>
      </Card>

      <Card title="3. Walk-forward: tune on 18 months, test on the next 6, slide, repeat"
        note="The day 3 baseline. Only the test periods are stitched together below.">
        {runWf ? <WalkForward /> : (
          <button onClick={() => setRunWf(true)} className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white">
            Show walk-forward (about a minute the first time, instant after)
          </button>
        )}
      </Card>
    </Page>
  )
}

function WalkForward() {
  const st = useApi('/api/walkforward')
  return (
    <Async state={st} text="Running 4 windows × 12 settings with real costs (about a minute)...">
      {(d) => <WF d={d} />}
    </Async>
  )
}

function WF({ d }) {
  const s = d.summary['Out-of-sample strategy'], n = d.summary['Nifty 50 same dates']
  const series = useMemo(() => [
    { type: 'line', title: 'Bot (unseen periods only)', color: COLORS.bot, data: d.equity },
    { type: 'line', title: 'Nifty 50', color: COLORS.nifty, dashed: true, data: d.nifty },
  ], [d])
  const drop = d.avg_test_sharpe - d.avg_train_sharpe
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Avg Sharpe when tuning" value={num(d.avg_train_sharpe)} />
        <Stat label="Avg Sharpe on unseen data" value={num(d.avg_test_sharpe)} sub={`${num(drop)} vs tuning`} subClass={tone(drop)} />
        <Stat label="Out-of-sample return" value={pct(s['Total return %'])} sub={`Nifty ${pct(n['Total return %'])}`} />
        <Stat label="Out-of-sample Sharpe" value={num(s.Sharpe)} sub={`Nifty ${num(n.Sharpe)}`} />
      </div>
      <Chart series={series} height={300} />
      <Table rows={d.windows} columns={[
        { key: 'Window', label: '#' }, { key: 'Train', label: 'Tuned on' }, { key: 'Test', label: 'Tested on' },
        { key: 'Chosen fast/slow', label: 'Picked' },
        { key: 'Train Sharpe', label: 'Train Sharpe', align: 'right', render: (v) => num(v) },
        { key: 'Test Sharpe', label: 'Test Sharpe', align: 'right', render: (v) => <span className={tone(v)}>{num(v)}</span> },
        { key: 'Test return %', label: 'Test return', align: 'right', render: (v) => pct(v) },
        { key: 'Nifty return %', label: 'Nifty', align: 'right', render: (v) => pct(v) },
      ]} />
    </div>
  )
}
