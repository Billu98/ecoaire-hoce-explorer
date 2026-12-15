import type { AppData } from '../types'
import { shortName } from '../data'
import { fieldsOf, displayValue, type Source, type Selection } from './Matrix'
import { Value } from './Value'

const REL_TEXT: Record<string, string> = {
  same: 'tests the canonical claim with the same meaning',
  narrower: 'tests a narrower version of the claim',
  broader: 'tests a broader version of the claim',
  shifted: 'tests a related claim whose concepts have shifted',
}

const DIM_ROWS: { dim: string; label: string; group: 'O' | 'C' | 'H'; field: string }[] = [
  { dim: 'disturbance', label: 'Disturbance', group: 'O', field: 'disturbance_variable' },
  { dim: 'invasion_success', label: 'Invasion success', group: 'O', field: 'invasion_success_variable' },
  { dim: 'system_scale', label: 'System & scale', group: 'C', field: 'scale' },
  { dim: 'design', label: 'Design', group: 'C', field: 'design' },
]

export function Meaning({ data, source, onSelect }: { data: AppData; source: Source; onSelect: (s: Selection) => void }) {
  const cmp = data.comparison
  return (
    <div className="stack">
      <section className="card explainer">
        <h2>Measurement or meaning?</h2>
        <p>
          A <span className="kind kind-measurement">measurement</span> difference means the studies use different rulers for the <em>same</em> concept.
          A <span className="kind kind-meaning">meaning</span> difference means the concept itself has changed, so the studies' results do not bear on exactly the same claim.
          The test applied to each difference: <em>“If both studies had found the same result, would they be confirming the same claim?”</em>
        </p>
      </section>

      {cmp && (
        <section className="card">
          <h3>How each study's hypothesis relates to the canonical one</h3>
          <div className="relations">
            <div className="canon">“{data.hypothesis.statement}”</div>
            {cmp.relations.map((r) => (
              <div key={r.doc_id} className="relation">
                <div className={`rel-badge rel-${r.relation}`}>{r.relation}</div>
                <div>
                  <strong>{shortName(r.doc_id)}</strong> <span className="muted">{REL_TEXT[r.relation]}</span>
                  <p>{r.rationale}</p>
                  <div className="small muted">Grounded in: {r.cited_fields.join(', ')} · confidence {r.confidence.toFixed(2)}</div>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section className="card">
        <h3>Side by side, per dimension</h3>
        <div className="matrix-wrap">
          <table className="matrix dims">
            <thead><tr><th className="field-col">Dimension</th>{data.papers.map((p) => <th key={p.id}>{shortName(p.id)}</th>)}<th>Difference type</th></tr></thead>
            <tbody>
              {DIM_ROWS.map((row) => {
                const diffs = cmp?.differences.filter((d) => d.dimension === row.dim) ?? []
                return (
                  <tr key={row.dim}>
                    <th className="field-col">{row.label}</th>
                    {data.papers.map((p) => (
                      <td key={p.id} className="cell">
                        <button className="cell-btn" onClick={() => onSelect({ doc: p.id, group: row.group, field: row.field })}>
                          <Value value={displayValue(fieldsOf(data, p.id, row.group)[row.field], source)} compact />
                        </button>
                      </td>
                    ))}
                    <td className="kinds">
                      {diffs.length === 0 ? <span className="muted">—</span> : diffs.map((d, i) => (
                        <div key={i} className="kind-line"><span className={`kind kind-${d.kind}`}>{d.kind}</span> <span className="small">{d.studies.map(shortName).join(' vs ')}</span></div>
                      ))}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </section>

      {cmp && (
        <section className="card">
          <h3>Every difference, with its reasoning</h3>
          <div className="diffs">
            {cmp.differences.map((d, i) => (
              <article key={i} className={`diff diff-${d.kind}`}>
                <header><span className={`kind kind-${d.kind}`}>{d.kind}</span> <strong>{d.dimension.replace(/_/g, ' ')}</strong> <span className="muted small">{d.studies.map(shortName).join(' · ')}</span></header>
                <p>{d.description}</p>
                <p className="small"><strong>Test:</strong> {d.test_applied}</p>
                <p className="small muted">Grounded in: {d.cited_fields.join(', ')} · confidence {d.confidence.toFixed(2)}</p>
              </article>
            ))}
          </div>
          <h3>Synthesis</h3>
          <p className="synthesis">{cmp.synthesis}</p>
        </section>
      )}
    </div>
  )
}
