import { useEffect, useRef, useState } from 'react'
import cytoscape from 'cytoscape'
import dagre from 'cytoscape-dagre'
// @ts-expect-error no bundled types
import fcose from 'cytoscape-fcose'
import type { AppData, Graph, GNode } from '../types'
import { shortName } from '../data'

cytoscape.use(dagre)
cytoscape.use(fcose)

const DOC_COLOR: Record<string, string> = { johnson2008: '#2563eb', kang2007: '#ea580c', haase2023: '#059669' }
const TYPE_SHAPE: Record<string, string> = {
  hypothesis: 'round-rectangle', concept: 'hexagon', paper: 'rectangle', term: 'ellipse', taxon: 'diamond',
  region: 'tag', method: 'round-tag', field: 'round-rectangle', quote: 'ellipse', block: 'rectangle',
}
const SIGN_COLOR: Record<string, string> = { '+': '#16a34a', '-': '#dc2626', '0': '#9ca3af' }

function nodeColor(n: GNode): string {
  if (n.id === 'hyp:canonical') return '#111827'
  if (n.type === 'concept') return '#7c3aed'
  return (n.doc_id && DOC_COLOR[n.doc_id]) || '#64748b'
}

function CyGraph({ graph, layout, selected, onPick }: { graph: Graph; layout: 'dagre' | 'fcose'; selected: string | null; onPick: (n: GNode) => void }) {
  const ref = useRef<HTMLDivElement>(null)
  const cyRef = useRef<cytoscape.Core | null>(null)
  useEffect(() => {
    if (!ref.current) return
    const ids = new Set(graph.nodes.map((n) => n.id))
    const cy = cytoscape({
      container: ref.current,
      elements: [
        ...graph.nodes.map((n) => ({ data: { ...n, color: nodeColor(n), shape: TYPE_SHAPE[n.type] ?? 'ellipse', raw: n } })),
        ...graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e, i) => ({
          data: { id: `e${i}`, ...e, elabel: e.sign ? `${e.label ?? e.type} (${e.sign})` : e.label ?? e.type, ecolor: (e.sign && SIGN_COLOR[e.sign]) || '#94a3b8' },
        })),
      ],
      style: [
        { selector: 'node', style: { 'background-color': 'data(color)', shape: 'data(shape)' as any, label: 'data(label)', color: '#0f172a', 'font-size': 10, 'text-wrap': 'wrap', 'text-max-width': '120px', 'text-valign': 'bottom', 'text-margin-y': 4, width: 22, height: 22 } },
        { selector: 'edge', style: { width: 1.6, 'line-color': 'data(ecolor)', 'target-arrow-color': 'data(ecolor)', 'target-arrow-shape': 'triangle', 'curve-style': 'bezier', label: 'data(elabel)', 'font-size': 8, color: '#475569', 'text-rotation': 'autorotate', 'text-background-color': '#fff', 'text-background-opacity': 0.8 } },
        { selector: '.faded', style: { opacity: 0.15 } },
        { selector: '.hl', style: { 'border-width': 3, 'border-color': '#f59e0b' } },
      ],
      layout: layout === 'dagre' ? ({ name: 'dagre', rankDir: 'LR', nodeSep: 40, rankSep: 160 } as any) : ({ name: 'fcose', animate: false, quality: 'proof', nodeRepulsion: 12000, idealEdgeLength: 110, nodeSeparation: 120, packComponents: true } as any),
      wheelSensitivity: 0.2,
    })
    cy.on('tap', 'node', (evt) => onPick(evt.target.data('raw')))
    cyRef.current = cy
    return () => cy.destroy()
  }, [graph, layout])
  useEffect(() => {
    const cy = cyRef.current
    if (!cy) return
    cy.elements().removeClass('faded hl')
    if (!selected) return
    const node = cy.getElementById(selected)
    if (node.empty()) return
    const hood = node.closedNeighborhood()
    cy.elements().not(hood).addClass('faded')
    node.addClass('hl')
  }, [selected, graph])
  return <div className="cy" ref={ref} role="img" aria-label="Interactive graph" />
}

export function GraphPanel({ title, subtitle, children }: { title: string; subtitle: string; children: (open: boolean) => React.ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <section className={`card graph-panel ${open ? 'open' : ''}`}>
      <button className="expander" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="chev" aria-hidden>{open ? '▾' : '▸'}</span>
        <span className="exp-title"><strong>{title}</strong><span className="muted small">{subtitle}</span></span>
        <span className="exp-cta">{open ? 'Collapse graph' : 'Expand to see this graph'}</span>
      </button>
      {open && <div className="graph-body">{children(open)}</div>}
    </section>
  )
}

function Legend() {
  return (
    <div className="legend small">
      {Object.entries(DOC_COLOR).map(([d, c]) => <span key={d}><i style={{ background: c }} />{shortName(d)}</span>)}
      <span><i style={{ background: '#7c3aed' }} />shared concept</span>
      <span><i style={{ background: '#111827' }} />canonical hypothesis</span>
      <span><b style={{ color: SIGN_COLOR['+'] }}>—</b> + <b style={{ color: SIGN_COLOR['-'] }}>—</b> − <b style={{ color: SIGN_COLOR['0'] }}>—</b> no effect</span>
    </div>
  )
}

function detailText(n: GNode): string {
  if (n.detail == null) return ''
  return typeof n.detail === 'string' ? n.detail : JSON.stringify(n.detail, null, 1)
}

const PANELS: { key: 'hierarchy' | 'causal' | 'knowledge' | 'provenance'; title: string; subtitle: string; layout: 'dagre' | 'fcose' }[] = [
  { key: 'hierarchy', title: 'Hypothesis hierarchy', subtitle: 'How each study narrows, broadens or shifts the canonical claim', layout: 'dagre' },
  { key: 'causal', title: 'Causal graph', subtitle: 'Cause → effect links each study tests or proposes, joined through shared concepts', layout: 'dagre' },
  { key: 'knowledge', title: 'Knowledge graph', subtitle: 'Papers, measured variables, concepts, taxa, regions and methods', layout: 'fcose' },
  { key: 'provenance', title: 'Provenance graph', subtitle: 'Field → quote → PDF block → paper', layout: 'dagre' },
]

export function Graphs({ data }: { data: AppData }) {
  const [picked, setPicked] = useState<GNode | null>(null)
  const [docFilter, setDocFilter] = useState<string>('all')
  if (!data.graphs) return <p className="muted">No graph data exported.</p>
  const filter = (g: Graph): Graph => {
    if (docFilter === 'all') return g
    const nodes = g.nodes.filter((n) => !n.doc_id || n.doc_id === docFilter)
    const ids = new Set(nodes.map((n) => n.id))
    return { nodes, edges: g.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) }
  }
  return (
    <div className="stack">
      <div className="card toolbar">
        <label>Show study: <select value={docFilter} onChange={(e) => setDocFilter(e.target.value)}>
          <option value="all">all three</option>
          {data.papers.map((p) => <option key={p.id} value={p.id}>{shortName(p.id)}</option>)}
        </select></label>
        <span className="muted small">Click a node to highlight it — the same node is highlighted in every open graph.</span>
        <Legend />
      </div>
      {picked && (
        <div className="card picked">
          <strong>{picked.label}</strong> <span className="chip">{picked.type}</span>{picked.doc_id && <span className="chip">{shortName(picked.doc_id)}</span>}
          <code className="muted small">{picked.id}</code>
          {detailText(picked) && <pre className="detail">{detailText(picked)}</pre>}
          <button className="linkish small" onClick={() => setPicked(null)}>clear</button>
        </div>
      )}
      {PANELS.map((p) => {
        const g = data.graphs![p.key] as Graph | undefined
        if (!g?.nodes) return null
        return (
          <GraphPanel key={p.key} title={p.title} subtitle={`${p.subtitle} · ${g.nodes.length} nodes`}>
            {() => <CyGraph graph={filter(g)} layout={p.layout} selected={picked?.id ?? null} onPick={setPicked} />}
          </GraphPanel>
        )
      })}
    </div>
  )
}
