import csv
import importlib.metadata
import os
import shutil
import subprocess
import time
import traceback
from pathlib import Path

os.environ["CUDA_VISIBLE_DEVICES"] = ""

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "parsed" / "marker"
CSV_PATH = ROOT / "data" / "work" / "marker-timings.csv"
PAPERS = {
    "johnson2008": ROOT / "data" / "pdfs" / "johnson2008.pdf",
    "kang2007": ROOT / "data" / "pdfs" / "kang2007.pdf",
    "haase2023": ROOT / "data" / "pdfs" / "haase2023.pdf",
}
VERSION = importlib.metadata.version("marker-pdf")
MARKER = shutil.which("marker_single") or str(ROOT / "pipeline" / ".venv" / "bin" / "marker_single")
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".svg"}


def write_timing(paper, seconds, status, notes):
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    exists = CSV_PATH.exists()
    with CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not exists:
            writer.writerow(["tool", "version", "paper", "seconds", "status", "notes"])
        writer.writerow(["marker", VERSION, paper, f"{seconds:.3f}", status, notes])


for paper, pdf in PAPERS.items():
    target = OUT / paper
    start = time.perf_counter()
    try:
        for output_format in ("markdown", "json"):
            result = subprocess.run(
                [
                    str(MARKER),
                    str(pdf),
                    "--output_dir",
                    str(target),
                    "--output_format",
                    output_format,
                ],
                capture_output=True,
                text=True,
                check=False,
                env=os.environ.copy(),
            )
            if result.returncode != 0:
                note = (result.stderr or result.stdout or f"marker exit {result.returncode}").strip()
                raise RuntimeError(note[-1000:])

        result_dir = target / pdf.stem
        markdown = result_dir / f"{pdf.stem}.md"
        json_file = result_dir / f"{pdf.stem}.json"
        if not markdown.exists() or not json_file.exists():
            raise RuntimeError(
                f"Missing expected outputs: markdown={markdown.exists()}, json={json_file.exists()}"
            )
        shutil.copy2(markdown, OUT / f"{paper}.md")
        shutil.copy2(json_file, target / f"{paper}.json")
        meta = result_dir / f"{pdf.stem}_meta.json"
        if meta.exists():
            shutil.copy2(meta, target / f"{paper}_meta.json")
        image_count = 0
        for image in result_dir.iterdir():
            if image.is_file() and image.suffix.lower() in IMAGE_SUFFIXES:
                shutil.copy2(image, target / image.name)
                image_count += 1
        seconds = time.perf_counter() - start
        notes = (
            "default settings; output_format=markdown,json; --use_llm omitted; "
            f"images_saved={image_count}"
        )
        write_timing(paper, seconds, "success", notes)
        print(f"SUCCESS {paper} {seconds:.3f}s {notes}", flush=True)
    except Exception as exc:
        seconds = time.perf_counter() - start
        write_timing(paper, seconds, "failed", f"{type(exc).__name__}: {exc}")
        traceback.print_exc()
        print(f"FAILED {paper} {seconds:.3f}s: {type(exc).__name__}: {exc}", flush=True)
