# PDF parsing

The parsers used for the CPU benchmark were Marker PDF 2.2.1, MinerU 2.7.6, and GROBID 0.8.2.1-crf. The Marker metadata files record page statistics, not CLI settings; the benchmark timings note default settings, Markdown and JSON output, with image extraction enabled and `--use_llm` omitted. Marker accepts one `--output_format` per invocation, so the script runs it once for JSON and once for Markdown when those outputs are missing. MinerU uses its CPU pipeline backend with automatic parsing and formula/table recognition enabled. GROBID is the image that was present and used for the benchmark.

Install the parsers in separate environments:

```bash
python3 -m venv .venv-marker
. .venv-marker/bin/activate
pip install marker-pdf==2.2.1
deactivate

python3 -m venv .venv-mineru
. .venv-mineru/bin/activate
pip install "mineru[core]==2.7.6"
deactivate

docker pull lfoppiano/grobid:0.8.2.1-crf
```

The parser invocations use Marker defaults with `--output_format json` and `--output_format markdown` (no `--use_llm` and no image-extraction disable flag), MinerU `-b pipeline -m auto -d cpu -f true -t true`, and GROBID `processFulltextDocument` with `teiCoordinates=figure,table,formula`.

Install the pipeline dependencies so the script can read `data/papers.yaml` and `ecoaire run` is available:

```bash
python3 -m venv pipeline/.venv
source pipeline/.venv/bin/activate
pip install -r pipeline/requirements.txt
```

With the pipeline environment active, put both parser `bin` directories on `PATH`, then run from the repository root:

```bash
source pipeline/.venv/bin/activate
export PATH="$PWD/.venv-marker/bin:$PWD/.venv-mineru/bin:$PATH"
bash pipeline/scripts/parse_pdfs.sh
```

Use `bash pipeline/scripts/parse_pdfs.sh --doc haase2023` to select one paper. Existing Marker JSON/Markdown, GROBID TEI, and MinerU `content_list.json`/`middle.json` outputs are skipped. The MinerU JSON files are also placed at the per-paper root where `ecoaire.ingest._mineru_tables` reads them.

After parsing, from the repository root:

```bash
cd pipeline
python -m ecoaire run
```

`python -m ecoaire run` covers ingestion from parsed outputs, figure analysis, chunking, indexing, extraction, comparison, concept mapping, graphs, evaluation, and export to `app/public/data/`.

CPU parser timings from `pipeline/benchmarks/results/timings.csv` (seconds):

| Parser | Version | Johnson 2008 | Kang 2007 | Haase 2023 |
|---|---|---:|---:|---:|
| Marker | 2.2.1 | 22.993 | 25.018 | 48.393 |
| GROBID | 0.8.2.1-crf | 25.843 | 3.027 | 3.949 |
| MinerU | 2.7.6 | 503.389 | 634.369 | 302.011 |
