import type { AppData } from '../types'
import { DIRECTION_CLASS } from '../format'
import { shortName } from '../data'
import { fieldsOf, type Selection } from './Matrix'
import { Value } from './Value'

const EXPERT_MAP: Record<string, string> = { Supported: 'supports', Questioned: 'contradicts', Undecided: 'mixed' }

export function Evidence({ data, onSelect }: { data: AppData; onSelect: (s: Selection) => void }) {
  return (
    <div className="evidence-grid">
      {data.papers.map((p) => {
        const E = fieldsOf(data, p.id, 'E')
        const dir = String(E.direction?.value ?? 'not reported')
        const gold = data.gold[p.id]?.E?.direction
        const expert = p.expert_annotation?.verdict
        return (
          <article key={p.id} className="card ev-card">
            <header>
              <h3>{shortName(p.id)}</h3>
              <button className={`dir big ${DIRECTION_CLASS[dir] ?? ''}`} onClick={() => onSelect({ doc: p.id, group: 'E', field: 'direction' })}>{dir}</button>
              {E.strength?.value != null && <span className="chip">{String(E.strength.value)} evidence</span>}
            </header>
            <table className="verdicts">
              <tbody>
                <tr><th>Pipeline</th><td>{dir}</td></tr>
                <tr><th>Manual reference</th><td>{gold ?? '—'}</td></tr>
                <tr><th>Hi-K expert sheet</th><td>{expert ? `${expert}${EXPERT_MAP[expert] ? ` (≈ ${EXPERT_MAP[expert]})` : ''}` : 'not annotated (published after the sheet)'}</td></tr>
              </tbody>
            </table>
            <button className="linkish" onClick={() => onSelect({ doc: p.id, group: 'E', field: 'summary' })}><Value value={E.summary?.value} /></button>
            <h4>Effect sizes</h4>
            <button className="linkish" onClick={() => onSelect({ doc: p.id, group: 'E', field: 'effect_sizes' })}><Value value={E.effect_sizes?.value} /></button>
            <h4>Caveats</h4>
            <button className="linkish" onClick={() => onSelect({ doc: p.id, group: 'E', field: 'uncertainty' })}><Value value={E.uncertainty?.value} /></button>
          </article>
        )
      })}
    </div>
  )
}
