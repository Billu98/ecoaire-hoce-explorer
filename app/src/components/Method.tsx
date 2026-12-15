import type { AppData } from '../types'

const STEPS: [string, string][] = [
  ['1 · Parse', 'Marker (layout, text, tables) + MinerU (second opinion on table cells) + GROBID (metadata, sections) + PyMuPDF text layer (exact characters, page coordinates). Output: one canonical block list per paper with page, bounding box, section and caption links.'],
  ['2 · Chunk', 'Structure-aware: paragraphs within a section, whole tables and single table rows, figures (caption + vision-model description + citing sentences), equations with their defining sentence. Each chunk gets a 1–2 sentence context header (GPT-6 Luna).'],
  ['3 · Index & retrieve', 'Qdrant (local) with BM25 sparse + text-embedding-3-large dense vectors, fused by reciprocal-rank fusion, reranked by a cross-encoder (bge-reranker-base). Each field is a specification; a planner (GPT-6 Luna) rewrites its sub-queries in the paper\'s own terms.'],
  ['4 · Extract', 'One generic extractor (GPT-6.3 Astra) for every H-O-C-E group, driven by the field specification and strict JSON schemas. It must copy a verbatim quote and chunk id for every value, or answer “not reported”.'],
  ['5 · Verify', 'Deterministic: every quote is searched in the PDF text layer (exact, else ≥95% fuzzy); numbers in a value must appear in its quotes. Table quotes are matched cell by cell. An LLM support check (GPT-6.2 Sol) tests whether the quotes entail the value.'],
  ['6 · Judge & route', 'A different model from the extractor (GPT-6.2 Sol) grades faithfulness, relevance, completeness, precision and calibration on anchored 1–5 rubrics. Rules flag items for human review; only flagged items need an expert.'],
  ['7 · Compare & graph', 'A comparer classifies each study\'s hypothesis as same / narrower / broader / shifted and each difference as measurement or meaning. A concept mapper links terms to shared concepts so that the graphs connect across papers.'],
]

function Metric({ label, value, hint }: { label: string; value: unknown; hint?: string }) {
  if (value == null) return null
  const v = typeof value === 'number' ? (value <= 1 && !Number.isInteger(value) ? `${(value * 100).toFixed(0)}%` : String(value)) : String(value)
  return <div className="metric"><div className="metric-v">{v}</div><div className="metric-l">{label}</div>{hint && <div className="muted small">{hint}</div>}</div>
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
const sumVals = (o: any) => (o ? Object.values(o as Record<string, number>).reduce((a, b) => a + (Number(b) || 0), 0) : undefined)
const frac = (n: unknown, d: unknown) => (typeof n === 'number' && typeof d === 'number' && d > 0 ? `${n}/${d}` : null)
// eslint-disable-next-line @typescript-eslint/no-explicit-any
const ratio = (o: any) => (o ? frac(o.matched, o.total) : null)

export function Method({ data }: { data: AppData }) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const ev = (data.evaluation ?? {}) as any
  return (
    <div className="stack">
      <section className="card">
        <h2>How the data in this app was produced</h2>
        <p className="muted">The LLMs propose; only evidence decides. Every value shown is backed by a quote that was found in the PDF, or it is flagged.</p>
        <ol className="steps">{STEPS.map(([t, d]) => <li key={t}><strong>{t}</strong><p>{d}</p></li>)}</ol>
      </section>
      <section className="card">
        <h2>Evaluation against the manual reference</h2>
        <p className="muted small">The manual reference is a hand-made H-O-C-E record per paper whose 32 quotes were verified against the PDFs. It is used only to evaluate the pipeline.</p>
        <div className="metrics">
          <Metric label="Retrieval recall (gold quotes in retrieved passages)" value={ev.retrieval_recall?.overall?.recall} />
          <Metric label="Quotes found verbatim in the PDF" value={frac((ev.quote_verification?.exact ?? 0) + (ev.quote_verification?.table_cells ?? 0), ev.quote_verification?.total)} hint={ev.quote_verification ? `${ev.quote_verification.fuzzy ?? 0} near-verbatim, ${ev.quote_verification.none ?? 0} not found` : undefined} />
          <Metric label="Fields equivalent to the manual reference" value={frac(ev.gold_agreement?.overall?.equivalent, sumVals(ev.gold_agreement?.overall))} hint={ev.gold_agreement?.overall ? `${ev.gold_agreement.overall.partial ?? 0} partly equivalent` : undefined} />
          <Metric label="Judge pass rate" value={ev.judge?.overall?.pass_rate} hint={ev.judge?.overall?.mean_score != null ? `mean score ${Number(ev.judge.overall.mean_score).toFixed(2)} / 5` : undefined} />
          <Metric label="Verdicts matching the expert sheet" value={ratio(ev.E_direction_exact_match?.vs_expert)} />
          <Metric label="Verdicts matching the manual reference" value={ratio(ev.E_direction_exact_match?.vs_gold)} />
        </div>
        {ev.flags_by_rule?.overall && (
          <p className="small"><strong>Flagged for human review:</strong> {Object.entries(ev.flags_by_rule.overall as Record<string, number>).map(([k, v]) => `${k.replace(/_/g, ' ')} ×${v}`).join(' · ') || 'none'}</p>
        )}
        <details><summary>Full evaluation data</summary><pre className="detail">{JSON.stringify(ev, null, 1)}</pre></details>
      </section>
      <section className="card">
        <h2>Copyright</h2>
        <p>Haase et al. 2023 is open access (CC BY 4.0): figure crops are shown and quotes link to the exact PDF page. Johnson et al. 2008 and Kang et al. 2007 are not open access: the app shows only short quotes with page, section and table/figure references, plus DOI links.</p>
      </section>
    </div>
  )
}
