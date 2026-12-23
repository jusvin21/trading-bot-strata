// Learn.jsx - the glossary. Every term: one line, the formula, the real range across the
// Nifty 50 today, and the trap. Tick "I know this" to track what you've learned.
// JS IDEAS: localStorage keeps data in the browser between visits; scrollIntoView jumps
// to the term named in the address (#roe).
import { useEffect, useState } from 'react'
import { useLocation } from 'react-router-dom'
import { useApi } from '../api'
import { Async, Card, Page } from '../components/ui'

const KEY = 'known-terms'

const fmtRange = (v) => (v == null ? '-' : Number(v).toLocaleString('en-IN', { maximumFractionDigits: Math.abs(v) >= 1000 ? 0 : 1 }))

export default function Learn() {
  const st = useApi('/api/glossary')
  const loc = useLocation()
  const [known, setKnown] = useState(() => JSON.parse(localStorage.getItem(KEY) || '[]'))
  useEffect(() => localStorage.setItem(KEY, JSON.stringify(known)), [known])
  useEffect(() => {
    if (st.data && loc.hash) document.getElementById(loc.hash.slice(1))?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }, [st.data, loc.hash])

  return (
    <Page title="Learn" subtitle="Every number in the app, explained. Ranges are real: they come from the Nifty 50 stocks we track, today.">
      <Async state={st}>
        {(terms) => {
          const day = Math.floor(Date.now() / 86400000)
          const todays = terms.filter((t) => !known.includes(t.id))[day % Math.max(1, terms.filter((t) => !known.includes(t.id)).length)] || terms[day % terms.length]
          const groups = [...new Set(terms.map((t) => t.group))]
          return (
            <>
              <Card title="Term of the day">
                <div className="text-2xl font-semibold">{todays.term}</div>
                <p className="mt-1 text-sm">{todays.one_line}</p>
                <a href={`#${todays.id}`} className="mt-2 inline-block text-xs text-accent">Read the full card ↓</a>
                <p className="mt-3 text-xs text-muted">You know {known.length} of {terms.length} terms.</p>
                <div className="mt-1 h-1.5 w-64 rounded-full bg-panel-2"><div className="h-1.5 rounded-full bg-good" style={{ width: `${(known.length / terms.length) * 100}%` }} /></div>
              </Card>
              {groups.map((g) => (
                <div key={g}>
                  <h2 className="mb-3 text-sm font-semibold text-muted">{g}</h2>
                  <div className="grid gap-4 md:grid-cols-2">
                    {terms.filter((t) => t.group === g).map((t) => (
                      <TermCard key={t.id} t={t} active={loc.hash === `#${t.id}`} known={known.includes(t.id)}
                        toggle={() => setKnown(known.includes(t.id) ? known.filter((x) => x !== t.id) : [...known, t.id])} />
                    ))}
                  </div>
                </div>
              ))}
            </>
          )
        }}
      </Async>
    </Page>
  )
}

function TermCard({ t, active, known, toggle }) {
  const r = t.nifty_range
  return (
    <div id={t.id} className={`rounded-xl border bg-panel p-4 ${active ? 'border-accent' : 'border-line'}`}>
      <div className="flex items-start justify-between gap-2">
        <h3 className="font-semibold">{t.term}</h3>
        <label className="flex items-center gap-1.5 text-xs text-muted">
          <input type="checkbox" checked={known} onChange={toggle} className="accent-[#0aac23]" /> I know this
        </label>
      </div>
      <p className="mt-2 text-sm"><span className="text-muted">In one line: </span>{t.one_line}</p>
      <p className="mt-2 rounded bg-panel-2 px-2 py-1 font-mono text-xs">{t.formula}</p>
      {r && (
        <p className="mt-2 text-xs text-muted">
          Across {r.n} Nifty 50 stocks today: middle half between <b className="num text-ink">{fmtRange(r.p25)}</b> and{' '}
          <b className="num text-ink">{fmtRange(r.p75)}</b>, median <b className="num text-ink">{fmtRange(r.median)}</b> {t.unit}.
        </p>
      )}
      <p className="mt-2 text-xs"><span className="text-warn">Watch out: </span>{t.watch_out}</p>
    </div>
  )
}
