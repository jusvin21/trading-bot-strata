// Chart.jsx - one wrapper around TradingView's lightweight-charts library.
//
// <Chart series={[{ type: 'candles', data }, { type: 'line', data, color, title }]} />
//
// REACT IDEAS: useRef holds the chart object between redraws without re-creating it;
// useEffect builds the chart after the <div> exists and cleans it up when it goes away.
// The legend above the chart follows the mouse (crosshair) and shows each series' value.
import { useEffect, useRef, useState } from 'react'
import {
  AreaSeries, CandlestickSeries, ColorType, CrosshairMode, HistogramSeries, LineSeries,
  LineStyle, LineType, createChart,
} from 'lightweight-charts'

const TYPES = { candles: CandlestickSeries, line: LineSeries, area: AreaSeries, histogram: HistogramSeries }

export default function Chart({ series, height = 360, percent = false, format }) {
  const box = useRef(null)
  const [legend, setLegend] = useState([])
  const fmt = format || ((v) => (v == null ? '-' : v.toLocaleString('en-IN', { maximumFractionDigits: 2 })))

  useEffect(() => {
    const chart = createChart(box.current, {
      autoSize: true,
      layout: {
        background: { type: ColorType.Solid, color: 'transparent' },
        textColor: '#94a3b8', fontSize: 11, fontFamily: 'Inter Variable, Segoe UI, sans-serif', attributionLogo: false,
      },
      grid: { vertLines: { visible: false }, horzLines: { color: 'rgba(36, 48, 73, 0.55)', style: LineStyle.Dotted } },
      rightPriceScale: { borderVisible: false },
      timeScale: { borderVisible: false },
      crosshair: {
        mode: CrosshairMode.Normal,
        vertLine: { color: 'rgba(167, 139, 250, 0.5)', labelBackgroundColor: '#6d5dd3' },
        horzLine: { color: 'rgba(167, 139, 250, 0.5)', labelBackgroundColor: '#6d5dd3' },
      },
      localization: format ? { priceFormatter: format }
        : percent ? { priceFormatter: (v) => `${v.toFixed(1)}%` } : undefined,
    })
    // Look: the first line in a chart without candles is drawn as a smooth curve with a
    // soft gradient fill underneath; every other line is a smooth curve too.
    const hasCandles = series.some((s) => s.type === 'candles')
    let filled = false
    const made = series.filter((s) => s.data?.length).map((s) => {
      let type = s.type
      if (type === 'line' && !hasCandles && !filled && !s.dashed && s.fill !== false) { type = 'area'; filled = true }
      const opts = type === 'candles'
        ? { upColor: '#22c55e', downColor: '#f43f5e', borderVisible: false,
            wickUpColor: '#22c55e', wickDownColor: '#f43f5e' }
        : type === 'area'
          ? { lineColor: s.color, topColor: `${s.color}66`, bottomColor: `${s.color}00`, lineWidth: s.width ?? 2.5,
              lineType: LineType.Curved }
          : s.type === 'histogram'
            ? { color: s.color, priceScaleId: s.scale || '' }
            : { color: s.color, lineWidth: s.width ?? 2, lineType: LineType.Curved,
                lineStyle: s.dashed ? LineStyle.Dashed : LineStyle.Solid }
      const api = chart.addSeries(TYPES[type], {
        ...opts, priceLineVisible: false, lastValueVisible: type !== 'histogram',
        crosshairMarkerBorderColor: '#0a0e1a', crosshairMarkerRadius: 5,
      })
      api.setData(s.data)
      if (s.type === 'histogram') api.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } })
      return { s, api }
    })
    chart.timeScale().fitContent()

    const last = () => made.filter((m) => m.s.title).map(({ s }) => {
      const p = s.data[s.data.length - 1]
      return { title: s.title, color: s.color, value: p?.close ?? p?.value }
    })
    setLegend(last())
    chart.subscribeCrosshairMove((param) => {
      if (!param.time) return setLegend(last())
      setLegend(made.filter((m) => m.s.title).map(({ s, api }) => {
        const p = param.seriesData.get(api)
        return { title: s.title, color: s.color, value: p?.close ?? p?.value, time: param.time }
      }))
    })
    return () => chart.remove()
  }, [series, percent]) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div>
      <div className="mb-3 flex min-h-5 flex-wrap items-center gap-2 text-xs">
        {legend.map((l) => (
          <span key={l.title} className="flex items-center gap-1.5 rounded-full border border-line/60 bg-panel-2/60 px-2.5 py-1 text-muted">
            <span className="h-2 w-2 rounded-full" style={{ background: l.color || '#eef2ff', boxShadow: `0 0 8px ${l.color || '#eef2ff'}` }} />
            {l.title}
            <b className="num text-ink">{fmt(l.value)}</b>
          </span>
        ))}
        {legend[0]?.time && <span className="ml-auto text-muted">{legend[0].time}</span>}
      </div>
      <div ref={box} style={{ height }} />
    </div>
  )
}

export const COLORS = { bot: '#4f8cff', nifty: '#94a3b8', sma20: '#22d3ee', sma50: '#fb923c', sma200: '#a78bfa', bad: '#f43f5e', volume: '#2a3650' }
