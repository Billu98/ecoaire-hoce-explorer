import type { AppData, Paper, PaperRecord } from './types'

const BASE = (import.meta.env.VITE_DATA_BASE as string | undefined) ?? 'data/'

async function getJson<T>(path: string, optional = false): Promise<T | null> {
  const res = await fetch(BASE + path)
  if (!res.ok) {
    if (optional) return null
    throw new Error(`Could not load ${path} (${res.status})`)
  }
  return (await res.json()) as T
}

export const SHORT: Record<string, string> = {
  johnson2008: 'Johnson et al. 2008',
  kang2007: 'Kang et al. 2007',
  haase2023: 'Haase et al. 2023',
}

export function shortName(id: string): string {
  return SHORT[id] ?? id
}

export async function loadData(): Promise<AppData> {
  const [hypothesis, papers] = await Promise.all([
    getJson<AppData['hypothesis']>('hypothesis.json'),
    getJson<Paper[]>('papers.json'),
  ])
  const ids = papers!.map((p) => p.id)
  const records: Record<string, PaperRecord> = {}
  const gold: Record<string, any> = {}
  await Promise.all(
    ids.map(async (id) => {
      records[id] = (await getJson<PaperRecord>(`records/${id}.json`))!
      gold[id] = await getJson<any>(`gold/${id}.json`, true)
    }),
  )
  const [comparison, graphs, evaluation] = await Promise.all([
    getJson<AppData['comparison']>('comparison.json', true),
    getJson<AppData['graphs']>('graphs.json', true),
    getJson<any>('eval.json', true),
  ])
  return { hypothesis: hypothesis!, papers: papers!, records, gold, comparison, graphs, evaluation }
}

export function assetUrl(path: string): string {
  return BASE + path
}

/** Link to the exact PDF page for open-access papers; DOI otherwise. */
export function sourceLink(paper: Paper, pagePdf?: number | null): string {
  if (paper.open_access && paper.id === 'haase2023' && pagePdf) {
    return `https://www.nature.com/articles/s41586-023-06400-1.pdf#page=${pagePdf}`
  }
  return paper.url ?? `https://doi.org/${paper.doi}`
}
