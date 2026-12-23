// HoverCard.jsx - one hover behaviour for the whole app (stock names, finance terms).
//
// How it feels:
//  - Mouse: rest on the trigger for 250 ms and the card fades in. Data starts loading the
//    moment the mouse arrives, so it is usually ready by the time the card shows.
//  - You can move the mouse INTO the card (to click its links); it stays open.
//  - Keyboard: Tab onto the trigger opens it; Esc closes it.
//  - Touch: the first tap opens the card, a second tap follows the link.
//  - Scrolling or opening another card closes this one (only one card at a time).
//
// REACT IDEAS: createPortal draws the card at the top of the page so no table can clip it;
// useRef keeps timers between renders; useEffect adds and removes window listeners.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

let closeOther = null   // the card that is open now, so opening a new one closes it

const GAP = 10

// Put the card below the word if it fits, else above; if neither fits, pin it inside the
// window. Called again whenever the card's real height changes (e.g. after data loads).
function place(rect, width, height) {
  const vw = window.innerWidth, vh = window.innerHeight
  const left = Math.max(8, Math.min(rect.left + rect.width / 2 - width / 2, vw - width - 8))
  const roomBelow = vh - rect.bottom - GAP - 8, roomAbove = rect.top - GAP - 8
  if (height <= roomBelow) return { left, top: rect.bottom + GAP, side: 'below' }
  if (height <= roomAbove) return { left, top: rect.top - GAP - height, side: 'above' }
  return { left, top: Math.max(8, vh - height - 8), side: roomBelow >= roomAbove ? 'below' : 'above' }
}

export default function HoverCard({ trigger, prefetch, width = 360, height = 440, children }) {
  const ref = useRef(null)
  const openT = useRef(null)
  const closeT = useRef(null)
  const [pos, setPos] = useState(null)
  const tappedOnce = useRef(false)
  const box = useRef(null)
  const open = !!pos

  const hide = useCallback(() => {
    clearTimeout(openT.current); clearTimeout(closeT.current)
    setPos(null); tappedOnce.current = false
  }, [])

  const show = useCallback((delay) => {
    clearTimeout(closeT.current)
    prefetch?.()
    openT.current = setTimeout(() => {
      if (!ref.current) return
      if (closeOther && closeOther !== hide) closeOther()
      closeOther = hide
      setPos(place(ref.current.getBoundingClientRect(), width, height))
    }, delay)
  }, [prefetch, width, height, hide])

  const later = () => { clearTimeout(openT.current); closeT.current = setTimeout(hide, 180) }

  useEffect(() => {
    if (!pos) return
    const onKey = (e) => e.key === 'Escape' && hide()
    const onScroll = () => hide()
    window.addEventListener('keydown', onKey)
    window.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', onScroll)
    return () => {
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('scroll', onScroll, true)
      window.removeEventListener('resize', onScroll)
    }
  }, [pos, hide])

  useEffect(() => () => { clearTimeout(openT.current); clearTimeout(closeT.current) }, [])

  // Re-place the card using its REAL height, now and whenever its content grows.
  useLayoutEffect(() => {
    if (!open || !box.current) return
    const fit = () => ref.current && box.current &&
      setPos(place(ref.current.getBoundingClientRect(), width, box.current.offsetHeight))
    fit()
    const ro = new ResizeObserver(fit)
    ro.observe(box.current)
    return () => ro.disconnect()
  }, [open, width])

  // Touch: first tap opens the card instead of following the link.
  const onPointerDown = (e) => {
    if (e.pointerType !== 'touch') return
    if (!tappedOnce.current) { tappedOnce.current = true; e.currentTarget.dataset.block = '1'; show(0) }
  }
  const onClick = (e) => {
    if (e.currentTarget.dataset.block === '1') { e.preventDefault(); delete e.currentTarget.dataset.block }
  }

  return (
    <>
      {trigger({
        ref,
        onMouseEnter: () => show(250), onMouseLeave: later,
        onFocus: () => show(0), onBlur: later,
        onPointerDown, onClick,
        'aria-expanded': !!pos,
      })}
      {pos && createPortal(
        <div role="dialog" ref={box} onMouseEnter={() => clearTimeout(closeT.current)} onMouseLeave={later}
          className={`hovercard fixed z-50 ${pos.side === 'above' ? 'origin-bottom' : 'origin-top'}`}
          style={{ left: pos.left, top: pos.top, width }}>
          <div className="max-h-[calc(100vh-16px)] overflow-y-auto overflow-x-hidden rounded-2xl border border-line/80 bg-panel/95 text-sm shadow-2xl shadow-black/70 ring-1 ring-accent/10 backdrop-blur-xl">
            {children}
          </div>
        </div>, document.body)}
    </>
  )
}

// Grey shimmering blocks shown while a card loads.
export function Skeleton({ lines = 6 }) {
  return (
    <div className="space-y-3 p-5">
      <div className="flex justify-between"><div className="shimmer h-5 w-24 rounded" /><div className="shimmer h-5 w-20 rounded" /></div>
      <div className="shimmer h-3 w-40 rounded" />
      <div className="shimmer h-14 w-full rounded-lg" />
      {Array.from({ length: lines - 3 }, (_, i) => <div key={i} className="shimmer h-3 rounded" style={{ width: `${90 - i * 12}%` }} />)}
    </div>
  )
}
