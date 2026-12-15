import { Fragment } from 'react'
import type { AppData, FieldRecord, GroupId } from '../types'
import { DIRECTION_CLASS, FIELD_ORDER, GROUPS, fieldLabel } from '../format'
import { shortName } from '../data'
import { Value } from './Value'

export type Selection = { doc: string; group: GroupId; field: string }
export type Source = 'pipeline' | 'manual'

export function fieldsOf(data: AppData, doc: string, group: GroupId): Record<string, FieldRecord> {
  return data.records[doc]?.groups[group]?.fields ?? {}
}

export function orderedFields(data: AppData, group: GroupId): string[] {
  const seen = new Set<string>(FIELD_ORDER[group])
  const extra: string[] = []
  for (const p of data.papers) for (const f of Object.keys(fieldsOf(data, p.id, group))) if (!seen.has(f)) { seen.add(f); extra.push(f) }
  return [...FIELD_ORDER[group], ...extra].filter((f) => data.papers.some((p) => f in fieldsOf(data, p.id, group)))
}

export function displayValue(rec: FieldRecord | undefined, source: Source): unknown {
  if (!rec) return null
  return source === 'manual' ? rec.gold?.value ?? null : rec.value
}

export function Matrix({ data, source, selected, onSelect, groups }: {
  data: AppData; source: Source; selected: Selection | null; onSelect: (s: Selection) => void; groups: GroupId[]
}) {
  return (
    <div className="matrix-wrap">
      <table className="matrix">
        <thead>
          <tr>
            <th className="field-col">Field</th>
            {data.papers.map((p) => (
              <th key={p.id}>
                <div className="paper-head">{shortName(p.id)}</div>
                <div className="muted small">{p.open_access ? 'Open access · CC BY' : 'Paywalled · quotes only'}</div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {GROUPS.filter((g) => groups.includes(g.id)).map((g) => (
            <Fragment key={g.id}>
              <tr className="group-row">
                <td colSpan={data.papers.length + 1}>
                  <span className={`group-badge g-${g.id}`}>{g.id === 'causal' ? '→' : g.id}</span>
                  <strong>{g.label}</strong> <span className="muted">— {g.question}</span>
                </td>
              </tr>
              {orderedFields(data, g.id).map((f) => (
                <tr key={f}>
                  <th className="field-col" scope="row">{fieldLabel(f)}</th>
                  {data.papers.map((p) => {
                    const rec = fieldsOf(data, p.id, g.id)[f]
                    const val = displayValue(rec, source)
                    const isSel = selected?.doc === p.id && selected.group === g.id && selected.field === f
                    const flags = rec?.flags ?? []
                    const dir = f === 'direction' && typeof val === 'string' ? DIRECTION_CLASS[val] ?? '' : ''
                    return (
                      <td key={p.id} className={`cell ${isSel ? 'selected' : ''}`}>
                        <button className="cell-btn" onClick={() => onSelect({ doc: p.id, group: g.id, field: f })}
                          aria-label={`Show sources for ${fieldLabel(f)} in ${shortName(p.id)}`}>
                          {dir ? <span className={`dir ${dir}`}>{String(val)}</span> : <Value value={val} compact />}
                          {source === 'pipeline' && rec?.status === 'not_reported' && rec.note && <p className="nr-note">{rec.note}</p>}
                          <span className="cell-meta">
                            {rec && rec.provenance.length > 0 && <span className="chip">❝ {rec.provenance.length}</span>}
                            {rec?.status === 'inferred' && <span className="chip chip-inf">inferred</span>}
                            {source === 'pipeline' && flags.length > 0 && <span className="chip chip-flag" title={flags.join(', ')}>⚑ {flags.length}</span>}
                            {source === 'pipeline' && rec?.gold?.agreement && (
                              <span className={`chip agree-${rec.gold.agreement}`} title="Agreement with manual reference">
                                {rec.gold.agreement === 'equivalent' ? '= ref' : rec.gold.agreement === 'partial' ? '≈ ref' : '≠ ref'}
                              </span>
                            )}
                          </span>
                        </button>
                      </td>
                    )
                  })}
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  )
}
