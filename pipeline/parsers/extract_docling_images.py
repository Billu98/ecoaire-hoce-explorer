import csv
import json
import time
from pathlib import Path

import fitz

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "parsed" / "docling"
CSV_PATH = ROOT / "data" / "work" / "parser-timings.csv"
PAPERS = {
    "johnson2008": ROOT / "data" / "pdfs" / "johnson2008.pdf",
    "kang2007": ROOT / "data" / "pdfs" / "kang2007.pdf",
    "haase2023": ROOT / "data" / "pdfs" / "haase2023.pdf",
}

if CSV_PATH.exists():
    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        rows = list(csv.reader(f))
    header, timing_rows = rows[0], rows[1:]
else:
    header, timing_rows = ["tool", "version", "paper", "seconds", "status", "notes"], []

for paper, pdf_path in PAPERS.items():
    start = time.perf_counter()
    try:
        data_path = OUT / paper / f"{paper}.json"
        data = json.loads(data_path.read_text(encoding="utf-8"))
        pdf = fitz.open(pdf_path)
        image_count = 0
        for index, picture in enumerate(data.get("pictures", [])):
            provenance = picture.get("prov") or []
            if not provenance:
                continue
            item = provenance[0]
            page_no = item.get("page_no")
            bbox = item.get("bbox") or {}
            if page_no is None or not all(key in bbox for key in ("l", "t", "r", "b")):
                continue

            page = pdf[int(page_no) - 1]
            page_width, page_height = page.rect.width, page.rect.height
            if bbox.get("coord_origin") == "BOTTOMLEFT":
                left, top = bbox["l"], page_height - bbox["t"]
                right, bottom = bbox["r"], page_height - bbox["b"]
            else:
                left, top, right, bottom = bbox["l"], bbox["t"], bbox["r"], bbox["b"]
            crop = fitz.Rect(left, top, right, bottom) & page.rect
            if crop.is_empty or crop.is_infinite:
                continue
            pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=crop, alpha=False)
            pixmap.save(OUT / paper / f"picture-{index:03d}.png")
            image_count += 1
        pdf.close()
        elapsed = time.perf_counter() - start
        for row in timing_rows:
            if row[0] == "docling" and row[2] == paper:
                row[3] = f"{float(row[3]) + elapsed:.3f}"
                row[5] = f"{row[5]}; bbox_image_extraction={elapsed:.3f}s; images_saved={image_count}"
                break
        CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
        with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(header)
            writer.writerows(timing_rows)
        print(f"SUCCESS {paper} image_extraction={elapsed:.3f}s images_saved={image_count}", flush=True)
    except Exception as exc:
        print(f"FAILED {paper} image_extraction: {type(exc).__name__}: {exc}", flush=True)
