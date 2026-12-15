export type GroupId = 'H' | 'O' | 'C' | 'E' | 'causal'

export interface Provenance {
  quote: string
  block_id?: string | null
  page_pdf?: number | null
  page_journal?: number | null
  page_label?: string | null
  section?: string | string[] | null
  label?: string | null
  bbox?: number[] | null
  match?: 'exact' | 'table_cells' | 'derived' | 'fuzzy' | 'none' | null
  image?: string | null
}

export interface Judge {
  faithfulness: number
  relevance: number
  completeness: number
  precision: number
  calibration: number
  pass: boolean
  issues: string[]
}

export interface FieldRecord {
  value: unknown
  status: 'reported' | 'inferred' | 'not_reported'
  confidence?: number
  note?: string
  provenance: Provenance[]
  support?: { verdict: 'supported' | 'partial' | 'unsupported'; unsupported_parts: string[]; reason: string } | null
  judge?: Judge | null
  flags: string[]
  gold?: { value: unknown; agreement?: 'equivalent' | 'partial' | 'different' | null; reason?: string | null } | null
}

export interface PaperRecord {
  doc_id: string
  groups: Partial<Record<GroupId, { fields: Record<string, FieldRecord> }>>
  retrieval?: Partial<Record<GroupId, { chunk_id: string; rerank_score: number; pages?: number[] }[]>>
}

export interface Paper {
  id: string
  citation: string
  doi: string
  url?: string
  open_access: boolean
  license: string
  expert_annotation?: Record<string, string>
  short?: string
}

export interface Hypothesis {
  id: string
  label: string
  statement: string
}

export interface Comparison {
  relations: { doc_id: string; relation: 'same' | 'narrower' | 'broader' | 'shifted'; rationale: string; cited_fields: string[]; confidence: number }[]
  differences: { dimension: string; studies: string[]; kind: 'measurement' | 'meaning'; description: string; test_applied: string; cited_fields: string[]; confidence: number }[]
  synthesis: string
}

export interface GNode { id: string; type: string; label: string; doc_id?: string | null; detail?: unknown }
export interface GEdge { source: string; target: string; type: string; label?: string; doc_id?: string | null; sign?: string | null }
export interface Graph { nodes: GNode[]; edges: GEdge[] }
export interface Graphs {
  hierarchy: Graph
  causal: Graph
  knowledge: Graph
  provenance: Graph
  evidence: { doc_id: string; direction: string; strength?: string; effect_sizes?: unknown[]; field_ids?: string[] }[] | Graph
}

export interface AppData {
  hypothesis: Hypothesis
  papers: Paper[]
  records: Record<string, PaperRecord>
  gold: Record<string, any>
  comparison: Comparison | null
  graphs: Graphs | null
  evaluation: any
}
