# EcoAIRE H-O-C-E Explorer

**Live app: https://billu98.github.io/ecoaire-hoce-explorer/**

This is an interactive, fully client-side comparison of three freshwater studies that address the **Disturbance hypothesis** from [Hi Knowledge](https://hi-knowledge.org/):

> “The invasion success of non-native species is higher in highly disturbed than in relatively undisturbed ecosystems.”

For each study the app shows the **H**ypothesis, **O**perationalization, **C**ontext and **E**vidence (H-O-C-E), plus the cause → effect claims the study makes. Every value links back to the verbatim passage, page, section, figure or table it came from. The app then separates the three studies' disagreement into two kinds:
- **differences in measurement:** the same idea measured with a different ruler;
- **differences in meaning:** the papers are not testing the same claim.

Submitted for the TIB EcoAIRE screening task (Ref. 44/2026).

![H-O-C-E matrix](docs/screenshots/1-matrix.png)

## The three publications

| | Study | Disturbance measured as | Invasion success measured as | Verdict |
|---|---|---|---|---|
| 1 | Johnson PTJ, Olden JD, Vander Zanden MJ (2008). Dam invaders: impoundments facilitate biological invasions into freshwaters. *Frontiers in Ecology and the Environment* 6(7): 357–363. [doi:10.1890/070156](https://doi.org/10.1890/070156) | Impoundment vs natural lake (a habitat type) | Presence/absence of 5 invaders in 1,080 surveyed Wisconsin and Michigan water bodies | supports |
| 2 | Kang M, Ciborowski JJH, Johnson LB (2007). The influence of anthropogenic disturbance and environmental suitability on the distribution of the nonindigenous amphipod *Echinogammarus ischnus* at Laurentian Great Lakes coastal margins. *Journal of Great Lakes Research* 33(SI 3): 198–210. [doi:10.3394/0380-1330(2007)33[198:TIOADA]2.0.CO;2](https://doi.org/10.3394/0380-1330(2007)33[198:TIOADA]2.0.CO;2) | Six continuous anthropogenic stressor gradients (nutrients, agriculture, population, pollution) | Presence of *E. ischnus* at 97 Great Lakes coastal sites | contradicts |
| 3 | Haase P, Bowler DE, Baker NJ, et al. (2023). The recovery of European freshwater biodiversity has come to a halt. *Nature* 620: 582–588. [doi:10.1038/s41586-023-06400-1](https://doi.org/10.1038/s41586-023-06400-1) | % urban and cropland upstream, dams | Long-term trend in non-native richness and abundance across 1,816 river time series, 1968–2020 | supports (shifted hypothesis) |

**Why these three:** they come from the Hi Knowledge expert annotations for this hypothesis, filtered to freshwater. Johnson is annotated "supported" and Kang "questioned". Haase was published after the expert sheet; it replaces Schreiber et al. (2003), which was not accessible.

**Processed material:** the full text of each paper was processed, including figures, tables, captions and supplementary "Extended Data" figures for Haase. Kang's PDF is the authors' proof, so its three cover/instruction pages are skipped and its pages are mapped to journal pages 198–210. Reference lists are parsed but excluded from extraction.

**Copyright:** Johnson and Kang are paywalled. No PDFs are committed to this repository, and the app shows only short quotes, page/section labels and DOI links for them. Haase is CC BY 4.0, so the app also shows cropped figures from it.

## What the app shows

| Tab | What you can do |
|---|---|
| **H-O-C-E comparison** | A matrix of all fields for the three papers. Switch between the *pipeline output* and the hand-made *manual reference*. Click any cell to open its sources: verbatim quotes, page, section, figure/table label, the PDF check result (verbatim, table cells, fuzzy, from a figure description, or not found), the support check, the LLM-judge scores and any review flags. |
| **Measurement vs meaning** | How each paper's hypothesis relates to the canonical one (same / narrower / broader / shifted), and each difference classified as *measurement* or *meaning*, with the fields that justify it. |
| **Evidence** | One card per paper: the direction and strength of its evidence next to the manual reference and the Hi Knowledge expert verdict. |
| **Graphs** | Four linked graphs, each collapsed behind an arrow button labelled *“Expand to see this graph”*: hypothesis hierarchy, causal graph, knowledge graph and provenance graph (filterable by H, O, C, E or causal claims). Filter by paper, click a node to highlight its neighbourhood, zoom, fit or go full screen. |
| **Method & evaluation** | How the data were produced, and how the pipeline scores against the manual reference. |

![Source drawer with Haase Extended Data Fig. 5](docs/screenshots/2-source-drawer.png)
![Measurement vs meaning](docs/screenshots/3-measurement-vs-meaning.png)
![Evidence](docs/screenshots/4-evidence.png)
![Graphs, collapsed](docs/screenshots/5-graphs-collapsed.png)
![Causal graph](docs/screenshots/6-causal-graph.png)

## Main finding: measurement vs meaning

The three verdicts (supports, contradicts, supports) do not show that the evidence on the hypothesis is inconsistent. They mostly reflect **differences in meaning**:

- **Johnson (narrower):** "disturbance" is a habitat type (reservoirs), and reservoirs also have about 4× more boat landings. Disturbance and propagule pressure are therefore not fully separated.
- **Kang (narrower):** tests the canonical hypothesis explicitly, but against a rival "environmental suitability" hypothesis, with land-based stressors, a single amphipod, and a stronger prediction (the invader is *limited to* disturbed sites). Its presence followed habitat and *Dreissena* mussels, not stress.
- **Haase (shifted):** never states a disturbance–invasion hypothesis. Its evidence is a *faster temporal increase* in non-native richness where there is more upstream urban land, which is a different outcome from invasion likelihood. The pipeline therefore reports Haase's H fields as "not reported" rather than inventing a hypothesis.

Measurement differences are real but secondary: binary habitat type vs continuous gradients vs catchment land cover; presence/absence vs richness trends; chi-squared tests and logistic regression vs Bayesian trend meta-analysis.

## How the data were produced

The data in `app/public/data/` were produced by the pipeline in `pipeline/`. Its guiding rule is **the LLM may propose, only evidence decides**.

```text
PDF ──► parse ──► chunk ──► index ──► extract (per field) ──► verify ──► judge & route ──► compare ──► graphs ──► export ──► static app
```

1. **Parse.** Marker 2.2.1 handles layout, text and tables; MinerU 2.7.6 gives a second opinion on table cells; GROBID 0.8.2.1 handles metadata and sections; the PyMuPDF text layer supplies exact characters and page coordinates. These were chosen with a small benchmark on these three papers: Marker recovered 32/32 verified quotes and 7/8 table rows (`pipeline/benchmarks/`). A vision model (GPT-6.1 Terra) describes figures; its output is marked *derived* and never treated as a quote.
2. **Chunk.** Chunking is structure-aware: paragraphs within a section; whole tables plus single serialized rows; figures as caption + vision description + citing sentences; equations together with their defining sentence. Each chunk gets a short context header and keeps its page, section and bounding box.
3. **Index & retrieve.** Qdrant (local) with BM25 sparse vectors and `text-embedding-3-large` dense vectors, fused by reciprocal-rank fusion and reranked with `bge-reranker-base`. A planner rewrites each field's specification into sub-queries in the paper's own terms. The context from the parent section is added to each hit.
4. **Extract.** One generic extractor (GPT-6.3 Astra) handles every H-O-C-E group. It is driven by the field specifications in `pipeline/specs/fields.yaml` and strict JSON schemas, and has no paper-specific keywords. It must copy a verbatim quote and chunk id for every value, or answer `not_reported`.
5. **Verify (deterministic).** Every quote is searched in the PDF text layer: exact match, else ≥95% fuzzy, table quotes cell by cell in order. Numbers in a value must appear in its quotes. An LLM support check (GPT-6.2 Sol) then tests whether the quotes entail the value.
6. **Judge & route.** A different model from the extractor (GPT-6.2 Sol) grades each field 1–5 for faithfulness, relevance, completeness, precision and calibration. The rules in `pipeline/specs/review_rules.yaml` flag what a human expert should check, e.g. quote not found, partial support, judge failure, disagreement with the manual reference, causal overclaim, or a value read from a figure. Only flagged items need expert time.
7. **Compare & graph.** A comparer (GPT-6.3 Astra) classifies hypothesis relations and measurement/meaning differences, citing field ids. A concept mapper links each paper's terms to shared concepts so that the graphs connect across papers.

### Evaluation against the manual reference

The manual reference (`data/gold/`) is a hand-made H-O-C-E record per paper. Its 32 quotes were verified word for word against the PDFs. It is used only for evaluation.

| Metric | Result |
|---|---|
| Retrieval recall of reference passages (top 30) | 28/32 (88%) |
| Pipeline quotes found verbatim in the PDF (incl. table cells) | 188/198. Of the rest, 5 fuzzy, 3 from figure descriptions, 2 not found (flagged) |
| Field values equivalent to the reference | 28/54 (19 partial, 7 different) |
| LLM-judge pass rate | 47/57 (82%), mean 4.4/5 |
| Evidence direction vs Hi Knowledge expert verdict | 2/2 |
| Evidence direction vs manual reference | 3/3 |

The full run made 580 OpenAI API calls in total. All responses are cached, so re-running the pipeline is free.

**Limitations:**
- This is a three-paper study, so the metrics above are indicative only.
- Values flagged in the app have not yet been reviewed by an ecologist.
- Haase's quantitative driver effects exist only as plotted estimates, so they are reported as figure descriptions rather than numbers.

![Method and evaluation](docs/screenshots/7-method-evaluation.png)

## Repository layout

```text
app/                React 19 + Vite + TypeScript static app (Cytoscape graphs)
  public/data/      exported pipeline output the app reads (JSON + Haase figure crops)
pipeline/
  ecoaire/          ingestion, chunking, retrieval, agents, verification, evaluation, graphs, export
  specs/            field specifications, review rules, agent prompts
  scripts/          parse_pdfs.sh: runs Marker, MinerU and GROBID on the PDFs
  parsers/          per-parser scripts used for the benchmark
  benchmarks/       parser benchmark scorer and results
  tests/            pytest suite
data/gold/          manual reference H-O-C-E records
data/papers.yaml    papers, DOIs and page mapping
config.yaml         models, retrieval depth and limits
```

## Design decisions, cost and future work

### Decisions that shaped the results

- **Evidence-first design over coverage:** the extractor must copy a verbatim quote or answer `not_reported`. This trades recall for trustworthiness: several fields are deliberately empty rather than guessed, which lowers the agreement-with-reference numbers but means nothing in the app is fabricated. We consider this the right trade-off for scientific reasoning.
- **Parser benchmark before building:** four parsers (Docling, MinerU, Marker, GROBID) were benchmarked on the actual papers against hand-verified quotes and table rows before choosing (`pipeline/benchmarks/`). Marker + MinerU + GROBID were combined because no single parser was best at text, tables and metadata at once.
- **A different model family for judging:** the judge (GPT-6.2 Sol) is a different model from the extractor (GPT-6.3 Astra), so the judge does not share the extractor's blind spots.
- **Honest rendering of uncertainty:** inferred values, figure-derived values and all review flags are visible in the app rather than hidden. Haase's hypothesis is shown as "not reported" because the pipeline correctly found that the paper never states one.

### Cost constraints

The pipeline ran on a personal OpenAI budget of about **$5.43**. The full run needed 580 API calls. To fit the budget, reasoning effort was set to low/medium and the strongest available model (GPT-5.5 Pro at high effort) was dropped for judging. Even so, the main quality-critical roles kept the strongest models: extraction and cross-paper comparison used GPT-6.3 Astra. Because all responses are cached, re-running or extending the pipeline costs only the genuinely new calls.

### Future work, per pipeline level

| Level | Current state | Planned improvement |
|---|---|---|
| **Ingestion** | Marker/MinerU on CPU; figures described by a vision model | GPU-backed parsing for better table structure; digitize plots into numeric values (e.g. with a chart-parsing model) so Haase's effect sizes become real numbers; OCR fallback for scanned PDFs; extract supplementary materials automatically |
| **Chunking** | Structure-aware chunks with context headers | Adaptive chunk sizes per document type; cross-reference resolution (link every "Fig. 2" mention to the figure object) |
| **Retrieval** | BM25 + dense fusion + cross-encoder reranker, recall 88% | iterative retrieval with feedback from the verifier (re-search when a quote fails); larger embedding cache shared across papers; HyDE-style hypothetical-passage queries |
| **Extraction** | One pass per field, medium effort | higher reasoning effort; self-consistency across multiple samples; a second extractor model for agreement voting |
| **Verification** | deterministic text checks + LLM support check | vision-based verification of figure-derived values against the page image; numeric tolerance rules for table digitization |
| **Judging** | one judge, pass rate 82% | ensemble of judges from different model families; calibrate against expert-annotated fields as more papers are annotated |
| **Human review** | flags defined and routed, not yet expert-reviewed | close the loop: a review UI where an ecologist accepts/corrects flagged fields, feeding corrections back as gold data |
| **Scale** | 3 papers, 1 hypothesis | batch ingestion of the ~49k invasion-biology corpus; incremental indexing; cost-aware scheduling (cheap models first, strong models only where flagged) |

With a research budget rather than a personal one, the immediate wins would be high-effort extraction and judging, chart digitization, and expert review of the flagged fields.

## Reproduce

**App only** (uses the committed data):

```bash
cd app
npm ci
npm test
npm run dev        # or: npm run build && npm run preview
```

**Pipeline** (Python 3.10+, Docker for GROBID, an OpenAI API key, and the three PDFs, which you must obtain yourself because two are paywalled):

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r pipeline/requirements.txt
cp .env.example .env              # add OPENAI_API_KEY; .env is gitignored
# put the PDFs at data/pdfs/{johnson2008,kang2007,haase2023}.pdf
# install Marker, MinerU and GROBID as in pipeline/scripts/README.md, then:
bash pipeline/scripts/parse_pdfs.sh   # skips outputs that already exist
cd pipeline
python -m ecoaire run             # ingest → figures → chunk → index → extract → compare → graphs → evaluate → export
python -m ecoaire usage           # API calls and tokens by role
pytest -q
```

## AI disclosure

- **Architecture and design:** I designed the complete architecture myself: the multi-agent pipeline with an orchestrator, the choice of PDF parsers (Marker, MinerU, GROBID), structure-aware chunking, hybrid retrieval over Qdrant (BM25 + dense vectors, reranking), deterministic provenance verification, LLM-as-judge with human review of flagged items, and the graphs shown in the app. I selected the libraries, frameworks and models, and made all design decisions.
- **Development:** the implementation, code, documentation and analysis were produced with substantial help from an AI software agent (Devin, by Cognition AI) working under my direction. I chose the papers, reviewed the H-O-C-E records and the app, and made the final decisions.
- **Manual reference:** the hand-made records in `data/gold/` were drafted with AI assistance. Every quote was then checked word for word against the PDFs by a script and reviewed by me.
- **Pipeline:** OpenAI models are used as described above, for context headers, query planning, extraction, figure description, support checks, judging, comparison and concept mapping. Their outputs are never shown without a quote and a deterministic check, and anything uncertain is flagged in the app.
