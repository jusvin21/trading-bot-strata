// Term.jsx - a finance word with a dotted underline. Rest the mouse on it for a mini lesson
// (meaning, formula, the trap to watch for); click opens it on the Learn page.
// The glossary is fetched ONCE for the whole app (a shared promise), however many terms a page shows.
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import HoverCard from './HoverCard'

let glossaryPromise = null
const loadGlossary = () => (glossaryPromise ??= api('/api/glossary').catch(() => { glossaryPromise = null; return [] }))

export default function Term({ id, children }) {
  const [t, setT] = useState(null)
  useEffect(() => { let alive = true; loadGlossary().then((g) => alive && setT(g.find((x) => x.id === id))); return () => { alive = false } }, [id])
  return (
    <HoverCard width={320} height={260}
      trigger={(p) => (
        <Link {...p} to={`/learn#${id}`}
          className="underline decoration-violet/60 decoration-dotted underline-offset-4 transition-colors hover:text-violet">
          {children || t?.term || id}
        </Link>
      )}>
      {t ? (
        <div className="relative p-4">
          <div className="absolute inset-x-0 top-0 h-1 bar-accent" />
          <div className="flex items-center gap-2">
            <span className="rounded-full bg-violet/15 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-violet">{t.group}</span>
          </div>
          <div className="font-display mt-2 text-base font-bold">{t.term}</div>
          <p className="mt-1 text-sm text-ink/90">{t.one_line}</p>
          {t.formula && <code className="mt-2 block rounded-lg bg-panel-2 px-3 py-2 text-xs text-cyan">{t.formula}</code>}
          {t.watch_out && <p className="mt-2 rounded-lg border-l-2 border-warn bg-warn/5 px-3 py-1.5 text-xs"><b className="text-warn">Watch out:</b> {t.watch_out}</p>}
          <Link to={`/learn#${id}`} className="mt-3 inline-block text-xs font-medium text-accent hover:underline">Open in Learn →</Link>
        </div>
      ) : <p className="p-4 text-muted">Loading...</p>}
    </HoverCard>
  )
}
