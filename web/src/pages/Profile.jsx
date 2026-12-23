// Profile.jsx - a 6-question quiz that turns your answers into Low / Medium / High risk.
// REACT IDEAS: a controlled form (every input's value lives in state), PUT to save it.
import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { RISK, api, rs, useApi } from '../api'
import { Async, Card, Page } from '../components/ui'

// Each answer scores 0 (cautious) to 2 (aggressive).
const QUESTIONS = [
  ['How long can you leave this money invested?', ['Less than 6 months', '6 months to 2 years', 'More than 2 years']],
  ['Your stocks fall 20% in a month. You...', ['Sell to stop the pain', 'Wait and watch', 'Buy more']],
  ['What matters most?', ['Not losing money', 'A balance', 'The biggest possible gain']],
  ['If you lost this whole amount, your life would be...', ['Seriously hurt', 'Uncomfortable', 'Fine']],
  ['How much have you invested before?', ['Never', 'A little (FDs, mutual funds)', 'Stocks, for a year or more']],
  ['Which yearly result would you choose?', ['+6% sure', 'Between -10% and +20%', 'Between -30% and +50%']],
]

export function scoreToRisk(total) {      // 0..12
  return total <= 4 ? 'Low' : total <= 8 ? 'Medium' : 'High'
}

export default function Profile() {
  const saved = useApi('/api/profile')
  return (
    <Page title="My profile" subtitle="Six questions decide which risk group you see first. Your answers stay on this laptop in data/profile.json.">
      <Async state={saved}>{(p) => <Form initial={p} />}</Async>
    </Page>
  )
}

function Form({ initial }) {
  const nav = useNavigate()
  const [answers, setAnswers] = useState(initial.answers || {})
  const [budget, setBudget] = useState(initial.budget || 100000)
  const [name, setName] = useState(initial.name || '')
  const [override, setOverride] = useState(null)
  const [msg, setMsg] = useState('')

  const done = Object.keys(answers).length === QUESTIONS.length
  const total = Object.values(answers).reduce((a, b) => a + b, 0)
  const suggested = scoreToRisk(total)
  const risk = override || (done ? suggested : initial.risk || 'Medium')
  useEffect(() => setOverride(null), [total])

  async function save() {
    await api('/api/profile', { method: 'PUT', body: { name, risk, budget: Number(budget), horizon_months: 1, answers } })
    setMsg('Saved.')
    setTimeout(() => nav('/'), 500)
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_320px]">
      <div className="space-y-4">
        {QUESTIONS.map(([q, opts], qi) => (
          <Card key={qi} title={`${qi + 1}. ${q}`}>
            <div className="grid gap-2 sm:grid-cols-3">
              {opts.map((o, oi) => (
                <button
                  key={o}
                  onClick={() => setAnswers({ ...answers, [qi]: oi })}
                  className={`rounded-lg border px-3 py-2 text-left text-sm transition ${
                    answers[qi] === oi ? 'border-accent bg-accent/10' : 'border-line hover:border-muted'}`}
                >
                  {o}
                </button>
              ))}
            </div>
          </Card>
        ))}
      </div>

      <div className="space-y-4 lg:sticky lg:top-6 lg:self-start">
        <Card title="Your result">
          <div className={`text-3xl font-semibold ${RISK[risk].text}`}>{RISK[risk].label}</div>
          <p className="mt-1 text-xs text-muted">
            {done ? `Quiz score ${total} of 12.` : `${Object.keys(answers).length} of 6 answered.`}
          </p>
          <div className="mt-3 flex gap-1">
            {['Low', 'Medium', 'High'].map((g) => (
              <button key={g} onClick={() => setOverride(g)}
                className={`flex-1 rounded-md border px-2 py-1 text-xs ${risk === g ? `${RISK[g].border} ${RISK[g].text}` : 'border-line text-muted'}`}>
                {g}
              </button>
            ))}
          </div>
          <p className="mt-2 text-xs text-muted">You can override the quiz.</p>

          <label className="mt-4 block text-xs text-muted">Name (optional)</label>
          <input value={name} onChange={(e) => setName(e.target.value)}
            className="mt-1 w-full rounded-md border border-line bg-panel-2 px-3 py-2 text-sm outline-none focus:border-accent" />
          <label className="mt-3 block text-xs text-muted">Budget (paper money): {rs(budget)}</label>
          <input type="range" min={10000} max={1000000} step={10000} value={budget}
            onChange={(e) => setBudget(e.target.value)} className="mt-2 w-full accent-[#338ced]" />
          <button onClick={save}
            className="mt-4 w-full rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent/90">
            Save and see my picks
          </button>
          {msg && <p className="mt-2 text-xs text-good">{msg}</p>}
        </Card>
      </div>
    </div>
  )
}
