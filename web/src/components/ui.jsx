// ui.jsx - small building blocks every page reuses.
// REACT IDEA: components are functions that return JSX. `props` are their inputs;
// `children` is whatever you put between <Card> and </Card>.
import { RISK } from '../api'

export function Page({ title, subtitle, actions, children }) {
  return (
    <div className="mx-auto max-w-[1500px] px-6 py-8 lg:px-10">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="mb-3 h-1 w-14 rounded-full bar-accent" />
          <h1 className="text-gradient text-3xl font-extrabold tracking-tight md:text-4xl">{title}</h1>
          {subtitle && <p className="mt-2 max-w-3xl text-[15px] leading-relaxed text-muted">{subtitle}</p>}
        </div>
        {actions}
      </div>
      <div className="space-y-6">{children}</div>
    </div>
  )
}

export function Card({ title, note, children, className = '' }) {
  return (
    <section className={`glass rounded-2xl border border-line/70 p-6 ${className}`}>
      {title && (
        <h2 className="flex items-center gap-2.5 text-base font-bold text-ink">
          <span className="h-4 w-1.5 rounded-full bar-accent" />
          {title}
        </h2>
      )}
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
      <div className={title || note ? 'mt-4' : ''}>{children}</div>
    </section>
  )
}

export function Stat({ label, value, sub, subClass = 'text-muted' }) {
  return (
    <div className="stat glass lift relative overflow-hidden rounded-2xl border border-line/70 px-5 py-4">
      <div className="text-xs font-medium uppercase tracking-wide text-muted">{label}</div>
      <div className="num font-display mt-1.5 text-2xl font-bold">{value}</div>
      {sub && <div className={`num mt-0.5 text-xs ${subClass}`}>{sub}</div>}
    </div>
  )
}

export function Loading({ text = 'Loading...' }) {
  return (
    <div className="flex items-center gap-3 py-10 text-sm text-muted">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-line border-t-accent" />
      {text}
    </div>
  )
}

export function ErrorBox({ error }) {
  return (
    <div className="rounded-2xl border border-bad/40 bg-bad/10 p-4 text-sm">
      <b>Could not load this.</b> {String(error?.message || error)}
      <div className="mt-1 text-muted">Is the server running? Start it with run_app.bat.</div>
    </div>
  )
}

// Shows loading / error / the page, so each page only writes the happy path.
export function Async({ state, text, children }) {
  if (state.error) return <ErrorBox error={state.error} />
  if (state.loading || !state.data) return <Loading text={text} />
  return children(state.data)
}

export function RiskBadge({ group }) {
  const r = RISK[group]
  if (!r) return null
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border ${r.border} ${r.soft} px-2.5 py-0.5 text-xs font-medium ${r.text}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${r.bg}`} />
      {r.label}
    </span>
  )
}

// Score from -1 to +1 as a centred bar: left = bearish, right = bullish.
export function ScoreBar({ score, max = 1 }) {
  const v = Math.max(-1, Math.min(1, (score ?? 0) / max))
  const w = Math.abs(v) * 50
  return (
    <div className="relative h-2 w-full rounded-full bg-panel-2" title={score?.toFixed?.(2)}>
      <div className="absolute -top-0.5 h-3 w-px bg-muted/50" style={{ left: '50%' }} />
      <div
        className={`absolute top-0 h-2 rounded-full ${v >= 0 ? 'bar-good' : 'bar-bad'}`}
        style={{ left: v >= 0 ? '50%' : `${50 - w}%`, width: `${w}%` }}
      />
    </div>
  )
}

// A plain table. columns = [{ key, label, render?, align? }]
export function Table({ columns, rows, maxHeight = 480, empty = 'Nothing yet.' }) {
  if (!rows?.length) return <p className="text-sm text-muted">{empty}</p>
  return (
    <div className="overflow-auto rounded-xl border border-line/70" style={{ maxHeight }}>
      <table className="w-full text-sm">
        <thead className="sticky top-0 z-10 bg-panel-2/95 text-xs uppercase tracking-wide text-muted backdrop-blur">
          <tr>
            {columns.map((c) => (
              <th key={c.key} className={`px-3 py-2 font-medium ${c.align === 'right' ? 'text-right' : 'text-left'}`}>
                {c.label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t border-line/60 transition-colors hover:bg-accent/5">
              {columns.map((c) => (
                <td key={c.key} className={`num px-3 py-2 ${c.align === 'right' ? 'text-right' : ''}`}>
                  {c.render ? c.render(r[c.key], r) : r[c.key] ?? '-'}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export function Segmented({ options, value, onChange }) {
  return (
    <div className="inline-flex rounded-full border border-line bg-panel/80 p-1">
      {options.map((o) => {
        const v = typeof o === 'string' ? o : o.value
        const l = typeof o === 'string' ? o : o.label
        return (
          <button
            key={v}
            onClick={() => onChange(v)}
            className={`rounded-full px-4 py-1.5 text-sm font-medium transition ${
              value === v ? 'bar-accent text-white shadow-lg shadow-accent/20' : 'text-muted hover:text-ink'
            }`}
          >
            {l}
          </button>
        )
      })}
    </div>
  )
}

export function Honest({ children }) {
  return (
    <div className="rounded-2xl border border-warn/30 bg-gradient-to-r from-warn/10 via-warn/5 to-transparent px-5 py-3.5 text-sm leading-relaxed text-ink">
      <span className="mr-2 inline-flex items-center gap-1 rounded-full bg-warn/15 px-2 py-0.5 text-xs font-semibold text-warn">⚠ Honest label</span>
      {children}
    </div>
  )
}
