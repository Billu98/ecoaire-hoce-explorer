import type { GroupId } from './types'

export const GROUPS: { id: GroupId; label: string; question: string }[] = [
  { id: 'H', label: 'Hypothesis', question: 'What claim does the paper test?' },
  { id: 'O', label: 'Operationalization', question: 'How are disturbance and invasion success measured?' },
  { id: 'C', label: 'Context', question: 'Where, when, which organisms, which design?' },
  { id: 'E', label: 'Evidence', question: 'What was found, and how strong is it?' },
  { id: 'causal', label: 'Causal claims', question: 'Which cause-effect links are tested or proposed?' },
]

export const FIELD_ORDER: Record<GroupId, string[]> = {
  H: ['stated', 'normalized', 'relation_note'],
  O: ['disturbance_variable', 'invasion_success_variable', 'covariates', 'methods'],
  C: ['ecosystem', 'taxa', 'region', 'time', 'scale', 'design'],
  E: ['direction', 'strength', 'summary', 'effect_sizes', 'uncertainty'],
  causal: ['causal_claims'],
}

export function fieldLabel(f: string): string {
  const map: Record<string, string> = {
    stated: 'Stated hypothesis',
    normalized: 'Normalised claim',
    relation_note: 'Difference from canonical',
    disturbance_variable: 'Disturbance measured as',
    invasion_success_variable: 'Invasion success measured as',
    covariates: 'Covariates / rival factors',
    methods: 'Analysis methods',
    effect_sizes: 'Effect sizes',
    causal_claims: 'Cause → effect',
  }
  return map[f] ?? f.charAt(0).toUpperCase() + f.slice(1).replace(/_/g, ' ')
}

export const SIGN_TEXT: Record<string, string> = { '+': 'increases', '-': 'decreases', '0': 'no effect on' }

/** Plain-text rendering of any field value (used for lists and search). */
export function valueLines(value: unknown): string[] {
  if (value == null) return []
  if (Array.isArray(value)) return value.flatMap((v) => valueLines(v))
  if (typeof value === 'object') {
    const o = value as Record<string, unknown>
    if ('cause' in o && 'effect' in o) {
      const t = o.claim_type ? ` [${String(o.claim_type).replace(/_/g, ' ')}]` : ''
      return [`${o.cause} → ${SIGN_TEXT[String(o.sign)] ?? o.sign} → ${o.effect}${t}`]
    }
    if ('label' in o && 'value' in o) {
      const stat = o.unit_or_statistic ? ` (${o.unit_or_statistic})` : ''
      const src = o.source ? ` — ${o.source}` : ''
      return [`${o.label}: ${o.value}${stat}${src}`]
    }
    return [Object.entries(o).map(([k, v]) => `${k}: ${v}`).join('; ')]
  }
  return [String(value)]
}

export const DIRECTION_CLASS: Record<string, string> = {
  supports: 'dir-support',
  contradicts: 'dir-contra',
  mixed: 'dir-mixed',
  'partly supports': 'dir-mixed',
  partly_supports: 'dir-mixed',
  not_tested: 'dir-none',
}

export const FLAG_TEXT: Record<string, string> = {
  quote_not_found: 'A quote could not be found in the PDF text',
  quote_not_in_chunk: 'A quote is not verbatim in the retrieved passage',
  page_mismatch: 'Quote found on a different page than cited',
  number_not_in_quote: 'A number in the value does not appear in the quotes',
  not_reported: 'The paper does not report this field',
  support_not_full: 'Quotes only partly support the value',
  judge_fail: 'The LLM judge failed this value',
  low_confidence: 'Extractor confidence below 0.6',
  parser_disagreement: 'Two PDF parsers disagree on this table',
  gold_disagreement: 'Differs from the manual reference extraction',
  expert_disagreement: 'Verdict differs from the Hi-Knowledge expert annotation',
  causal_overclaim: 'Causal wording on an observational design',
}
