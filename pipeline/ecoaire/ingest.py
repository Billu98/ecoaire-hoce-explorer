import csv
import json
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pymupdf
from bs4 import BeautifulSoup

from .config import ROOT, load_papers, paper_config, path_for
from .schemas import Block, Document

TEI = {"tei": "http://www.tei-c.org/ns/1.0"}
BLOCK_TYPES = {
    "Caption": "caption",
    "Equation": "equation",
    "Figure": "figure",
    "Footnote": "footnote",
    "ListGroup": "list",
    "ListItem": "list",
    "PageFooter": "page_footer",
    "PageHeader": "page_header",
    "Picture": "figure",
    "Reference": "reference",
    "Table": "table",
}
CAPTION_PATTERN = re.compile(
    r"^\s*(?:(Extended\s+Data)\s+)?(Fig\.?|Figure|Table)\s*(\d+)(?=[|.:]|\s)",
    re.IGNORECASE,
)


def parse_html_table(table_html: str | None) -> list[list[str]]:
    if not table_html:
        return []
    soup = BeautifulSoup(table_html, "lxml")
    rows: list[list[str]] = []
    spans: dict[int, tuple[str, int]] = {}
    for tr in soup.find_all("tr"):
        cells = list(tr.find_all(["th", "td"], recursive=False))
        row: list[str] = []
        col = 0
        cell_index = 0
        while cell_index < len(cells) or any(position >= col for position in spans):
            if col in spans:
                value, remaining = spans[col]
                row.append(value)
                if remaining <= 1:
                    del spans[col]
                else:
                    spans[col] = (value, remaining - 1)
                col += 1
                continue
            if cell_index >= len(cells):
                row.append("")
                col += 1
                continue
            cell = cells[cell_index]
            cell_index += 1
            value = cell.get_text(" ", strip=True)
            colspan = max(1, int(cell.get("colspan", 1)))
            rowspan = max(1, int(cell.get("rowspan", 1)))
            for offset in range(colspan):
                row.append(value if offset == 0 else "")
                if rowspan > 1:
                    spans[col + offset] = ("", rowspan - 1)
            col += colspan
        rows.append(row)
    width = max((len(row) for row in rows), default=0)
    return [row + [""] * (width - len(row)) for row in rows]


def table_grid(table_html: str | None) -> dict[str, list[Any]] | None:
    rows = parse_html_table(table_html)
    if not rows:
        return None
    return {"header": rows[0], "rows": rows[1:]}


def table_row_text(grid: dict[str, list[Any]], row: list[str], caption: str) -> str:
    first_cell = row[0].strip() if row else ""
    cells = [
        f"{header}={cell}"
        for header, cell in zip(grid.get("header", []), row)
        if cell.strip()
    ]
    prefix = f"{_first_sentence(caption)} | Row {first_cell}"
    return f"{prefix}: {'; '.join(cells)}" if cells else prefix


def _first_sentence(text: str) -> str:
    text = text.strip()
    label = re.match(
        r"(?i)^(?:(?:extended\s+data\s+)?(?:table|fig(?:ure)?\.?)\s+[A-Za-z]?\d+[a-z]?\.?)\s*",
        text,
    )
    prefix_length = label.end() if label else 0
    match = re.search(r"[.!?](?:\s|$)", text[prefix_length:])
    return (
        text[: prefix_length + match.end()].strip()
        if match
        else text.strip()
    )


def make_block_id(doc_id: str, page_pdf: int, order: int) -> str:
    return f"{doc_id}:p{page_pdf}:b{order:03d}"


def journal_page(
    page_pdf: int,
    pdf_page_offset: int,
    journal_pdf_pages: list[int] | None = None,
) -> int | None:
    if journal_pdf_pages and not journal_pdf_pages[0] <= page_pdf <= journal_pdf_pages[1]:
        return None
    return page_pdf + pdf_page_offset


def page_label(page_pdf: int, page_journal: int | None) -> str:
    return str(page_journal) if page_journal is not None else f"PDF p.{page_pdf}"


def parse_caption_label(text: str) -> tuple[str, str] | None:
    match = CAPTION_PATTERN.match(text)
    if not match:
        return None
    extended, kind, number = match.groups()
    if kind.casefold().startswith("table"):
        return "table", f"Table {number}"
    prefix = "Extended Data " if extended else ""
    return "figure", f"{prefix}Fig. {number}"


def _text(value: str | None) -> str:
    return BeautifulSoup(value or "", "html.parser").get_text(" ", strip=True)


def _walk(node: dict[str, Any]):
    yield node
    for child in node.get("children") or []:
        yield from _walk(child)


def _node_text(node: dict[str, Any]) -> str:
    text = _text(node.get("html"))
    if text:
        return text
    value = node.get("text")
    return str(value).strip() if value else ""


def _marker_version(doc_id: str) -> str:
    timings = Path(__file__).resolve().parents[1] / "benchmarks" / "results" / "timings.csv"
    if timings.exists():
        with timings.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                if row.get("tool") == "marker" and row.get("paper") == doc_id:
                    return row.get("version") or "unknown"
    return "unknown"


def _tei_metadata(path: Path) -> dict[str, Any]:
    root = ET.parse(path).getroot()
    bibl = root.find(".//tei:sourceDesc/tei:biblStruct", TEI)
    analytic = bibl.find("tei:analytic", TEI) if bibl is not None else None
    monogr = bibl.find("tei:monogr", TEI) if bibl is not None else None

    titles = []
    for candidate in (
        analytic.find("tei:title", TEI) if analytic is not None else None,
        root.find(".//tei:titleStmt/tei:title", TEI),
    ):
        if candidate is not None and " ".join("".join(candidate.itertext()).split()):
            titles.append(" ".join("".join(candidate.itertext()).split()))

    authors = []
    if analytic is not None:
        for author in analytic.findall("tei:author", TEI):
            name = author.find("tei:persName", TEI)
            if name is not None:
                parts = [
                    " ".join(name.findtext(f"tei:{tag}", default="", namespaces=TEI).split())
                    for tag in ("forename", "surname")
                ]
                joined = " ".join(part for part in parts if part)
                if joined:
                    authors.append(joined)

    dates = []
    if monogr is not None:
        dates.extend(monogr.findall(".//tei:date", TEI))
    dates.extend(root.findall(".//tei:publicationStmt/tei:date", TEI))
    year = None
    for date in dates:
        candidate = date.get("when") or "".join(date.itertext())
        match = re.search(r"\b(?:19|20)\d{2}\b", candidate)
        if match:
            year = int(match.group(0))
            break

    venue_element = monogr.find("tei:title", TEI) if monogr is not None else None
    venue = " ".join("".join(venue_element.itertext()).split()) if venue_element is not None else ""
    doi = next(
        (
            " ".join("".join(element.itertext()).split())
            for element in root.findall(".//tei:idno", TEI)
            if element.get("type", "").casefold() == "doi"
        ),
        "",
    )
    abstract = root.find(".//tei:profileDesc/tei:abstract", TEI)
    abstract_text = " ".join("".join(abstract.itertext()).split()) if abstract is not None else ""
    sections = [
        " ".join("".join(head.itertext()).split())
        for head in root.findall(".//tei:text/tei:body//tei:head", TEI)
        if " ".join("".join(head.itertext()).split())
    ]
    references = root.findall(".//tei:listBibl/tei:biblStruct", TEI)
    if not references:
        references = root.findall(".//tei:listBibl/tei:bibl", TEI)
    return {
        "titles": titles,
        "authors": authors,
        "year": year,
        "venue": venue or None,
        "doi": doi,
        "abstract": abstract_text,
        "sections": sections,
        "n_references": len(references),
    }


def _middle_table_grid(table: dict[str, Any]) -> dict[str, list[Any]] | None:
    for block in table.get("blocks", []):
        for line in block.get("lines", []):
            for span in line.get("spans", []):
                if span.get("html"):
                    grid = table_grid(span["html"])
                    if grid:
                        return grid
    return None


def _grid_similarity(left: dict[str, list[Any]] | None, right: dict[str, list[Any]] | None) -> float:
    if not left or not right:
        return 0.0
    left_cells = {norm for row in [left["header"], *left["rows"]] for value in row if (norm := re.sub(r"\s+", " ", str(value).casefold()).strip())}
    right_cells = {norm for row in [right["header"], *right["rows"]] for value in row if (norm := re.sub(r"\s+", " ", str(value).casefold()).strip())}
    union = left_cells | right_cells
    return len(left_cells & right_cells) / len(union) if union else 0.0


def _mineru_tables(doc_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    root = path_for("parsed", "mineru", doc_id)
    content_path = root / "content_list.json"
    middle_path = root / "middle.json"
    if not content_path.exists() or not middle_path.exists():
        return [], []
    content = json.loads(content_path.read_text(encoding="utf-8"))
    middle = json.loads(middle_path.read_text(encoding="utf-8"))
    pages = middle.get("pdf_info", [])
    diagnostics = []
    tables = []
    for item in content:
        if item.get("type") != "table":
            continue
        page_idx = int(item.get("page_idx", -1))
        if page_idx < 0 or page_idx >= len(pages):
            continue
        page = pages[page_idx]
        page_width, page_height = page.get("page_size", [0, 0])
        grid = table_grid(item.get("table_body"))
        candidates = [
            candidate
            for candidate in page.get("para_blocks", [])
            if candidate.get("type") == "table" and candidate.get("bbox")
        ]
        if not candidates:
            candidates = [
                candidate
                for candidate in page.get("preproc_blocks", [])
                if candidate.get("type") == "table" and candidate.get("bbox")
            ]
        matched = max(
            candidates,
            key=lambda candidate: _grid_similarity(grid, _middle_table_grid(candidate)),
            default=None,
        )
        bbox = matched.get("bbox") if matched else None
        if bbox is None:
            raw_bbox = item.get("bbox")
            if raw_bbox and raw_bbox[2] <= page_width + 2 and raw_bbox[3] <= page_height + 2:
                bbox = raw_bbox
        if bbox is None:
            continue
        pdf_bbox = tuple(float(value) for value in bbox)
        tables.append(
            {
                "page_pdf": page_idx + 1,
                "bbox": pdf_bbox,
                "grid": grid,
                "caption": (
                    " ".join(item.get("table_caption") or [])
                    if isinstance(item.get("table_caption"), list)
                    else str(item.get("table_caption") or "")
                ),
            }
        )
        if item.get("bbox"):
            raw_bbox = item["bbox"]
            content_width = max(float(raw_bbox[2]) - float(raw_bbox[0]), 0.0)
            content_height = max(float(raw_bbox[3]) - float(raw_bbox[1]), 0.0)
            pdf_width = max(pdf_bbox[2] - pdf_bbox[0], 0.0)
            pdf_height = max(pdf_bbox[3] - pdf_bbox[1], 0.0)
            diagnostics.append(
                {
                    "page_idx": page_idx,
                    "page_idx_base": 0,
                    "page_size_pdf_points": [page_width, page_height],
                    "content_list_bbox": raw_bbox,
                    "pdf_points_bbox": list(pdf_bbox),
                    "coordinate_source": "middle.json table bbox" if matched else "content_list bbox",
                    "content_to_pdf_scale": [
                        pdf_width / content_width if content_width else None,
                        pdf_height / content_height if content_height else None,
                    ],
                }
            )
    return tables, diagnostics


def _iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    left = max(a[0], b[0])
    top = max(a[1], b[1])
    right = min(a[2], b[2])
    bottom = min(a[3], b[3])
    intersection = max(0.0, right - left) * max(0.0, bottom - top)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - intersection
    return intersection / union if union else 0.0


def _vertical_gap(
    caption: tuple[float, float, float, float],
    item: tuple[float, float, float, float],
) -> float:
    return max(caption[1] - item[3], item[1] - caption[3], 0.0)


def _link_captions(raw_blocks: list[dict[str, Any]]) -> None:
    for caption in raw_blocks:
        if caption["kind"] != "caption" or not caption.get("label"):
            continue
        parsed = parse_caption_label(caption["text"])
        if not parsed:
            continue
        caption_kind, label = parsed
        caption["label"] = label
        objects = [
            item
            for item in raw_blocks
            if item["page_pdf"] == caption["page_pdf"]
            and item["kind"] in {"table", "figure"}
            and item is not caption
        ]
        if not objects:
            continue
        expected_kind = "table" if caption_kind == "table" else "figure"
        preferred_type = [item for item in objects if item["kind"] == expected_kind]
        if caption_kind == "figure":
            preferred_direction = [
                item for item in objects if item["bbox"][3] <= caption["bbox"][1]
            ]
        else:
            preferred_direction = [
                item for item in objects if item["bbox"][1] >= caption["bbox"][3]
            ]
        preferred_both = [
            item for item in preferred_direction if item["kind"] == expected_kind
        ]
        candidates = preferred_both or preferred_direction or preferred_type or objects
        target = min(candidates, key=lambda item: _vertical_gap(caption["bbox"], item["bbox"]))
        caption["caption_of_ref"] = target
        target["caption_ref"] = caption
        target["label"] = label
        if caption_kind == "figure" and target["kind"] == "table":
            target["kind"] = "figure"
            target["html"] = None
            target["grid"] = None


def _add_pdf_caption_fallbacks(
    raw_blocks: list[dict[str, Any]],
    page: pymupdf.Page,
    page_pdf: int,
) -> None:
    existing_labels = {
        parsed[1]
        for item in raw_blocks
        if item["page_pdf"] == page_pdf and item["kind"] == "caption"
        if (parsed := parse_caption_label(item["text"]))
    }
    additions = []
    for block in page.get_text("blocks"):
        if len(block) > 6 and block[6] != 0:
            continue
        text = " ".join(str(block[4]).split())
        parsed = parse_caption_label(text)
        if not parsed or parsed[1] in existing_labels:
            continue
        existing_labels.add(parsed[1])
        additions.append(
            {
                "node": None,
                "kind": "caption",
                "label": parsed[1],
                "text": text,
                "html": None,
                "grid": None,
                "bbox": tuple(float(value) for value in block[:4]),
                "page_pdf": page_pdf,
                "section_path": [],
                "source": {
                    "parser": "pymupdf",
                    "version": pymupdf.VersionBind,
                    "text_layer_fallback": True,
                },
            }
        )

    for addition in additions:
        insertion_index = next(
            (
                index
                for index, item in enumerate(raw_blocks)
                if item["page_pdf"] == page_pdf
                and item["bbox"][1] > addition["bbox"][1]
            ),
            len(raw_blocks),
        )
        raw_blocks.insert(insertion_index, addition)


def _overlap_ratio(candidate: pymupdf.Rect, excluded: pymupdf.Rect) -> float:
    intersection = candidate & excluded
    if intersection.is_empty or candidate.is_empty:
        return 0.0
    return (intersection.width * intersection.height) / (
        candidate.width * candidate.height
    )


def _synthetic_figure_bbox(
    page: pymupdf.Page,
    caption: dict[str, Any],
    page_blocks: list[dict[str, Any]],
) -> tuple[float, float, float, float]:
    exclusions = [
        pymupdf.Rect(item["bbox"])
        for item in page_blocks
        if item is caption or item["kind"] in {"page_header", "page_footer"}
    ]
    candidates = []
    for drawing in page.get_drawings():
        if drawing.get("rect"):
            candidates.append(pymupdf.Rect(drawing["rect"]))
    for image in page.get_image_info():
        if image.get("bbox"):
            candidates.append(pymupdf.Rect(image["bbox"]))

    regions = []
    for candidate in candidates:
        candidate &= page.rect
        area = candidate.width * candidate.height
        if candidate.is_empty or area <= 0:
            continue
        if any(_overlap_ratio(candidate, excluded) >= 0.5 for excluded in exclusions):
            continue
        regions.append(candidate)
    if regions:
        union = regions[0]
        for region in regions[1:]:
            union |= region
        return tuple(float(value) for value in union)

    margin = 36.0
    left = min(page.rect.x0 + margin, page.rect.x1 - 1)
    right = max(page.rect.x1 - margin, left + 1)
    top = min(page.rect.y0 + margin, page.rect.y1 - 1)
    bottom = min(max(caption["bbox"][1], top + 1), page.rect.y1)
    return (left, top, right, bottom)


def _add_synthetic_figures(
    raw_blocks: list[dict[str, Any]],
    pdf: pymupdf.Document,
    doc_id: str,
) -> None:
    page_counts: dict[int, int] = {}
    for item in raw_blocks:
        page_counts[item["page_pdf"]] = page_counts.get(item["page_pdf"], 0) + 1

    for caption in list(raw_blocks):
        if caption["kind"] != "caption" or not caption.get("label"):
            continue
        parsed = parse_caption_label(caption["text"])
        if not parsed or parsed[0] != "figure" or caption.get("caption_of_ref"):
            continue
        page_pdf = caption["page_pdf"]
        page = pdf[page_pdf - 1]
        bbox = _synthetic_figure_bbox(
            page,
            caption,
            [item for item in raw_blocks if item["page_pdf"] == page_pdf],
        )
        page_counts[page_pdf] += 1
        figure = {
            "node": None,
            "kind": "figure",
            "label": caption["label"],
            "text": "",
            "html": None,
            "grid": None,
            "bbox": bbox,
            "page_pdf": page_pdf,
            "section_path": caption["section_path"],
            "block_id": make_block_id(doc_id, page_pdf, page_counts[page_pdf]),
            "flags": ["figure_region_heuristic"],
            "source": {
                "parser": "pymupdf",
                "version": pymupdf.VersionBind,
                "synthetic": True,
            },
        }
        figure["caption_ref"] = caption
        caption["caption_of_ref"] = figure
        raw_blocks.append(figure)


def _numbers(value: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", value.replace("\u2212", "-").replace("\u2013", "-"))


def _tables_disagree(primary: dict[str, list[Any]], alternative: dict[str, list[Any]]) -> bool:
    primary_rows = [primary["header"], *primary["rows"]]
    alternative_rows = [alternative["header"], *alternative["rows"]]
    if len(primary_rows) != len(alternative_rows):
        return True
    if any(len(left) != len(right) for left, right in zip(primary_rows, alternative_rows)):
        return True
    return any(
        _numbers(str(left_cell)) != _numbers(str(right_cell))
        for left, right in zip(primary_rows, alternative_rows)
        for left_cell, right_cell in zip(left, right)
    )


def _block_kind(node: dict[str, Any], section_path: list[str]) -> str | None:
    marker_type = node.get("block_type", "")
    if marker_type == "SectionHeader":
        return "heading"
    if marker_type == "Text":
        if any("reference" in section.casefold() or "bibliography" in section.casefold() for section in section_path):
            return "reference"
        return "paragraph"
    if marker_type in BLOCK_TYPES:
        kind = BLOCK_TYPES[marker_type]
        if kind == "list" and any("reference" in section.casefold() for section in section_path):
            return "reference"
        return kind
    if "reference" in marker_type.casefold() or "bibliography" in marker_type.casefold():
        return "reference"
    return None


def _credible_title(title: str) -> bool:
    normalized = re.sub(r"\W+", " ", title.casefold()).strip()
    generic = {
        "abstract",
        "check for updates",
        "conclusion",
        "conclusions",
        "discussion",
        "introduction",
        "journal of great lakes research",
        "method",
        "methods",
        "references",
        "reprint price matrix",
        "results",
    }
    return bool(
        normalized
        and normalized not in generic
        and "reprint price matrix" not in normalized
    )


def _marker_authors(raw_blocks: list[dict], title: str) -> list[str]:
    title_index = next(
        (
            index
            for index, item in enumerate(raw_blocks)
            if item["kind"] == "heading" and item["text"].casefold() == title.casefold()
        ),
        None,
    )
    if title_index is None:
        return []
    title_page = raw_blocks[title_index]["page_pdf"]
    for item in raw_blocks[title_index + 1 :]:
        if item["page_pdf"] != title_page:
            break
        if item["kind"] != "paragraph" or len(item["text"]) > 300:
            continue
        names = re.split(r"\s*,\s*(?:and\s+)?|\s+and\s+", item["text"])
        cleaned = [
            re.sub(r"[\d*†‡]+", "", name).strip(" ,;")
            for name in names
        ]
        cleaned = [name for name in cleaned if len(name.split()) >= 2]
        if len(cleaned) >= 2:
            return cleaned
    return []


def ingest_document(doc_id: str) -> Document:
    paper = paper_config(doc_id)
    marker_path = path_for("parsed", "marker", doc_id, f"{doc_id}.json")
    tei_path = path_for("parsed", "grobid", doc_id, f"{doc_id}.tei.xml")
    pdf_path = ROOT / paper["pdf"]
    marker = json.loads(marker_path.read_text(encoding="utf-8"))
    metadata = _tei_metadata(tei_path)
    pdf = pymupdf.open(pdf_path)

    pages = marker.get("children", [])
    id_to_node = {
        node["id"]: node
        for page in pages
        for node in _walk(page)
        if node.get("id")
    }
    headings = {
        node["id"]: _node_text(node)
        for node in id_to_node.values()
        if node.get("block_type") == "SectionHeader" and _node_text(node)
    }
    raw_blocks = []
    geometry_checks = []
    for page_index, page_node in enumerate(pages):
        page_pdf = page_index + 1
        if page_pdf in paper.get("skip_pdf_pages", []):
            continue
        page = pdf[page_index]
        marker_bbox = page_node.get("bbox") or [0.0, 0.0, page.rect.width, page.rect.height]
        marker_width = max(float(marker_bbox[2]) - float(marker_bbox[0]), 1.0)
        marker_height = max(float(marker_bbox[3]) - float(marker_bbox[1]), 1.0)
        scale_x = page.rect.width / marker_width
        scale_y = page.rect.height / marker_height
        geometry_checks.append(
            {
                "page_pdf": page_pdf,
                "marker_page_bbox": marker_bbox,
                "pymupdf_page_rect": [page.rect.x0, page.rect.y0, page.rect.x1, page.rect.y1],
                "scale_to_pdf_points": [scale_x, scale_y],
            }
        )
        for node in page_node.get("children") or []:
            for item in _walk(node):
                marker_type = item.get("block_type", "")
                if marker_type in {"TableGroup", "FigureGroup"} or marker_type == "Page":
                    continue
                section_hierarchy = item.get("section_hierarchy") or {}
                section_path = [
                    headings[value]
                    for _, value in sorted(section_hierarchy.items(), key=lambda pair: int(pair[0]))
                    if value in headings
                ]
                text = _node_text(item)
                if marker_type == "SectionHeader" and text and not section_path:
                    section_path = [text]
                kind = _block_kind(item, section_path)
                caption_info = parse_caption_label(text)
                label = None
                if caption_info:
                    _, label = caption_info
                    if kind == "paragraph":
                        kind = "caption"
                if kind is None or not text:
                    continue
                raw_bbox = item.get("bbox") or marker_bbox
                bbox = (
                    (float(raw_bbox[0]) - float(marker_bbox[0])) * scale_x + page.rect.x0,
                    (float(raw_bbox[1]) - float(marker_bbox[1])) * scale_y + page.rect.y0,
                    (float(raw_bbox[2]) - float(marker_bbox[0])) * scale_x + page.rect.x0,
                    (float(raw_bbox[3]) - float(marker_bbox[1])) * scale_y + page.rect.y0,
                )
                raw_blocks.append(
                    {
                        "node": item,
                        "kind": kind,
                        "label": label,
                        "text": text,
                        "html": item.get("html") if kind in {"table", "equation"} else None,
                        "grid": table_grid(item.get("html")) if kind == "table" else None,
                        "bbox": bbox,
                        "page_pdf": page_pdf,
                        "section_path": section_path,
                    }
                )
        _add_pdf_caption_fallbacks(raw_blocks, page, page_pdf)

    paper_title = next((title for title in metadata["titles"] if _credible_title(title)), "")
    if not paper_title:
        paper_title = next(
            (
                item["text"]
                for item in raw_blocks
                if item["kind"] == "heading" and _credible_title(item["text"])
            ),
            next((title for title in metadata["titles"] if title), doc_id),
        )
    title_block = next(
        (
            item
            for item in raw_blocks
            if item["kind"] == "heading" and item["text"].casefold() == paper_title.casefold()
        ),
        None,
    )
    authors = metadata["authors"] or _marker_authors(raw_blocks, paper_title)

    current_section: list[str] = []
    for item in raw_blocks:
        if item["kind"] == "heading":
            if item is title_block:
                item["kind"] = "title"
            else:
                current_section = item["section_path"] or [item["text"]]
        if not item["section_path"]:
            item["section_path"] = current_section.copy()

    page_block_counts: dict[int, int] = {}
    for item in raw_blocks:
        page_block_counts[item["page_pdf"]] = page_block_counts.get(item["page_pdf"], 0) + 1
        item["block_id"] = make_block_id(
            doc_id, item["page_pdf"], page_block_counts[item["page_pdf"]]
        )
    _link_captions(raw_blocks)
    _add_synthetic_figures(raw_blocks, pdf, doc_id)

    marker_tables = [item for item in raw_blocks if item["kind"] == "table" and item["grid"]]
    mineru_tables, mineru_checks = _mineru_tables(doc_id)
    for item in marker_tables:
        candidates = [table for table in mineru_tables if table["page_pdf"] == item["page_pdf"]]
        if not candidates:
            continue
        match = max(candidates, key=lambda table: _iou(item["bbox"], table["bbox"]))
        alternative = match["grid"]
        if alternative and item["grid"] and _tables_disagree(item["grid"], alternative):
            item["flags"] = ["parsers_disagree_on_cells"]
            item["alternatives"] = {"mineru_table": alternative}

    doc_dir = path_for("work", "figures")
    doc_dir.mkdir(parents=True, exist_ok=True)
    marker_version = _marker_version(doc_id)
    blocks: list[Block] = []
    for item in raw_blocks:
        page_pdf = item["page_pdf"]
        page = pdf[page_pdf - 1]
        block_id = item["block_id"]
        image = None
        if item["kind"] in {"figure", "table"}:
            crop = pymupdf.Rect(item["bbox"]) & page.rect
            if not crop.is_empty and not crop.is_infinite:
                image_path = doc_dir / f"{block_id}.png"
                page.get_pixmap(matrix=pymupdf.Matrix(2, 2), clip=crop, alpha=False).save(image_path)
                image = str(image_path.relative_to(ROOT))
        html = item["html"]
        grid = item["grid"]
        blocks.append(
            Block(
                block_id=block_id,
                doc_id=doc_id,
                type=item["kind"],
                page_pdf=page_pdf,
                page_journal=journal_page(
                    page_pdf,
                    int(paper.get("pdf_page_offset", 0)),
                    paper.get("journal_pdf_pages"),
                ),
                page_label=page_label(
                    page_pdf,
                    journal_page(
                        page_pdf,
                        int(paper.get("pdf_page_offset", 0)),
                        paper.get("journal_pdf_pages"),
                    ),
                ),
                bbox=item["bbox"],
                section_path=item["section_path"],
                text=item["text"],
                text_layer=page.get_text(clip=pymupdf.Rect(item["bbox"])),
                html=html,
                table=(
                    {"header": grid["header"], "rows": grid["rows"]}
                    if grid
                    else None
                ),
                caption_block=(
                    item["caption_ref"]["block_id"] if item.get("caption_ref") else None
                ),
                caption_of=(
                    item["caption_of_ref"]["block_id"] if item.get("caption_of_ref") else None
                ),
                label=item.get("label"),
                image=image,
                source=item.get(
                    "source", {"parser": "marker", "version": marker_version}
                ),
                flags=item.get("flags", []),
                alternatives=item.get("alternatives", {}),
            )
        )

    abstract = metadata["abstract"]
    if not abstract:
        abstract_blocks = []
        in_abstract = False
        for item in raw_blocks:
            if item["kind"] == "heading" and item["text"].casefold() == "abstract":
                in_abstract = True
                continue
            if in_abstract and item["kind"] == "heading":
                break
            if in_abstract and item["kind"] in {"paragraph", "list"}:
                abstract_blocks.append(item["text"])
        abstract = " ".join(abstract_blocks)

    pdf.close()
    diagnostics_path = path_for("work", "coordinate_checks.json")
    diagnostics_path.parent.mkdir(parents=True, exist_ok=True)
    diagnostics = {}
    if diagnostics_path.exists():
        diagnostics = json.loads(diagnostics_path.read_text(encoding="utf-8"))
    diagnostics[doc_id] = {
        "marker_page_coordinate_checks": geometry_checks,
        "mineru_content_list_checks": mineru_checks,
    }
    diagnostics_path.write_text(json.dumps(diagnostics, indent=2), encoding="utf-8")

    document = Document(
        doc_id=doc_id,
        doi=metadata["doi"] or paper["doi"],
        title=paper_title,
        authors=authors,
        year=metadata["year"],
        venue=metadata["venue"],
        abstract=abstract,
        sections=metadata["sections"]
        or [item["text"] for item in raw_blocks if item["kind"] == "heading"],
        n_references=metadata["n_references"],
        blocks=blocks,
    )
    output = path_for("work", "documents", f"{doc_id}.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(document.model_dump_json(indent=2), encoding="utf-8")
    return document


def ingest_all() -> list[Document]:
    return [ingest_document(paper["id"]) for paper in load_papers()["papers"]]
