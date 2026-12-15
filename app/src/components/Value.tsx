import { valueLines } from '../format'

export function Value({ value, compact = false }: { value: unknown; compact?: boolean }) {
  const lines = valueLines(value)
  if (lines.length === 0) return <span className="muted">not reported</span>
  if (lines.length === 1 && !Array.isArray(value)) return <span>{lines[0]}</span>
  const shown = compact ? lines.slice(0, 4) : lines
  return (
    <ul className="value-list">
      {shown.map((l, i) => (
        <li key={i}>{l}</li>
      ))}
      {compact && lines.length > shown.length && <li className="muted">+{lines.length - shown.length} more</li>}
    </ul>
  )
}
