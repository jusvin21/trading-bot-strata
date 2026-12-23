// StockLink.jsx - every stock name in the app. Rest the mouse on it (or Tab to it) and a
// card shows the essentials; click opens the 5-minute report.
// The hover behaviour itself lives in HoverCard.jsx; this file only says WHAT the card shows.
// A module-level cache means each stock's card is downloaded once per visit.
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, pct, rs, tone } from '../api'
import { RiskBadge } from './ui'
import HoverCard, { Skeleton } from './HoverCard'

const cache = new Map()
function getCard(sym) {
  if (!cache.has(sym)) cache.set(sym, api(`/api/card/${encodeURIComponent(sym)}`).catch((e) => { cache.delete(sym); throw e }))
  return cache.get(sym)
}

export default function StockLink({ symbol, className = '' }) {
  const prefetch = useCallback(() => { getCard(symbol).catch(() => {}) }, [symbol])
  return (
    <HoverCard prefetch={prefetch} width={360} height={470}
      trigger={(p) => (
        <Link {...p} to={`/report/${encodeURIComponent(symbol)}`}
          className={`font-medium text-accent underline decoration-accent/30 decoration-dotted underline-offset-4 transition-colors hover:text-violet hover:decoration-violet ${className}`}>
          {symbol}
        </Link>
      )}>
      <CardLoader symbol={symbol} />
    </HoverCard>
  )
}

function CardLoader({ symbol }) {
  const [state, setState] = useState({})
  useEffect(() => {
    let alive = true
    getCard(symbol).then((card) => alive && setState({ card })).catch((err) => alive && setState({ err }))
    return () => { alive = false }
  }, [symbol])
  if (state.err) return <p className="p-5 text-bad">Could not load {symbol}. Is the server running?</p>
  if (!state.card) return <Skeleton />
  return <div className="relative p-5"><Card c={state.card} /></div>
}

function Spark({ a, b }) {
  const all = [...a, ...b]
  const lo = Math.min(...all), hi = Math.max(...all)
  const pts = (s) => s.map((v, i) => `${(i / (s.length - 1)) * 300},${48 - ((v - lo) / (hi - lo || 1)) * 44 - 2}`).join(' ')
  const up = a[a.length - 1] >= a[0]
  const col = up ? '#22c55e' : '#f43f5e'
  return (
    <svg viewBox="0 0 300 48" className="h-14 w-full" role="img" aria-label="6-month price vs Nifty">
      <defs>
        <linearGradient id="sparkfill" x1="0" x2="0" y1="0" y2="1">
          <stop offset="0%" stopColor={col} stopOpacity="0.35" />
          <stop offset="100%" stopColor={col} stopOpacity="0" />
        </linearGradient>
      </defs>
      <polygon points={`0,48 ${pts(a)} 300,48`} fill="url(#sparkfill)" />
      <polyline points={pts(b)} fill="none" stroke="#94a3b8" strokeWidth="1.2" strokeDasharray="3 3" />
      <polyline points={pts(a)} fill="none" stroke={col} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  )
}

const PART_TONE = { Strong: 'bg-good/15 text-good', OK: 'bg-warn/10 text-warn', Weak: 'bg-bad/15 text-bad' }
const WORD = { Strong: ['text-good', '#22c55e', 'bar-good'], Mixed: ['text-warn', '#fbbf24', 'bar-warn'], Weak: ['text-bad', '#f43f5e', 'bar-bad'] }

// Score ring: a circle whose filled arc is the verdict score out of 100.
function Ring({ score, color }) {
  const r = 22, c = 2 * Math.PI * r
  return (
    <svg viewBox="0 0 56 56" className="h-14 w-14 -rotate-90">
      <circle cx="28" cy="28" r={r} fill="none" stroke="#243049" strokeWidth="6" />
      <circle cx="28" cy="28" r={r} fill="none" stroke={color} strokeWidth="6" strokeLinecap="round"
        strokeDasharray={`${(score / 100) * c} ${c}`} style={{ filter: `drop-shadow(0 0 4px ${color})` }} />
      <text x="28" y="33" textAnchor="middle" className="rotate-90 fill-ink font-bold" style={{ fontSize: 15, transformOrigin: '28px 28px' }}>{score}</text>
    </svg>
  )
}

function Card({ c }) {
  const v = c.verdict
  const [wordCls, wordHex, strip] = WORD[v.word] || ['text-muted', '#94a3b8', 'bar-accent']
  return (
    <div className="space-y-3">
      <div className={`absolute inset-x-0 top-0 h-1 ${strip}`} />
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="font-display text-base font-bold">{c.symbol}</div>
          <div className="truncate text-xs text-muted">{c.name}</div>
        </div>
        <div className="text-right">
          <div className="num font-display text-base font-bold">{rs(c.price, 2)}</div>
          <span className={`num inline-block rounded-full px-2 py-0.5 text-xs font-semibold ${c.change_pct >= 0 ? 'bg-good/15 text-good' : 'bg-bad/15 text-bad'}`}>{pct(c.change_pct, 2)}</span>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
        {c.industry && <span>{c.industry}</span>}
        {c.city && <span>· {c.city}</span>}
        <RiskBadge group={c.group} />
      </div>
      {c.leader && <div className="text-xs text-muted">Led by <span className="text-ink">{c.leader.name}</span> ({c.leader.title})</div>}

      <div>
        <Spark a={c.spark} b={c.spark_nifty} />
        <div className="flex justify-between text-[11px] text-muted">
          <span>6 months: <b className={tone(c.ret_6m)}>{pct(c.ret_6m)}</b></span>
          <span>Nifty (dashed): {pct(c.nifty_6m)}</span>
        </div>
      </div>

      {v.score != null && (
        <div className="flex items-center gap-3 rounded-xl border border-line/60 bg-panel-2/70 p-3">
          <Ring score={v.score} color={wordHex} />
          <div className="flex-1">
            <div className="flex items-baseline justify-between">
              <span className="text-[11px] uppercase tracking-wide text-muted">Verdict</span>
              <b className={`font-display text-lg ${wordCls}`}>{v.word}</b>
            </div>
            <div className="mt-1.5 grid grid-cols-4 gap-1 text-center text-[10px]">
              {['Trend', 'Quality', 'Value', 'Calm'].map((p) => (
                <div key={p}><div className="text-muted">{p}</div>
                  <div className={`mt-0.5 rounded-full px-1 py-0.5 font-semibold ${PART_TONE[v.part_words[p]] || 'text-muted'}`}>{v.part_words[p] || 'n/a'}</div></div>
              ))}
            </div>
          </div>
        </div>
      )}
      {c.top_grow[0] && <p className="rounded-lg border-l-2 border-good bg-good/5 px-3 py-1.5 text-xs"><span className="font-semibold text-good">▲ Could grow:</span> {c.top_grow[0]}</p>}
      {c.top_danger[0] && <p className="rounded-lg border-l-2 border-bad bg-bad/5 px-3 py-1.5 text-xs"><span className="font-semibold text-bad">▼ Danger:</span> {c.top_danger[0]}</p>}
      {c.macro_flags.length > 0 && <p className="text-xs text-muted">Moves with outside forces: {c.macro_flags.join(', ')}</p>}

      <div className="flex items-center justify-between border-t border-line/60 pt-2.5 text-xs">
        <Link to={`/learn#${c.term.id}`} className="text-muted hover:text-ink" title={c.term.one_line}>
          Learn: <span className="text-accent">{c.term.term}</span>
        </Link>
        <Link to={`/report/${encodeURIComponent(c.symbol)}`} className="text-accent">5-minute report →</Link>
      </div>
      <p className="text-[10px] text-muted/80">{v.label} Data as of {c.as_of}.</p>
    </div>
  )
}


