import json
import re
import shutil
from pathlib import Path
from typing import Any

from bs4 import BeautifulSoup

from .config import ROOT, load_papers, path_for
from .schemas import Document

MAX_EXPORT_BYTES = 15 * 1024 * 1024
_TABLE_MARKUP = re.compile(r"</?(?:table|tr|td|th)\b", re.IGNORECASE)


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


def _paper_metadata(paper: dict[str, Any]) -> dict[str, Any]:
    gold = _read_json(ROOT / "data" / "gold" / f"{paper['id']}.json")
    doi = paper.get("doi") or gold.get("doi")
    is_open = paper["id"] == "haase2023"
    return {
        "id": paper["id"],
        "citation": gold.get("citation", ""),
        "doi": doi,
        "url": f"https://doi.org/{doi}" if doi else None,
        "open_access": is_open,
        "license": "CC BY 4.0"
        if is_open
        else "© publisher, not redistributed",
        "expert_annotation": gold.get("expert_annotation"),
    }


def _plain_table_quote(doc_id: str, quote: str) -> str:
    if doc_id not in {"johnson2008", "kang2007"} or not _TABLE_MARKUP.search(quote):
        return quote
    table = BeautifulSoup(quote, "html.parser")
    cells = [
        cell.get_text(" ", strip=True)
        for cell in table.find_all(["td", "th"])
    ]
    return " | ".join(cells) if cells else table.get_text(" ", strip=True)


def export_data(doc_ids: list[str] | None = None) -> dict[str, Any]:
    papers = load_papers()["papers"]
    selected = [paper for paper in papers if doc_ids is None or paper["id"] in doc_ids]
    if len(selected) != len(doc_ids or selected):
        raise ValueError("Unknown document id in export request")
    output_dir = ROOT / "app" / "public" / "data"
    (output_dir / "records").mkdir(parents=True, exist_ok=True)
    (output_dir / "gold").mkdir(parents=True, exist_ok=True)
    figure_dir = output_dir / "figures"
    figure_dir.mkdir(parents=True, exist_ok=True)

    hypothesis = load_papers()["hypothesis"]
    _write_json(output_dir / "hypothesis.json", hypothesis)
    _write_json(
        output_dir / "papers.json",
        [_paper_metadata(paper) for paper in selected],
    )

    for paper in selected:
        doc_id = paper["id"]
        gold_source = ROOT / "data" / "gold" / f"{doc_id}.json"
        shutil.copyfile(gold_source, output_dir / "gold" / gold_source.name)
        document = Document.model_validate_json(
            path_for("work", "documents", f"{doc_id}.json").read_text(
                encoding="utf-8"
            )
        )
        block_map = {
            block.block_id: block.model_dump(mode="json") for block in document.blocks
        }
        exported_images = {}
        if doc_id == "haase2023":
            for block in document.blocks:
                if block.type != "figure" or not block.image:
                    continue
                source = ROOT / block.image
                if not source.exists():
                    continue
                filename = block.block_id.replace(":", "_") + source.suffix.lower()
                relative = f"figures/{filename}"
                shutil.copyfile(source, figure_dir / filename)
                exported_images[block.block_id] = relative

        record = _read_json(path_for("work", "records", f"{doc_id}.json"))
        groups = {}
        for group, group_data in record.get("groups", {}).items():
            fields = {}
            for field_name, field in group_data.get("fields", {}).items():
                provenance = []
                for source in field.get("provenance", []):
                    item = dict(source)
                    if isinstance(item.get("quote"), str):
                        item["quote"] = _plain_table_quote(
                            doc_id, item["quote"]
                        )
                    if doc_id == "haase2023":
                        block = block_map.get(item.get("block_id"))
                        figure_id = None
                        if block:
                            if block.get("type") == "figure":
                                figure_id = block["block_id"]
                            else:
                                for link in ("caption_of", "caption_block"):
                                    linked = block_map.get(block.get(link))
                                    if linked and linked.get("type") == "figure":
                                        figure_id = linked["block_id"]
                                        break
                        if figure_id in exported_images:
                            item["image"] = exported_images[figure_id]
                    provenance.append(item)
                fields[field_name] = {
                    "value": field.get("value"),
                    "status": field.get("status"),
                    "confidence": field.get("confidence"),
                    "note": field.get("note"),
                    "provenance": provenance,
                    "support": field.get("support"),
                    "judge": field.get("judge"),
                    "flags": field.get("flags", []),
                    "gold": field.get(
                        "gold", {"value": None, "agreement": None, "reason": None}
                    ),
                }
            groups[group] = {"fields": fields}
        _write_json(
            output_dir / "records" / f"{doc_id}.json",
            {
                "doc_id": doc_id,
                "groups": groups,
                "retrieval": record.get("retrieval", {}),
            },
        )

    for name in ("comparison", "concepts", "graphs", "eval"):
        source = path_for("work", f"{name}.json")
        shutil.copyfile(source, output_dir / f"{name}.json")
    total_bytes = sum(
        path.stat().st_size for path in output_dir.rglob("*") if path.is_file()
    )
    if total_bytes >= MAX_EXPORT_BYTES:
        raise ValueError(
            f"app/public/data is {total_bytes} bytes; must remain below 15 MB"
        )
    return {
        "path": "app/public/data/",
        "total_bytes": total_bytes,
        "figure_count": len(list(figure_dir.glob("*"))),
    }
