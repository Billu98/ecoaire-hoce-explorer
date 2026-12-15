import csv
import json
import os
import time
import traceback
from pathlib import Path

os.environ["CUDA_VISIBLE_DEVICES"] = ""
os.environ["DOCLING_DEVICE"] = "cpu"

from docling.datamodel.base_models import InputFormat
from docling.datamodel.accelerator_options import AcceleratorDevice
from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.backend.pypdfium2_backend import PyPdfiumDocumentBackend
import docling

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "parsed" / "docling"
PAPERS = {
    "johnson2008": ROOT / "data" / "pdfs" / "johnson2008.pdf",
    "kang2007": ROOT / "data" / "pdfs" / "kang2007.pdf",
    "haase2023": ROOT / "data" / "pdfs" / "haase2023.pdf",
}
paper_filter = os.environ.get("DOCLING_PAPER")
if paper_filter:
    PAPERS = {paper: path for paper, path in PAPERS.items() if paper == paper_filter}
CSV_PATH = ROOT / "data" / "work" / "parser-timings.csv"


def write_timing(paper, seconds, status, notes):
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    if CSV_PATH.exists():
        with CSV_PATH.open(newline="", encoding="utf-8") as f:
            rows = list(csv.reader(f))
    if not rows:
        rows.append(["tool", "version", "paper", "seconds", "status", "notes"])
    rows = [row for row in rows if len(row) < 3 or row[:3] != ["docling", getattr(docling, "__version__", "unknown"), paper]]
    rows.append(["docling", getattr(docling, "__version__", "unknown"), paper, f"{seconds:.3f}", status, notes])
    with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerows(rows)


options = PdfPipelineOptions()
options.accelerator_options.device = AcceleratorDevice.CPU
options.generate_picture_images = True
options.do_table_structure = True
options.table_structure_options.mode = TableFormerMode.ACCURATE
options.do_ocr = False
for feature in ("do_formula_enrichment", "do_picture_classification", "do_picture_description"):
    if hasattr(options, feature):
        enabled = (
            os.environ.get("DOCLING_PICTURE_DESCRIPTION", "true").lower() not in {"0", "false", "no"}
            if feature == "do_picture_description"
            else True
        )
        setattr(options, feature, enabled)

converter = DocumentConverter(
    format_options={
        InputFormat.PDF: PdfFormatOption(
            pipeline_options=options,
            backend=PyPdfiumDocumentBackend,
        )
    }
)

for paper, pdf in PAPERS.items():
    target = OUT / paper
    target.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    try:
        result = converter.convert(str(pdf))
        doc = result.document
        (OUT / f"{paper}.md").write_text(doc.export_to_markdown(), encoding="utf-8")
        with (target / f"{paper}.json").open("w", encoding="utf-8") as f:
            json.dump(doc.export_to_dict(), f, ensure_ascii=False, indent=2)
        image_count = 0
        for index, picture in enumerate(getattr(doc, "pictures", [])):
            image = picture.get_image(doc)
            if image is not None:
                image.save(target / f"picture-{index:03d}.png")
                image_count += 1
        seconds = time.perf_counter() - start
        notes = (
            f"table_structure=accurate; OCR=off; "
            f"formula_enrichment={getattr(options, 'do_formula_enrichment', False)}; "
            f"picture_classification={getattr(options, 'do_picture_classification', False)}; "
            f"picture_description={getattr(options, 'do_picture_description', False)}; "
            f"images_saved={image_count}"
        )
        write_timing(paper, seconds, "success", notes)
        print(f"SUCCESS {paper} {seconds:.3f}s {notes}", flush=True)
    except Exception as exc:
        seconds = time.perf_counter() - start
        write_timing(paper, seconds, "failed", f"{type(exc).__name__}: {exc}")
        traceback.print_exc()
        print(f"FAILED {paper} {seconds:.3f}s: {type(exc).__name__}: {exc}", flush=True)
