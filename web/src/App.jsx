// App.jsx - the frame around every page: sidebar on the left, the current page on the right.
// REACT IDEA: routing. <Routes> looks at the address bar (/live, /stock/TCS, ...) and shows
// the matching page component, without reloading the browser.
import { useEffect, useState } from 'react'
import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import { useApi } from './api'
import {
  BarChart3, Beaker, BookOpen, Calculator, FileText, FlaskConical, Gauge, LineChart, Newspaper, Search, Sparkles,
  FolderOpen, LayoutList, TrendingUp, UserRound, Users, Waves, Lightbulb, ShieldHalf, Archive, Workflow,
} from 'lucide-react'
import Momentum from './pages/Momentum'
import Picks from './pages/Picks'
import Profile from './pages/Profile'
import Live from './pages/Live'
import Stock from './pages/Stock'
import Analysts from './pages/Analysts'
import Risk from './pages/Risk'
import Backtest from './pages/Backtest'
import Research from './pages/Research'
import Costs from './pages/Costs'
import StatusBar from './components/StatusBar'
import Report from './pages/Report'
import Patterns from './pages/Patterns'
import Learn from './pages/Learn'
import Briefing from './pages/Briefing'
import Lab from './pages/Lab'
import Screen500 from './pages/Screen500'
import Reports from './pages/Reports'
import Insights from './pages/Insights'
import StocksByRisk from './pages/StocksByRisk'
import Pipeline from './pages/Pipeline'

// Each section has its own colour so the sidebar is easy to scan.
// Day 23: re-ordered around the daily routine. "Today" is what you open every evening; the failed
// old bot moved to "Proof & archive" and its slot went to "Stocks by risk".
const NAV = [
  ['Today', 'text-warn', 'from-warn/25', [['/', 'Daily insights', Lightbulb], ['/by-risk', 'Stocks by risk', ShieldHalf], ['/stocks500', '500 stocks', LayoutList], ['/reports', 'Reports', FolderOpen], ['/pipeline', 'How it runs', Workflow]]],
  ['My paper money', 'text-accent', 'from-accent/25', [['/books', 'Momentum books', TrendingUp], ['/live', 'Live paper account', LineChart], ['/profile', 'My profile', UserRound], ['/note', "Founder's note", Newspaper]]],
  ['Understand a stock', 'text-violet', 'from-violet/25', [['/report/TCS', '5-minute report', FileText], ['/stock/RELIANCE', 'Stock deep-dive', Search], ['/patterns', 'Patterns (oil, rupee...)', Waves], ['/analysts', 'Analysts today', Users], ['/learn', 'Learn the terms', BookOpen]]],
  ['Proof & archive', 'text-pink', 'from-pink/25', [['/lab', 'Strategy Lab', Beaker], ['/backtest', 'Backtest', BarChart3], ['/research', 'Research & holdout', FlaskConical], ['/costs', 'Cost calculator', Calculator], ['/risk', 'How risk is measured', Gauge], ['/picks', 'Old bot (archive)', Archive]]],
]

export default function App() {
  // After the Run bot button finishes, bump 'ran': the status strip re-reads /api/health and
  // the open page remounts (key) so it fetches the new numbers.
  const [ran, setRan] = useState(0)
  useEffect(() => {
    const bump = () => setRan((n) => n + 1)
    window.addEventListener('bot-ran', bump)
    window.addEventListener('reports-built', bump)
    return () => { window.removeEventListener('bot-ran', bump); window.removeEventListener('reports-built', bump) }
  }, [])
  const health = useApi(`/api/health?v=${ran}`)
  return (
    <div className="flex h-full">
      <aside className="hidden w-64 shrink-0 flex-col border-r border-line/60 bg-panel/70 backdrop-blur-xl md:flex">
        <div className="px-5 pb-4 pt-6">
          <div className="font-display flex items-center gap-3 text-lg font-extrabold">
            <span className="bar-accent flex h-10 w-10 items-center justify-center rounded-xl text-white shadow-lg shadow-accent/30">
              <TrendingUp size={20} strokeWidth={2.5} />
            </span>
            <span>NSE <span className="text-gradient">Paper Bot</span></span>
          </div>
          <div className="mt-2 text-xs text-muted">Simulated money · real prices</div>
        </div>
        <nav className="flex-1 space-y-5 overflow-y-auto px-3 py-2">
          {NAV.map(([group, color, grad, links]) => (
            <div key={group}>
              <div className={`px-3 pb-1.5 text-[11px] font-bold uppercase tracking-[0.14em] ${color}`}>{group}</div>
              {links.map(([to, label, Icon]) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === '/'}
                  className={({ isActive }) =>
                    `group mb-0.5 flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition ${isActive
                      ? `bg-gradient-to-r ${grad} to-transparent font-semibold text-ink`
                      : 'text-muted hover:bg-panel-2/70 hover:text-ink'}`}
                >
                  {({ isActive }) => (
                    <>
                      <Icon size={17} className={isActive ? color : 'opacity-70 group-hover:opacity-100'} />
                      {label}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
        <div className="m-3 rounded-xl border border-line/60 bg-panel-2/60 px-4 py-3 text-xs text-muted">
          {health.data ? (
            <>
              <span className="mr-1.5 inline-block h-2 w-2 animate-pulse rounded-full bg-good" />
              Momentum books to {health.data.momentum?.last_day || health.data.last_candle}
            </>
          ) : health.error ? (
            <><span className="mr-1.5 inline-block h-2 w-2 rounded-full bg-bad" />Server offline</>
          ) : 'Connecting...'}
          <div className="mt-1">Paper trading only. No real orders.</div>
        </div>
      </aside>

      <main className="flex-1 overflow-y-auto">
        <StatusBar health={health.data} />
        <nav className="flex gap-3 overflow-x-auto border-b border-line px-4 py-2 text-sm md:hidden">
          {NAV.flatMap(([, , , l]) => l).map(([to, label]) => (
            <NavLink key={to} to={to} end={to === '/'} className={({ isActive }) => (isActive ? 'text-ink' : 'text-muted')}>
              {label}
            </NavLink>
          ))}
        </nav>
        <Routes key={ran}>
          <Route path="/" element={<Insights />} />
          <Route path="/books" element={<Momentum />} />
          <Route path="/by-risk" element={<StocksByRisk />} />
          <Route path="/pipeline" element={<Pipeline />} />
          <Route path="/stocks500" element={<Screen500 />} />
          <Route path="/reports" element={<Reports />} />
          <Route path="/insights" element={<Navigate to="/" replace />} />
          <Route path="/picks" element={<Picks />} />
          <Route path="/profile" element={<Profile />} />
          <Route path="/risk" element={<Risk />} />
          <Route path="/live" element={<Live />} />
          <Route path="/stock/:symbol" element={<Stock />} />
          <Route path="/report/:symbol" element={<Report />} />
          <Route path="/patterns" element={<Patterns />} />
          <Route path="/learn" element={<Learn />} />
          <Route path="/note" element={<Briefing />} />
          <Route path="/lab" element={<Lab />} />
          <Route path="/analysts" element={<Analysts />} />
          <Route path="/backtest" element={<Backtest />} />
          <Route path="/research" element={<Research />} />
          <Route path="/costs" element={<Costs />} />
          <Route path="*" element={<Navigate to="/" />} />
        </Routes>
      </main>
    </div>
  )
}
