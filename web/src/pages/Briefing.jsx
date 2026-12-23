// Briefing.jsx - the Founder's note: a daily one-page briefing.
//   1. The note itself (3 short paragraphs, signed)
//   2. The world: the 10 biggest economies' stock markets + what everyone watches (oil, gold...)
//   3. India corner: indices, breadth, sectors, top movers, market headlines
//   4. 10 insights of the day
//   5. Why did it move? Each big mover split into market / sector / company parts + headlines
// Every number comes from /api/briefing, which bot/briefing.py builds from downloaded data.
//
// REACT IDEAS: polling (ask /status every 2 s while a refresh runs), a `version` number in the
// URL to force a fresh fetch, small presentational components (Flag, Pct, MiniSpark).
import { useEffect, useState } from 'react'
import {
  Activity, ArrowDownRight, ArrowUpRight, Bot, Flame, Fuel, Gauge, Globe2, IndianRupee, Layers,
  Newspaper, RefreshCw, Repeat, Sparkles, TrendingUp, Volume2,
} from 'lucide-react'
import { api, useApi } from '../api'
import { Async, Card, Page } from '../components/ui'
import StockLink from '../components/StockLink'
import Expand from '../components/Expand'
import HoverCard from '../components/HoverCard'

// What each insight means and how to use it. General lessons; where a number is quoted it
// comes from this bot's own pattern screen (step9_screen.py, Nifty 50, Nov 2021 - Nov 2026).
const LESSON = {
  market: 'The index is the tide; breadth (how many stocks rose) says whether most boats rose or just a few heavyweights. A rise with weak breadth is fragile.',
  up: 'A big one-day rise is not a buy signal by itself. Check the split below: if the sector rose too it is a theme; if only this stock rose, look for the news.',
  down: 'A sharp fall on heavy volume usually means new information. Falling with the whole market is the tide; falling alone needs a reason before anyone "buys the dip".',
  sector: 'Money rotates between sectors. One day\'s best sector is mostly noise; the same sector leading for weeks is a trend worth studying.',
  volume: 'Volume is conviction. A move on 3x normal volume means many traders acted on something; a move on thin volume can reverse easily.',
  levels: 'A 52-week high means every holder from the last year is in profit. In this bot\'s own test, buying 52-week highs on the Nifty 50 was no better than luck, so treat it as context, not a signal.',
  streak: 'A streak can mean steady selling or buying by big funds. In this bot\'s test, both momentum and reversal rules came out as luck, so a streak alone predicts little.',
  oil: 'India imports most of its crude oil. Dearer oil usually weakens the rupee and hurts paint, tyre, airline and oil-marketing companies; cheaper oil helps them.',
  fear: 'India VIX is the move the options market expects over the next 30 days. In this bot\'s test, the 20 days after a VIX spike returned +2.56% on average vs +0.70% for all days: fear has often been a better time to buy than calm.',
  world: 'Markets close at different times, so India reacts to the US session of the night before. In this bot\'s test, the US close and Nifty\'s next opening gap had a correlation of 0.52.',
  rupee: 'A weaker rupee helps exporters paid in dollars (IT, pharma) and hurts importers. Foreign investors lose on a falling rupee, so they sometimes sell Indian shares.',
  bot: 'What the paper bot did today. Every order fills at the next day\'s open, after real brokerage, STT and GST, like a real end-of-day trader. Simulated money only.',
}

// Why each "world watches" series matters to an Indian investor (general lessons).
const WATCH_WHY = {
  'BZ=F': 'India buys most of its oil abroad, so Brent feeds into petrol prices, inflation, the rupee and company costs.',
  'GC=F': 'Gold rises when people are scared or expect inflation; Indians are among the world\'s biggest gold buyers.',
  'INR=X': 'Rupees per US dollar. Up means a weaker rupee: good for IT and pharma exporters, bad for importers.',
  '^TNX': 'The US 10-year government bond yield. When it rises, safe US bonds pay more and foreign money can leave markets like India.',
  'BTC-USD': 'Bitcoin trades 24x7 and is a rough gauge of how much risk traders want. In this bot\'s test its link to Nifty stocks was weak.',
}

const flag = (code) => (code ? String.fromCodePoint(...[...code].map((c) => 0x1f1a5 + c.charCodeAt(0))) : '')
const fmtNum = (v, dp = 2) => (v == null ? '-' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: dp, minimumFractionDigits: dp }))
const ago = (iso) => {
  if (!iso) return ''
  const m = Math.round((Date.now() - new Date(iso).getTime()) / 60000)
  return m < 60 ? `${m} min ago` : m < 48 * 60 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} days ago`
}

function Pct({ v, big }) {
  if (v == null) return <span className="text-muted">-</span>
  const up = v >= 0
  return (
    <span className={`num inline-flex items-center gap-0.5 rounded-full px-2 py-0.5 font-semibold ${big ? 'text-sm' : 'text-xs'} ${up ? 'bg-good/15 text-good' : 'bg-bad/15 text-bad'}`}>
      {up ? <ArrowUpRight size={12} /> : <ArrowDownRight size={12} />}{up ? '+' : ''}{v.toFixed(2)}%
    </span>
  )
}

function MiniSpark({ data, up }) {
  if (!data?.length) return null
  const lo = Math.min(...data), hi = Math.max(...data)
  const pts = data.map((v, i) => `${(i / (data.length - 1)) * 100},${30 - ((v - lo) / (hi - lo || 1)) * 26 - 2}`).join(' ')
  const c = up ? '#22c55e' : '#f43f5e'
  const id = `g${Math.round(lo * 100)}${data.length}${up ? 'u' : 'd'}`
  return (
    <svg viewBox="0 0 100 30" preserveAspectRatio="none" className="h-9 w-full">
      <defs><linearGradient id={id} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor={c} stopOpacity=".35" /><stop offset="1" stopColor={c} stopOpacity="0" /></linearGradient></defs>
      <polygon points={`0,30 ${pts} 100,30`} fill={`url(#${id})`} />
      <polyline points={pts} fill="none" stroke={c} strokeWidth="1.6" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
    </svg>
  )
}

// The last 22 trading days (about a month): bigger chart, low/high, and where today sits.
function MonthRange({ s, last }) {
  if (!s?.length) return null
  const lo = Math.min(...s), hi = Math.max(...s)
  const at = hi > lo ? ((last - lo) / (hi - lo)) * 100 : 50
  const fromHi = (last / hi - 1) * 100
  return (
    <div className="mt-3 border-t border-line/50 pt-3">
      <MiniSpark data={s} up={s[s.length - 1] >= s[0]} />
      <div className="mt-2 flex justify-between text-[11px] text-muted"><span>1-month low</span><span>1-month high</span></div>
      <div className="relative mt-1 h-2 rounded-full bg-gradient-to-r from-bad/60 via-warn/50 to-good/60">
        <span className="absolute -top-1 h-4 w-1.5 -translate-x-1/2 rounded-full bg-ink shadow" style={{ left: `${at}%` }} />
      </div>
      <div className="num mt-1 flex justify-between text-[11px]"><span>{fmtNum(lo)}</span><span>{fmtNum(hi)}</span></div>
      <p className="mt-1.5 text-[11px] text-muted">{fromHi > -0.05 ? 'At its 1-month high.' : <>{Math.abs(fromHi).toFixed(1)}% below its 1-month high.</>}</p>
    </div>
  )
}

const KIND = {
  market: [Activity, 'text-accent', 'bg-accent/15'], up: [TrendingUp, 'text-good', 'bg-good/15'],
  down: [ArrowDownRight, 'text-bad', 'bg-bad/15'], sector: [Layers, 'text-violet', 'bg-violet/15'],
  volume: [Volume2, 'text-cyan', 'bg-cyan/15'], levels: [Sparkles, 'text-warn', 'bg-warn/15'],
  streak: [Repeat, 'text-pink', 'bg-pink/15'], oil: [Fuel, 'text-warn', 'bg-warn/15'],
  fear: [Gauge, 'text-bad', 'bg-bad/15'], world: [Globe2, 'text-cyan', 'bg-cyan/15'],
  rupee: [IndianRupee, 'text-good', 'bg-good/15'], bot: [Bot, 'text-accent', 'bg-accent/15'],
}

export default function Briefing() {
  const [version, setVersion] = useState(0)
  const [status, setStatus] = useState(null)
  const st = useApi(`/api/briefing?v=${version}`)

  // While a refresh runs on the server, ask every 2 s whether it is done.
  useEffect(() => {
    if (!status?.running) return
    const t = setInterval(async () => {
      const s = await api('/api/briefing/status').catch(() => null)
      if (s && !s.running) { setStatus(s); setVersion((v) => v + 1) }
    }, 2000)
    return () => clearInterval(t)
  }, [status?.running])

  const refresh = async () => setStatus(await api('/api/briefing/refresh?update_prices=true', { method: 'POST' }).catch((e) => ({ error: e.message })))
  const running = status?.running || st.data?.status?.running

  return (
    <Page
      title="Founder's note"
      subtitle="The day in markets on one page: the world's 10 biggest economies, an India corner, 10 insights, and why the big movers moved. Every number has a source; headlines are clues, not proof."
      actions={
        <button onClick={refresh} disabled={running}
          className="bar-accent inline-flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold text-white shadow-lg shadow-accent/30 transition hover:brightness-110 disabled:opacity-60">
          <RefreshCw size={16} className={running ? 'animate-spin' : ''} />
          {running ? 'Writing today\'s note... (about a minute)' : 'Refresh now'}
        </button>
      }
    >
      {status?.error && <div className="rounded-2xl border border-bad/40 bg-bad/10 p-4 text-sm">Refresh failed: {status.error}</div>}
      <Async state={st} text="Loading the note...">
        {(d) => (d.ready ? <Body d={d} /> : (
          <Card title="No note yet">
            <p className="text-sm text-muted">Click <b className="text-ink">Refresh now</b>. It downloads the world's markets and today's headlines (about a minute). After that, the daily bot run updates it every evening.</p>
          </Card>
        ))}
      </Async>
    </Page>
  )
}

function Body({ d }) {
  return (
    <>
      <Note d={d} />
      <World d={d} />
      <India d={d} />
      <Insights d={d} />
      <Movers d={d} />
      <p className="text-xs leading-relaxed text-muted">{d.method}</p>
    </>
  )
}

function Note({ d }) {
  const initial = (d.founder || 'F').trim()[0]
  return (
    <section className="glass relative overflow-hidden rounded-3xl border border-line/70 p-8 lg:p-10">
      <div className="absolute inset-y-0 left-0 w-1.5 bg-gradient-to-b from-accent via-violet to-pink" />
      <div className="absolute -right-20 -top-20 h-64 w-64 rounded-full bg-violet/10 blur-3xl" />
      <div className="mb-5 flex flex-wrap items-center gap-3 text-xs text-muted">
        <span className="rounded-full bg-accent/15 px-3 py-1 font-semibold uppercase tracking-wider text-accent">Market day {d.market_day}</span>
        <span>Written {new Date(d.generated_at).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })} ({ago(d.generated_at)})</span>
      </div>
      <div className="font-display max-w-4xl space-y-4 text-lg leading-relaxed text-ink/95 lg:text-xl">
        {d.note.map((p, i) => <p key={i} className={i === 0 ? 'first-letter:float-left first-letter:mr-2 first-letter:text-5xl first-letter:font-extrabold first-letter:text-accent' : ''}>{p}</p>)}
      </div>
      <div className="mt-6 flex items-center gap-3">
        <span className="bar-accent font-display flex h-11 w-11 items-center justify-center rounded-full text-lg font-bold text-white shadow-lg shadow-accent/30">{initial}</span>
        <div>
          <div className="font-display font-bold">{d.founder}</div>
          <div className="text-xs text-muted">Founder, NSE Paper Bot · written automatically from today's numbers</div>
        </div>
      </div>
    </section>
  )
}

function World({ d }) {
  return (
    <Card title="The world: 10 biggest economies" note="Ranked by GDP (IMF, October 2026 outlook). Each market's latest close; they close at different times, so 'today' differs by time zone.">
      <div className="grid items-start gap-3 sm:grid-cols-2 lg:grid-cols-5">
        {d.world.map((w, i) => (
          <Expand key={w.code} hint="Hover for the month"
            className={`rounded-2xl border p-4 ${w.code === 'IN' ? 'border-accent/50 bg-accent/5' : 'border-line/60 bg-panel-2/50'}`}
            summary={<>
            <div className="flex items-start justify-between gap-2">
              <div>
                <div className="text-[10px] font-semibold uppercase tracking-wider text-muted">#{i + 1}</div>
                <div className="font-display flex items-center gap-1.5 font-bold"><span className="text-lg">{flag(w.code)}</span>{w.country}</div>
                <div className="text-xs text-muted">{w.index}</div>
              </div>
              {!w.missing && <Pct v={w.day_pct} />}
            </div>
            {w.missing ? <p className="mt-3 text-xs text-muted">No free data for this index today.</p> : (
              <>
                <div className="num font-display mt-2 text-lg font-bold">{fmtNum(w.last)}</div>
                <MiniSpark data={w.spark} up={w.month_pct >= 0} />
                <div className="flex justify-between text-[11px] text-muted"><span>1 month <b className={w.month_pct >= 0 ? 'text-good' : 'text-bad'}>{w.month_pct >= 0 ? '+' : ''}{w.month_pct.toFixed(1)}%</b></span><span>{w.as_of}</span></div>
              </>
            )}
            </>}>
            {!w.missing && <MonthRange s={w.spark} last={w.last} />}
          </Expand>
        ))}
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {d.watch.filter((w) => !w.missing).map((w) => (
          <HoverCard key={w.ticker} width={320} height={220}
            trigger={(p) => (
              <span {...p} tabIndex={0} className="inline-flex cursor-help items-center gap-2 rounded-full border border-line/60 bg-panel-2/60 px-3 py-1.5 text-xs transition hover:border-accent/50 hover:bg-accent/10">
                <span className="text-muted">{w.name}</span>
                <b className="num">{fmtNum(w.last)}</b>
                <span className="text-muted">{w.unit}</span>
                <Pct v={w.day_pct} />
              </span>
            )}>
            <div className="p-4">
              <div className="flex items-baseline justify-between gap-2">
                <b className="font-display text-base">{w.name}</b><Pct v={w.day_pct} />
              </div>
              <div className="num mt-1 text-xl font-bold">{fmtNum(w.last)} <span className="text-xs font-normal text-muted">{w.unit}</span></div>
              <MonthRange s={w.spark} last={w.last} />
              <p className="mt-2 text-xs leading-relaxed text-muted">{WATCH_WHY[w.ticker]}</p>
              <p className="mt-2 text-[10px] text-muted">Yahoo Finance {w.ticker}, close of {w.as_of}</p>
            </div>
          </HoverCard>
        ))}
      </div>
    </Card>
  )
}

function India({ d }) {
  const i = d.india
  const maxAbs = Math.max(...i.sectors.map((s) => Math.abs(s.avg_pct)), 0.5)
  return (
    <section className="glass relative overflow-hidden rounded-2xl border border-line/70 p-6">
      <div className="absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-[#ff9933] via-white/80 to-[#138808]" />
      <h2 className="flex items-center gap-2.5 text-base font-bold"><span className="text-xl">{flag('IN')}</span>India corner</h2>
      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        {i.indices.map((x) => (
          <div key={x.ticker} className="stat glass lift relative overflow-hidden rounded-2xl border border-line/70 px-5 py-4">
            <div className="text-xs font-medium uppercase tracking-wide text-muted">{x.name}</div>
            {x.missing ? <div className="mt-1 text-sm text-muted">No data today</div> : (
              <div className="mt-1 flex items-baseline justify-between gap-2">
                <span className="num font-display text-2xl font-bold">{fmtNum(x.last)}</span><Pct v={x.day_pct} big />
              </div>
            )}
          </div>
        ))}
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <div>
          <div className="mb-2 flex justify-between text-xs text-muted"><span>Breadth: stocks up vs down</span><b className="text-ink">{i.breadth_up} up · {i.stocks - i.breadth_up} down</b></div>
          <div className="flex h-3 overflow-hidden rounded-full bg-panel-2">
            <div className="bar-good h-full" style={{ width: `${(i.breadth_up / i.stocks) * 100}%` }} />
            <div className="bar-bad h-full flex-1" />
          </div>
          <div className="mt-5 mb-2 text-xs text-muted">Sectors today (average move of Nifty 50 members)</div>
          <ul className="space-y-1.5">
            {i.sectors.map((s) => {
              const w = (Math.abs(s.avg_pct) / maxAbs) * 48
              return (
                <li key={s.sector} className="grid grid-cols-[150px_1fr_64px] items-center gap-2 text-xs">
                  <span className="truncate">{s.sector} <span className="text-muted">({s.stocks})</span></span>
                  <div className="relative h-2.5">
                    <div className="absolute top-0 h-2.5 w-px bg-line" style={{ left: '50%' }} />
                    <div className={`absolute top-0 h-2.5 rounded-full ${s.avg_pct >= 0 ? 'bar-good' : 'bar-bad'}`} style={{ left: s.avg_pct >= 0 ? '50%' : `${50 - w}%`, width: `${w}%` }} />
                  </div>
                  <span className={`num text-right ${s.avg_pct >= 0 ? 'text-good' : 'text-bad'}`}>{s.avg_pct >= 0 ? '+' : ''}{s.avg_pct.toFixed(2)}%</span>
                </li>
              )
            })}
          </ul>
        </div>
        <div>
          <div className="grid grid-cols-2 gap-3">
            {[['Top gainers', i.gainers], ['Top losers', i.losers]].map(([t, list]) => (
              <div key={t} className="rounded-2xl border border-line/60 bg-panel-2/50 p-4">
                <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted">{t}</div>
                {list.map((x) => <div key={x.symbol} className="flex items-center justify-between py-1 text-sm"><StockLink symbol={x.symbol} /><Pct v={x.day_pct} /></div>)}
              </div>
            ))}
          </div>
          <div className="mt-4 mb-2 flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-muted"><Newspaper size={14} />Market headlines</div>
          <Headlines items={i.news} empty="No market headlines were available." />
        </div>
      </div>
    </section>
  )
}

function Headlines({ items, empty }) {
  if (!items?.length) return <p className="text-xs text-muted">{empty}</p>
  return (
    <ul className="space-y-2">
      {items.map((h, k) => (
        <li key={k} className="rounded-xl border border-line/50 bg-panel-2/40 px-3 py-2 text-sm">
          <a href={h.url || undefined} target="_blank" rel="noopener noreferrer" className="hover:text-accent">{h.title}</a>
          <div className="mt-0.5 text-[11px] text-muted">{h.source || 'Source not given'} · {ago(h.time)}</div>
        </li>
      ))}
    </ul>
  )
}

function Insights({ d }) {
  return (
    <Card title="10 insights of the day" note="Each one is a fact computed from today's data, with where it came from.">
      <ol className="grid items-start gap-3 md:grid-cols-2">
        {d.insights.map((x, i) => {
          const [Icon, color, bg] = KIND[x.kind] || [Flame, 'text-accent', 'bg-accent/15']
          return (
            <li key={i}>
              <Expand hint="Hover: what this means" className="rounded-2xl border border-line/60 bg-panel-2/40 p-4"
                summary={
                  <div className="flex gap-3">
                    <div className="flex flex-col items-center gap-1">
                      <span className={`flex h-9 w-9 items-center justify-center rounded-xl ${bg} ${color}`}><Icon size={18} /></span>
                      <span className="num text-[10px] font-bold text-muted">{String(i + 1).padStart(2, '0')}</span>
                    </div>
                    <div>
                      <p className="text-sm leading-relaxed">{x.text}</p>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                        {x.symbol && <StockLink symbol={x.symbol} />}<span>Source: {x.source}</span>
                      </div>
                    </div>
                  </div>
                }>
                {LESSON[x.kind] && (
                  <div className={`mt-3 ml-12 rounded-xl border-l-2 px-3 py-2 text-xs leading-relaxed ${bg} border-current ${color}`}>
                    <b className="mr-1">Why it matters:</b><span className="text-ink/90">{LESSON[x.kind]}</span>
                  </div>
                )}
              </Expand>
            </li>
          )
        })}
      </ol>
    </Card>
  )
}

const PART = { market: ['Market', 'bg-accent'], sector: ['Sector', 'bg-violet'], own: ['Company', 'bg-pink'] }

function Movers({ d }) {
  return (
    <Card title="Why did it move?" note="Each big move split into 3 parts: the whole market (beta x Nifty), its sector beyond the market, and what is left, which belongs to the company itself. Headlines were published near the move; they may not be the cause.">
      <div className="grid items-start gap-4 lg:grid-cols-2">
        {d.movers.map((m) => {
          const total = Object.values(m.parts).reduce((a, b) => a + Math.abs(b), 0) || 1
          const n = m.headlines?.length || 0
          return (
            <Expand key={m.symbol} hint={`Hover for ${m.facts.length} facts and ${n || 'no'} headline${n === 1 ? '' : 's'}`}
              className="overflow-hidden rounded-2xl border border-line/60 bg-panel-2/40 p-5"
              summary={<>
              <div className={`absolute inset-x-0 top-0 h-1 ${m.day_pct >= 0 ? 'bar-good' : 'bar-bad'}`} />
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <StockLink symbol={m.symbol} className="font-display text-lg" />
                  <div className="truncate text-xs text-muted">{m.name} · {m.sector}</div>
                </div>
                <Pct v={m.day_pct} big />
              </div>
              <p className="mt-3 text-sm font-semibold">{m.label}</p>
              <div className="mt-2 flex h-2.5 overflow-hidden rounded-full bg-panel-2" title="Share of the move from each part">
                {Object.entries(m.parts).map(([k, v]) => <div key={k} className={`${PART[k][1]} h-full`} style={{ width: `${(Math.abs(v) / total) * 100}%` }} />)}
              </div>
              <div className="mt-1.5 flex flex-wrap gap-3 text-[11px] text-muted">
                {Object.entries(m.parts).map(([k, v]) => (
                  <span key={k} className="inline-flex items-center gap-1"><span className={`h-2 w-2 rounded-full ${PART[k][1]}`} />{PART[k][0]} <b className={`num ${v >= 0 ? 'text-good' : 'text-bad'}`}>{v >= 0 ? '+' : ''}{v.toFixed(2)}%</b></span>
                ))}
              </div>
              </>}>
              <ul className="mt-3 space-y-1 text-xs text-muted">{m.facts.map((f, k) => <li key={k}>• {f}</li>)}</ul>
              <div className="mt-3 mb-1.5 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wide text-muted"><Newspaper size={13} />Headlines near the move</div>
              <Headlines items={m.headlines} empty="No headlines in the last 4 days. If the move was company-specific, check the NSE announcements page." />
            </Expand>
          )
        })}
      </div>
    </Card>
  )
}
