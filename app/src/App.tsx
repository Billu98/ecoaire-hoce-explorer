import { lazy, Suspense } from 'react'
import { useEffect, useState } from 'react'
import type { AppData, GroupId } from './types'
import { loadData, shortName } from './data'
import { DIRECTION_CLASS } from './format'
import { Matrix, type Selection, type Source } from './components/Matrix'
import { Drawer } from './components/Drawer'
import { Meaning } from './components/Meaning'
import { Evidence } from './components/Evidence'
import { Method } from './components/Method'

type Tab = 'compare' | 'meaning' | 'evidence' | 'graphs' | 'method'
const Graphs = lazy(() => import('./components/Graphs').then((m) => ({ default: m.Graphs })))
const TABS: [Tab, string][] = [
  ['compare', 'H-O-C-E comparison'],
  ['meaning', 'Measurement vs meaning'],
  ['evidence', 'Evidence'],
  ['graphs', 'Graphs'],
  ['method', 'Method & evaluation'],
]
const ALL_GROUPS: GroupId[] = ['H', 'O', 'C', 'E', 'causal']

function tabFromHash(): Tab {
  const h = window.location.hash.replace('#', '') as Tab
  return TABS.some(([t]) => t === h) ? h : 'compare'
}

export default function App() {
  const [data, setData] = useState<AppData | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [tab, setTab] = useState<Tab>(tabFromHash())
  const [sel, setSel] = useState<Selection | null>(null)
  const [source, setSource] = useState<Source>('pipeline')
  const [groups, setGroups] = useState<GroupId[]>(ALL_GROUPS)

  useEffect(() => { loadData().then(setData).catch((e) => setError(String(e))) }, [])
  useEffect(() => {
    const on = () => setTab(tabFromHash())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setSel(null) }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  if (error) return <div className="page"><p className="error">{error}</p></div>
  if (!data) return <div className="page"><p className="muted">Loading…</p></div>

  return (
    <div className={`page ${sel ? 'with-drawer' : ''}`}>
      <header className="hero">
        <div className="eyebrow">EcoAIRE screening task · Hi Knowledge · freshwater invasion biology</div>
        <h1>{data.hypothesis.label}</h1>
        <p className="statement">“{data.hypothesis.statement}”</p>
        <div className="paper-chips">
          {data.papers.map((p) => {
            const dir = String(data.records[p.id]?.groups.E?.fields.direction?.value ?? '')
            return (
              <a key={p.id} className="paper-chip" href={p.url ?? `https://doi.org/${p.doi}`} target="_blank" rel="noreferrer" title={p.citation}>
                <strong>{shortName(p.id)}</strong>
                {dir && <span className={`dir ${DIRECTION_CLASS[dir] ?? ''}`}>{dir}</span>}
              </a>
            )
          })}
        </div>
      </header>

      <nav className="tabs" role="tablist">
        {TABS.map(([t, label]) => (
          <a key={t} role="tab" aria-selected={tab === t} className={`tab ${tab === t ? 'active' : ''}`} href={`#${t}`}>{label}</a>
        ))}
      </nav>

      <main>
        {tab === 'compare' && (
          <>
            <div className="toolbar card">
              <div className="seg" role="group" aria-label="Value source">
                <button className={source === 'pipeline' ? 'on' : ''} onClick={() => setSource('pipeline')}>Pipeline output</button>
                <button className={source === 'manual' ? 'on' : ''} onClick={() => setSource('manual')}>Manual reference</button>
              </div>
              <div className="seg" role="group" aria-label="Groups">
                {ALL_GROUPS.map((g) => (
                  <button key={g} className={groups.includes(g) ? 'on' : ''}
                    onClick={() => setGroups(groups.includes(g) ? groups.filter((x) => x !== g) : ALL_GROUPS.filter((x) => x === g || groups.includes(x)))}>
                    {g === 'causal' ? 'Causal' : g}
                  </button>
                ))}
              </div>
              <span className="muted small">Click any cell to see its quotes, pages and checks. ❝ = quotes · ⚑ = review flags</span>
            </div>
            <Matrix data={data} source={source} selected={sel} onSelect={setSel} groups={groups} />
          </>
        )}
        {tab === 'meaning' && <Meaning data={data} source={source} onSelect={setSel} />}
        {tab === 'evidence' && <Evidence data={data} onSelect={setSel} />}
        {tab === 'graphs' && <Suspense fallback={<p className="muted">Loading graphs…</p>}><Graphs data={data} /></Suspense>}
        {tab === 'method' && <Method data={data} />}
      </main>

      {sel && <Drawer data={data} sel={sel} onClose={() => setSel(null)} />}

      <footer className="foot muted small">
        Built for the TIB EcoAIRE screening task (Ref. 44/2026). Source, data and method: <a href="https://github.com/Billu98/ecoaire-hoce-explorer">github.com/Billu98/ecoaire-hoce-explorer</a>.
      </footer>
    </div>
  )
}
