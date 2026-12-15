import { describe, expect, it } from 'vitest'
import { valueLines } from './format'

describe('valueLines', () => {
  it('renders null as no lines', () => expect(valueLines(null)).toEqual([]))
  it('renders strings and lists', () => {
    expect(valueLines('a')).toEqual(['a'])
    expect(valueLines(['a', 'b'])).toEqual(['a', 'b'])
  })
  it('renders causal claims with sign words', () => {
    expect(valueLines({ cause: 'dams', effect: 'invasion', sign: '+', claim_type: 'tested_association' }))
      .toEqual(['dams → increases → invasion [tested association]'])
    expect(valueLines({ cause: 'stress', effect: 'occurrence', sign: '0' })).toEqual(['stress → no effect on → occurrence'])
  })
  it('renders effect sizes with statistic and source', () => {
    expect(valueLines({ label: 'OR', value: 2.4, unit_or_statistic: 'odds ratio', source: 'Table 1' }))
      .toEqual(['OR: 2.4 (odds ratio) — Table 1'])
  })
})
