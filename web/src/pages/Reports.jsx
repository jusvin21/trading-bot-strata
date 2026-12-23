// Reports.jsx - every report the bot writes, in one place, with clear buttons:
//   Build reports / Update data + build (top right), and View, Excel (CSV) and Text (Markdown) per report.
// Reports: the 500-stock screen, the order sheet of each paper book, and the paper books report.
// REACT IDEAS: fetch text (not JSON) for a preview, a tiny CSV parser, grouping rows by day.
import { useEffect, useState } from 'react'
import { Download, Eye, FileText, X } from 'lucide-react'
import { Link } from 'react-router-dom'
import { useApi } from '../api'
import { Async, Card, Honest, Page, Segmented } from '../components/ui'
import BuildReports, { useReportsVersion } from '../components/BuildReports'

const KINDS = ['All', '500-stock screen', 'Order sheet', 'Paper books']
const BOOK = { mom: 'Momentum', mom_buf35: 'Rank buffer 35', mom_cap10: 'Cap 10%', mom_volt: 'Risk-sized' }
const url = (r, ext, dl) => `/api/reports/file/${r.folder}/${r.stem}.${ext}${dl ? '?download=true' : ''}`
const title = (r) => (r.book ? `${r.kind}: ${BOOK[r.book] || r.book}` : r.kind)

export default function Reports() {
  const v = useReportsVersion()
  const st = useApi(`/api/reports?v=${v}`)
  return (
    <Page
      title="Reports"
      subtitle="Everything the bot writes after a close: the 500-stock screen, an order sheet for each paper book, and how the paper books are doing against the alarm line. Open them here, or download for Excel."
      actions={<div className="flex flex-col items-end gap-2"><BuildReports /><Link to="/books" className="text-sm text-muted hover:text-ink">← Back to the momentum books</Link></div>}
    >
      <Async state={st} text="Listing reports...">{(d) => <List d={d} />}</Async>
    </Page>
  )
}

function List({ d }) {
  const [kind, setKind] = useState('All')
  const [open, setOpen] = useState(null)
  const rows = d.reports.filter((r) => kind === 'All' || r.kind === kind)
  const days = [...new Set(rows.map((r) => r.day))]
  return (
    <>
      <Honest>Paper-trading output of frozen research rules. Not advice, and nothing here sends an order. Order sheets made on a day that is not a month's last close are previews.</Honest>
      <Segmented value={kind} onChange={setKind} options={KINDS} />
      {open && <Viewer r={open} onClose={() => setOpen(null)} />}
      {!rows.length && <Card title="No reports yet">Press <b>Build reports</b> (top right). It takes about a minute.</Card>}
      {days.map((day) => (
        <Card key={day} title={`Close of ${day}`}>
          <div className="divide-y divide-line/60">
            {rows.filter((r) => r.day === day).map((r) => (
              <div key={r.folder + r.stem} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                <div>
                  <div className="font-semibold">{title(r)}</div>
                  <div className="text-xs text-muted">written {r.modified?.replace('T', ' ')}</div>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Btn onClick={() => setOpen(r)} icon={Eye}>View</Btn>
                  {r.formats.includes('csv') && <Btn href={url(r, 'csv', true)} icon={Download}>Excel (CSV)</Btn>}
                  {r.formats.includes('md') && <Btn href={url(r, 'md', true)} icon={FileText}>Text</Btn>}
                </div>
              </div>
            ))}
          </div>
        </Card>
      ))}
    </>
  )
}

function Btn({ href, onClick, icon: Icon, children }) {
  const cls = 'inline-flex items-center gap-1.5 rounded-full border border-line bg-panel/80 px-3.5 py-1.5 text-sm font-semibold transition hover:border-accent/60'
  return href ? <a href={href} className={cls}><Icon size={15} />{children}</a>
    : <button onClick={onClick} className={cls}><Icon size={15} />{children}</button>
}

// Small CSV parser: handles quoted fields with commas and "" escapes (what pandas writes).
function parseCsv(text) {
  const out = [], row = []
  let cur = '', q = false
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]
    if (q) {
      if (ch === '"' && text[i + 1] === '"') { cur += '"'; i++ } else if (ch === '"') q = false; else cur += ch
    } else if (ch === '"') q = true
    else if (ch === ',') { row.push(cur); cur = '' }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && text[i + 1] === '\n') i++
      row.push(cur); cur = ''
      if (row.some((x) => x !== '')) out.push([...row])
      row.length = 0
    } else cur += ch
  }
  if (cur || row.length) { row.push(cur); out.push([...row]) }
  return out
}

function Viewer({ r, onClose }) {
  const ext = r.formats.includes('csv') ? 'csv' : 'md'
  const [text, setText] = useState(null)
  const [err, setErr] = useState(null)
  useEffect(() => {
    setText(null); setErr(null)
    fetch(url(r, ext)).then((x) => (x.ok ? x.text() : Promise.reject(new Error(`HTTP ${x.status}`)))).then(setText).catch(setErr)
  }, [r.folder, r.stem, ext])
  const grid = text && ext === 'csv' ? parseCsv(text) : null
  return (
    <Card title={`${title(r)}, close of ${r.day}`}>
      <button onClick={onClose} className="float-right -mt-10 rounded-full p-1 text-muted hover:text-ink" aria-label="Close"><X size={18} /></button>
      {err && <p className="text-sm text-bad">Could not open it: {String(err.message || err)}</p>}
      {!text && !err && <p className="text-sm text-muted">Opening...</p>}
      {grid && (
        <div className="overflow-auto rounded-xl border border-line/70" style={{ maxHeight: 520 }}>
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-panel-2/95 text-xs uppercase tracking-wide text-muted">
              <tr>{grid[0].map((h) => <th key={h} className="whitespace-nowrap px-3 py-2 text-left font-medium">{h.replaceAll('_', ' ')}</th>)}</tr>
            </thead>
            <tbody>
              {grid.slice(1).map((row, i) => (
                <tr key={i} className="border-t border-line/60">
                  {row.map((c, j) => <td key={j} className="num whitespace-nowrap px-3 py-1.5">{c === '' ? '-' : c}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {text && ext === 'md' && <pre className="max-h-[520px] overflow-auto whitespace-pre-wrap rounded-xl bg-bg/70 p-4 font-mono text-xs leading-relaxed">{text}</pre>}
    </Card>
  )
}
