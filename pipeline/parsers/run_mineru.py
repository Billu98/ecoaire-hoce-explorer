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
OUT = ROOT / "data" / "parsed" / "mineru"
CSV_PATH = ROOT / "data" / "work" / "mineru-timings.csv"
PAPERS = {
    "johnson2008": ROOT / "data" / "pdfs" / "johnson2008.pdf",
    "kang2007": ROOT / "data" / "pdfs" / "kang2007.pdf",
    "haase2023": ROOT / "data" / "pdfs" / "haase2023.pdf",
}
VERSION = importlib.metadata.version("mineru")


def write_timing(paper, seconds, status, notes):
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    exists = CSV_PATH.exists()
    with CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not exists:
            writer.writerow(["tool", "version", "paper", "seconds", "status", "notes"])
        writer.writerow(["mineru", VERSION, paper, f"{seconds:.3f}", status, notes])


for paper, pdf in PAPERS.items():
    target = OUT / paper
    start = time.perf_counter()
    try:
        result = subprocess.run(
            [
                shutil.which("mineru") or str(ROOT / "pipeline" / ".venv" / "bin" / "mineru"),
                "-p",
                str(pdf),
                "-o",
                str(target),
                "-b",
                "pipeline",
                "-d",
                "cpu",
                "-m",
                "auto",
                "-l",
                "en",
            ],
            capture_output=True,
            text=True,
            check=False,
            env=os.environ.copy(),
        )
        seconds = time.perf_counter() - start
        if result.returncode != 0:
            note = (result.stderr or result.stdout or f"mineru exit {result.returncode}").strip()
            write_timing(paper, seconds, "failed", note[-1000:])
            print(f"FAILED {paper} {seconds:.3f}s: {note[-1000:]}", flush=True)
            continue

        markdowns = list(target.rglob("*.md"))
        content_lists = list(target.rglob("*content_list.json"))
        middle_files = list(target.rglob("*middle.json"))
        if not markdowns or not content_lists or not middle_files:
            raise RuntimeError(
                f"Missing expected outputs: markdown={len(markdowns)}, "
                f"content_list={len(content_lists)}, middle={len(middle_files)}"
            )
        shutil.copy2(markdowns[0], OUT / f"{paper}.md")
        shutil.copy2(content_lists[0], target / "content_list.json")
        shutil.copy2(middle_files[0], target / "middle.json")
        notes = "backend=pipeline; device=cpu; method=auto; formulas/tables enabled"
        write_timing(paper, seconds, "success", notes)
        print(f"SUCCESS {paper} {seconds:.3f}s {notes}", flush=True)
    except Exception as exc:
        seconds = time.perf_counter() - start
        write_timing(paper, seconds, "failed", f"{type(exc).__name__}: {exc}")
        traceback.print_exc()
        print(f"FAILED {paper} {seconds:.3f}s: {type(exc).__name__}: {exc}", flush=True)
