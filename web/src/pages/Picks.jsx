// Picks.jsx - the OLD home page: 5 stocks for each risk level, explained.
// Day 19: moved off the home page. This bot failed its locked holdout (-2.8% vs a flat Nifty);
// the page stays for learning, with that label on top.
// REACT IDEAS: two API calls (profile, picks), useState for which card is opened,
// .map() to turn an array of stocks into an array of cards.
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { RISK, rs, pct, num, useApi } from '../api'
import { Async, Card, Honest, Page, RiskBadge, ScoreBar } from '../components/ui'
import StockLink from '../components/StockLink'

export default function Picks() {
  const profile = useApi('/api/profile')
  const budget = profile.data?.budget || 100000
  const picks = useApi(profile.data ? `/api/picks?budget=${budget}` : null)
  const mine = profile.data?.risk || 'Medium'

  return (
    <Page
      title="Old bot's picks (failed its test)"
      subtitle="Every Nifty 50 stock is sorted into Low, Medium or High risk by how much it has swung in the last year. Inside each group the analyst panel ranks them. Your risk level is highlighted."
      actions={
        <Link to="/profile" className="bar-accent rounded-full px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-accent/30 transition hover:brightness-110">
          {profile.data?.saved ? <>Profile: <b className={RISK[mine].text}>{mine}</b> · {rs(budget)}</> : 'Take the 1-minute risk quiz →'}
        </Link>
      }
    >
      <Async state={picks} text="Ranking stocks...">
        {(d) => (
          <>
            <Honest><b>This bot failed its locked holdout year: it lost 2.8% while the Nifty was flat.</b> Its picks are kept here for learning only. The tested rule is on the Momentum books page. {d.honesty} Data as of {d.as_of}.</Honest>
            <div className="grid gap-5 lg:grid-cols-3">
              {['Low', 'Medium', 'High'].map((g) => (
                <div key={g} className={`space-y-3 ${g === mine ? '' : 'opacity-70 hover:opacity-100'} transition`}>
                  <div className={`flex items-center justify-between rounded-2xl border ${RISK[g].border} bg-gradient-to-r ${RISK[g].grad} to-transparent px-4 py-3`}>
                    <div className="flex items-center gap-2.5">
                      <span className={`text-xl`}>{ICON[g]}</span>
                      <span className={`font-display text-lg font-bold ${RISK[g].text}`}>{RISK[g].label}</span>
                    </div>
                    {g === mine && <span className="rounded-full bg-accent/20 px-2.5 py-0.5 text-xs font-semibold text-accent ring-1 ring-accent/40">Your level</span>}
                  </div>
                  {d.groups[g].map((s, i) => <PickCard key={s.symbol} s={s} rank={i + 1} group={g} budget={budget} />)}
                </div>
              ))}
            </div>
            <Card title="How to read a card">
              <ul className="grid gap-2 text-sm text-muted md:grid-cols-2">
                <li><b className="text-ink">Panel score</b>: the analysts' combined vote today. Higher is more bullish. It ranks; it does not promise.</li>
                <li><b className="text-ink">Typical 1-month range</b>: today's price ± one month's usual swing (one standard deviation). About 2 months in 3 end inside it; 1 in 3 do not.</li>
                <li><b className="text-ink">Bot says BUY</b>: the live strategy's entry rules are met today. <b className="text-ink">Watch</b>: ranked high but a rule is not met.</li>
                <li><b className="text-ink">Shares for budget</b>: your budget split equally across 5 stocks, before charges.</li>
              </ul>
            </Card>
          </>
        )}
      </Async>
    </Page>
  )
}

const ICON = { Low: '🛡️', Medium: '⚖️', High: '🚀' }
const STRIP = { Low: 'bar-good', Medium: 'bar-warn', High: 'bar-bad' }

function PickCard({ s, rank, group }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="glass lift relative overflow-hidden rounded-2xl border border-line/70 p-5">
      <div className={`absolute inset-x-0 top-0 h-1 ${STRIP[group]}`} />
      <div className="flex items-start justify-between gap-2">
        <div className="flex items-center gap-3">
          <span className="font-display flex h-9 w-9 items-center justify-center rounded-xl bg-panel-2 text-sm font-bold text-muted ring-1 ring-line">#{rank}</span>
          <StockLink symbol={s.symbol} className="font-display text-lg" />
        </div>
        <div className="text-right">
          <div className="num font-display text-lg font-bold">{rs(s.price, 2)}</div>
          <span className={`mt-1 inline-block rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
            s.signal ? 'bg-good/15 text-good ring-1 ring-good/40' : 'bg-panel-2 text-muted'}`}>
            {s.signal ? 'Bot says BUY' : 'Watch'}
          </span>
        </div>
      </div>

      <div className="mt-3">
        <div className="mb-1 flex justify-between text-xs text-muted">
          <span>Panel score</span><b className="num text-ink">{num(s.panel_score)}</b>
        </div>
        <ScoreBar score={s.panel_score} max={4} />
      </div>

      <div className="mt-4 rounded-xl border border-line/50 bg-gradient-to-r from-bad/10 via-panel-2/60 to-good/10 px-3 py-2.5">
        <div className="text-xs text-muted">Typical 1-month range (±{num(s.monthly_sigma, 1)}%)</div>
        <div className="num mt-0.5 text-sm">
          <span className="text-bad">{rs(s.range_low)}</span>
          <span className="text-muted"> to </span>
          <span className="text-good">{rs(s.range_high)}</span>
        </div>
      </div>

      <dl className="num mt-3 grid grid-cols-3 gap-2 text-xs">
        <div className="rounded-lg bg-panel-2/60 px-2 py-1.5"><dt className="text-muted">Volatility</dt><dd className="font-semibold">{num(s.volatility, 0)}%/yr</dd></div>
        <div className="rounded-lg bg-panel-2/60 px-2 py-1.5"><dt className="text-muted">Beta</dt><dd className="font-semibold">{num(s.beta)}</dd></div>
        <div className="rounded-lg bg-panel-2/60 px-2 py-1.5"><dt className="text-muted">Worst fall</dt><dd className="font-semibold text-bad">{pct(s.max_drawdown, 0)}</dd></div>
      </dl>
      <div className="mt-2 text-xs text-muted">Shares for your budget: <b className="text-ink">{s.shares_for_budget}</b></div>

      <button onClick={() => setOpen(!open)} className="mt-3 rounded-full border border-accent/40 px-3 py-1 text-xs font-medium text-accent transition hover:bg-accent/10">
        {open ? 'Hide reasons' : 'Why this stock?'}
      </button>
      {open && (
        <ul className="mt-2 space-y-2">
          {s.reasons.map((r) => (
            <li key={r.name} className="text-xs">
              <div className="flex justify-between"><b>{r.name}</b><span className="num">{num(r.score)}</span></div>
              <ScoreBar score={r.score} />
              <p className="mt-1 text-muted">{r.reason}</p>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
