import csv
import shutil
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "parsed" / "grobid"
CSV_PATH = ROOT / "data" / "work" / "grobid-timings.csv"
PAPERS = {
    "johnson2008": ROOT / "data" / "pdfs" / "johnson2008.pdf",
    "kang2007": ROOT / "data" / "pdfs" / "kang2007.pdf",
    "haase2023": ROOT / "data" / "pdfs" / "haase2023.pdf",
}
VERSION = "0.8.2.1-crf"
URL = "http://127.0.0.1:8070/api/processFulltextDocument"


def write_timing(paper, seconds, status, notes):
    CSV_PATH.parent.mkdir(parents=True, exist_ok=True)
    exists = CSV_PATH.exists()
    with CSV_PATH.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        if not exists:
            writer.writerow(["tool", "version", "paper", "seconds", "status", "notes"])
        writer.writerow(["grobid", VERSION, paper, f"{seconds:.3f}", status, notes])


for paper, pdf in PAPERS.items():
    output = OUT / f"{paper}.tei.xml"
    paper_output = OUT / paper / f"{paper}.tei.xml"
    output.parent.mkdir(parents=True, exist_ok=True)
    paper_output.parent.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    command = [
        "curl",
        "--fail",
        "--silent",
        "--show-error",
        "--max-time",
        "1200",
        "-F",
        f"input=@{pdf}",
        "-F",
        "teiCoordinates=figure",
        "-F",
        "teiCoordinates=table",
        "-F",
        "teiCoordinates=formula",
        "-o",
        str(output),
        URL,
    ]
    try:
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        seconds = time.perf_counter() - start
        if result.returncode == 0 and output.exists() and output.stat().st_size:
            shutil.copy2(output, paper_output)
            write_timing(
                paper,
                seconds,
                "success",
                "teiCoordinates=figure,table,formula; processFulltextDocument returns TEI only, no separate image files",
            )
            print(f"SUCCESS {paper} {seconds:.3f}s", flush=True)
        else:
            note = (result.stderr or result.stdout or f"curl exit {result.returncode}").strip()
            write_timing(paper, seconds, "failed", note[:1000])
            print(f"FAILED {paper} {seconds:.3f}s: {note}", flush=True)
    except Exception as exc:
        seconds = time.perf_counter() - start
        write_timing(paper, seconds, "failed", f"{type(exc).__name__}: {exc}")
        print(f"FAILED {paper} {seconds:.3f}s: {type(exc).__name__}: {exc}", flush=True)
