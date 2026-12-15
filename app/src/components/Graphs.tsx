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

function groupByConcept(graph: Graph): { nodes: (GNode & { parent?: string })[]; edges: Graph['edges'] } {
  const parent = new Map<string, string>()
  for (const e of graph.edges) if (e.type === 'maps_to' && !parent.has(e.source)) parent.set(e.source, e.target)
  const used = new Set(parent.values())
  const nodes = graph.nodes
    .filter((n) => n.type !== 'concept' || used.has(n.id))
    .map((n) => (parent.has(n.id) ? { ...n, parent: parent.get(n.id) } : n))
  return { nodes, edges: graph.edges.filter((e) => e.type !== 'maps_to') }
}

function CyGraph({ graph, layout, selected, onPick, compound = false, rankDir = 'LR' }: { graph: Graph; layout: 'dagre' | 'fcose'; selected: string | null; onPick: (n: GNode) => void; compound?: boolean; rankDir?: 'LR' | 'TB' }) {
  const ref = useRef<HTMLDivElement>(null)
  const cyRef = useRef<cytoscape.Core | null>(null)
  useEffect(() => {
    if (!ref.current) return
    const g = compound ? groupByConcept(graph) : graph
    const ids = new Set(g.nodes.map((n) => n.id))
    const cy = cytoscape({
      container: ref.current,
      elements: [
        ...g.nodes.map((n) => ({ data: { ...n, label: n.label && n.label.length > 70 ? `${n.label.slice(0, 67)}…` : n.label, color: nodeColor(n), shape: TYPE_SHAPE[n.type] ?? 'ellipse', raw: n } })),
        ...g.edges.filter((e) => ids.has(e.source) && ids.has(e.target)).map((e, i) => ({
          data: { id: `e${i}`, ...e, elabel: e.sign ? `${e.label ?? e.type} (${e.sign})` : e.label ?? e.type, ecolor: (e.sign && SIGN_COLOR[e.sign]) || '#94a3b8' },
        })),
      ],
      style: [
        { selector: 'node', style: { 'background-color': 'data(color)', shape: 'data(shape)' as any, label: 'data(label)', color: '#0f172a', 'font-size': 10, 'text-wrap': 'wrap', 'text-max-width': '120px', 'text-valign': 'bottom', 'text-margin-y': 4, width: 22, height: 22 } },
        { selector: 'edge', style: { width: 1.6, 'line-color': 'data(ecolor)', 'target-arrow-color': 'data(ecolor)', 'target-arrow-shape': 'triangle', 'curve-style': 'bezier', label: 'data(elabel)', 'font-size': 8, color: '#475569', 'text-rotation': 'autorotate', 'text-background-color': '#fff', 'text-background-opacity': 0.8 } },
        { selector: 'node[type = "quote"]', style: { label: '', width: 12, height: 12 } },
        ...(g.edges.length > 60 ? [{ selector: 'edge', style: { label: '' } }] : []),
        { selector: ':parent', style: { shape: 'round-rectangle', 'background-color': '#ede9fe', 'background-opacity': 0.55, 'border-color': '#7c3aed', 'border-width': 1.5, 'text-valign': 'top', 'text-halign': 'center', 'text-margin-y': -4, 'font-size': 13, 'font-weight': 700, color: '#5b21b6', padding: '18px' } as any },
        { selector: '.faded', style: { opacity: 0.15 } },
        { selector: '.hl', style: { 'border-width': 3, 'border-color': '#f59e0b' } },
      ],
      layout: layout === 'dagre' ? ({ name: 'dagre', rankDir, nodeSep: rankDir === 'TB' ? 12 : 40, rankSep: rankDir === 'TB' ? 110 : 160 } as any) : ({ name: 'fcose', animate: false, quality: 'proof', nodeRepulsion: 9000, idealEdgeLength: compound ? 160 : 110, nestingFactor: 0.6, nodeSeparation: 90, packComponents: true, tilingPaddingVertical: 30, tilingPaddingHorizontal: 30 } as any),
      wheelSensitivity: 0.2,
    })
    cy.on('tap', 'node', (evt) => onPick(evt.target.data('raw')))
    cyRef.current = cy
    return () => cy.destroy()
  }, [graph, layout, compound, rankDir])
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
  const wrap = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const onFs = () => { const cy = cyRef.current; if (cy) { cy.resize(); cy.fit(undefined, 30) } }
    document.addEventListener('fullscreenchange', onFs)
    return () => document.removeEventListener('fullscreenchange', onFs)
  }, [])
  const zoom = (f: number) => { const cy = cyRef.current; if (cy) cy.zoom({ level: cy.zoom() * f, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } }) }
  return (
    <div className="cy-wrap" ref={wrap}>
      <div className="cy-tools">
        <button onClick={() => zoom(1.3)} title="Zoom in">+</button>
        <button onClick={() => zoom(1 / 1.3)} title="Zoom out">−</button>
        <button onClick={() => cyRef.current?.fit(undefined, 30)} title="Fit to view">Fit</button>
        <button onClick={() => (document.fullscreenElement ? document.exitFullscreen() : wrap.current?.requestFullscreen())} title="Full screen">Full screen</button>
      </div>
      <div className="cy" ref={ref} role="img" aria-label="Interactive graph. Scroll to zoom, drag to pan, click a node for details." />
    </div>
  )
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

const PANELS: { key: 'hierarchy' | 'causal' | 'knowledge' | 'provenance'; title: string; subtitle: string; layout: 'dagre' | 'fcose'; compound?: boolean; rankDir?: 'LR' | 'TB' }[] = [
  { key: 'hierarchy', title: 'Hypothesis hierarchy', subtitle: 'How each study narrows, broadens or shifts the canonical claim', layout: 'dagre' },
  { key: 'causal', title: 'Causal graph', subtitle: 'Cause → effect links each study tests or proposes; purple boxes group each study\'s variables under a shared concept', layout: 'fcose', compound: true },
  { key: 'knowledge', title: 'Knowledge graph', subtitle: 'Papers, measured variables, concepts, taxa, regions and methods', layout: 'fcose' },
  { key: 'provenance', title: 'Provenance graph', subtitle: 'Field → quote → PDF block → paper, for one H-O-C-E group at a time', layout: 'dagre', rankDir: 'TB' },
]

export function Graphs({ data }: { data: AppData }) {
  const [picked, setPicked] = useState<GNode | null>(null)
  const [docFilter, setDocFilter] = useState<string>('all')
  const [provGroup, setProvGroup] = useState<string>('E')
  if (!data.graphs) return <p className="muted">No graph data exported.</p>
  const filter = (g: Graph): Graph => {
    if (docFilter === 'all') return g
    const nodes = g.nodes.filter((n) => !n.doc_id || n.doc_id === docFilter)
    const ids = new Set(nodes.map((n) => n.id))
    return { nodes, edges: g.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) }
  }
  const provenanceFor = (g: Graph): Graph => {
    const rank: Record<string, number> = { field: 0, quote: 1, block: 2, paper: 3 }
    const seeds = g.nodes.filter((n) => n.type === 'field' && n.id.split(':')[2]?.startsWith(`${provGroup}.`)).map((n) => n.id)
    const keep = new Set(seeds)
    const type = new Map(g.nodes.map((n) => [n.id, n.type]))
    let frontier = new Set(seeds)
    while (frontier.size) {
      const next = new Set<string>()
      for (const e of g.edges) {
        for (const [a, b] of [[e.source, e.target], [e.target, e.source]]) {
          if (frontier.has(a) && !keep.has(b) && (rank[type.get(b) ?? ''] ?? -1) > (rank[type.get(a) ?? ''] ?? 9)) { keep.add(b); next.add(b) }
        }
      }
      frontier = next
    }
    const nodes = g.nodes.filter((n) => keep.has(n.id))
    return { nodes, edges: g.edges.filter((e) => keep.has(e.source) && keep.has(e.target)) }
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
        const shown = p.key === 'provenance' ? provenanceFor(filter(g)) : filter(g)
        return (
          <GraphPanel key={p.key} title={p.title} subtitle={`${p.subtitle} · ${shown.nodes.length} nodes`}>
            {() => (
              <>
                {p.key === 'provenance' && (
                  <div className="seg small graph-seg">{['H', 'O', 'C', 'E', 'causal'].map((k) => (
                    <button key={k} className={provGroup === k ? 'on' : ''} onClick={() => setProvGroup(k)}>{k === 'causal' ? 'Causal' : k}</button>
                  ))}</div>
                )}
                <CyGraph graph={shown} layout={p.layout} compound={p.compound} rankDir={p.rankDir} selected={picked?.id ?? null} onPick={setPicked} />
              </>
            )}
          </GraphPanel>
        )
      })}
    </div>
  )
}
