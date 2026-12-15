import type { AppData, Provenance } from '../types'
import { FLAG_TEXT, GROUPS, fieldLabel } from '../format'
import { assetUrl, shortName, sourceLink } from '../data'
import type { Selection } from './Matrix'
import { fieldsOf } from './Matrix'
import { Value } from './Value'

function goldQuotes(data: AppData, s: Selection): Provenance[] {
  const g = data.gold[s.doc]?.[s.group]
  if (!g?.provenance) return []
  return g.provenance.map((p: any) => ({
    quote: p.quote ?? '', label: p.ref ?? null, section: p.section ?? null,
    page_label: p.page ? String(p.page) : p.pdf_page ? `PDF p.${p.pdf_page}` : null,
    page_pdf: p.pdf_page ?? null,
  }))
}

function Quote({ p, data, doc }: { p: Provenance; data: AppData; doc: string }) {
  const paper = data.papers.find((x) => x.id === doc)!
  const section = Array.isArray(p.section) ? p.section.join(' › ') : p.section
  return (
    <figure className="quote">
      {p.quote ? <blockquote>“{p.quote.includes('<td') ? p.quote.replace(/<\/t[dh]>\s*<t[dh][^>]*>/g, ' | ').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim() : p.quote}”</blockquote> : <blockquote className="muted">(figure/table reference)</blockquote>}
      <figcaption>
        {p.page_label && <span className="chip">p. {p.page_label}</span>}
        {section && <span className="chip">{section}</span>}
        {p.label && <span className="chip chip-label">{p.label}</span>}
        {p.match && <span className={`chip match-${p.match}`} title="Checked against the PDF text layer">
          {p.match === 'exact' ? '✓ verbatim in PDF' : p.match === 'table_cells' ? '✓ table cells in PDF' : p.match === 'derived' ? '◇ from figure description (vision model)' : p.match === 'fuzzy' ? '≈ near-verbatim' : '✗ not found'}
        </span>}
        <a href={sourceLink(paper, p.page_pdf)} target="_blank" rel="noreferrer">
          {paper.open_access && p.page_pdf ? `open PDF page ${p.page_pdf} ↗` : 'DOI ↗'}
        </a>
      </figcaption>
      {p.image && <img className="crop" src={assetUrl(p.image)} alt={`${p.label ?? 'region'} from ${shortName(doc)}`} />}
    </figure>
  )
}

export function Drawer({ data, sel, onClose }: { data: AppData; sel: Selection; onClose: () => void }) {
  const rec = fieldsOf(data, sel.doc, sel.group)[sel.field]
  const group = GROUPS.find((g) => g.id === sel.group)!
  const gq = goldQuotes(data, sel)
  return (
    <aside className="drawer" aria-label="Source details">
      <div className="drawer-head">
        <div>
          <div className="muted small">{shortName(sel.doc)} · {group.label}</div>
          <h2>{fieldLabel(sel.field)}</h2>
        </div>
        <button className="icon-btn" onClick={onClose} aria-label="Close">✕</button>
      </div>
      {!rec ? <p className="muted">No value extracted.</p> : (
        <>
          <section>
            <h3>Pipeline value <span className="muted small">({rec.status}{rec.confidence != null ? `, confidence ${rec.confidence.toFixed(2)}` : ''})</span></h3>
            <div className="value-box"><Value value={rec.value} /></div>
            {rec.note && <p className="muted small">Note: {rec.note}</p>}
          </section>
          <section>
            <h3>Evidence ({rec.provenance.length})</h3>
            {rec.provenance.length === 0 && <p className="muted">No quote attached.</p>}
            {rec.provenance.map((p, i) => <Quote key={i} p={p} data={data} doc={sel.doc} />)}
          </section>
          {(rec.flags.length > 0) && (
            <section>
              <h3>Review flags</h3>
              <ul className="flags">{rec.flags.map((f) => <li key={f}><span className="chip chip-flag">⚑ {f}</span> {FLAG_TEXT[f] ?? ''}</li>)}</ul>
            </section>
          )}
          {(rec.support || rec.judge) && (
            <section>
              <h3>Checks</h3>
              {rec.support && <p><strong>Support check:</strong> <span className={`chip sup-${rec.support.verdict}`}>{rec.support.verdict}</span> {rec.support.reason}</p>}
              {rec.judge && (
                <div className="judge">
                  <strong>LLM judge:</strong> <span className={`chip ${rec.judge.pass ? 'sup-supported' : 'sup-unsupported'}`}>{rec.judge.pass ? 'pass' : 'fail'}</span>
                  <div className="scores">
                    {(['faithfulness', 'relevance', 'completeness', 'precision', 'calibration'] as const).map((k) => (
                      <div key={k} className="score"><span>{k}</span><meter min={0} max={5} value={rec.judge![k]} /><span>{rec.judge![k]}/5</span></div>
                    ))}
                  </div>
                  {rec.judge.issues.length > 0 && <ul className="small">{rec.judge.issues.map((x, i) => <li key={i}>{x}</li>)}</ul>}
                </div>
              )}
            </section>
          )}
          <section>
            <h3>Manual reference {rec.gold?.agreement && <span className={`chip agree-${rec.gold.agreement}`}>{rec.gold.agreement}</span>}</h3>
            {rec.gold ? <div className="value-box ref"><Value value={rec.gold.value} /></div> : <p className="muted">No manual value for this field.</p>}
            {rec.gold?.reason && <p className="muted small">{rec.gold.reason}</p>}
            {gq.length > 0 && <details><summary>Manual reference quotes for {group.label} ({gq.length})</summary>{gq.map((p, i) => <Quote key={i} p={p} data={data} doc={sel.doc} />)}</details>}
          </section>
        </>
      )}
    </aside>
  )
}
