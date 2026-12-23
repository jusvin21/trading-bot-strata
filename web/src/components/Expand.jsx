// Expand.jsx - a card that grows to show more when you rest the mouse on it.
//   Mouse: rest on the card (150 ms) and the extra part slides open; move away and it closes.
//   Click the small "Keep open" line to pin it; keyboard Tab onto it opens it too.
//   Touch: tap the line to open or close (phones have no hover).
//
// CSS IDEA: animating height to "auto" is impossible, but a grid row can go from 0fr to 1fr
// smoothly. The inner div has min-h-0 + overflow-hidden so the content is clipped while it grows.
import { useEffect, useRef, useState } from 'react'
import { ChevronDown } from 'lucide-react'

export default function Expand({ summary, children, className = '', hint = 'Hover for more' }) {
  const [hover, setHover] = useState(false)
  const [pinned, setPinned] = useState(false)
  const t = useRef(null)
  const open = hover || pinned

  const enter = () => { clearTimeout(t.current); t.current = setTimeout(() => setHover(true), 150) }
  const leave = () => { clearTimeout(t.current); t.current = setTimeout(() => setHover(false), 220) }
  useEffect(() => () => clearTimeout(t.current), [])

  return (
    <div onMouseEnter={enter} onMouseLeave={leave} onFocus={enter} onBlur={leave}
      className={`relative transition duration-300 ease-out ${open
        ? 'z-10 -translate-y-1 border-accent/50 shadow-2xl shadow-accent/15 ring-1 ring-accent/30'
        : 'hover:border-line'} ${className}`}>
      {summary}
      <div className={`grid transition-[grid-template-rows,opacity] duration-300 ease-out ${open ? 'grid-rows-[1fr] opacity-100' : 'grid-rows-[0fr] opacity-0'}`}>
        <div className="min-h-0 overflow-hidden" aria-hidden={!open}>{children}</div>
      </div>
      <button type="button" onClick={() => { setPinned((p) => !p); setHover(false) }} aria-expanded={open}
        className="mt-2 inline-flex items-center gap-1 text-[11px] font-medium text-muted transition hover:text-accent">
        <ChevronDown size={13} className={`transition-transform duration-300 ${open ? 'rotate-180 text-accent' : ''}`} />
        {pinned ? 'Pinned open · click to close' : open ? 'Click to keep open' : hint}
      </button>
    </div>
  )
}
