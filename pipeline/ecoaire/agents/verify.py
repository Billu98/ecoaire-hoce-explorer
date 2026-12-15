import json
import re
from typing import Any

from bs4 import BeautifulSoup
from rapidfuzz.fuzz import partial_ratio

from ..normalize import norm

_DERIVED = re.compile(r"<derived_description>(.*?)</derived_description>", re.DOTALL)
_HTML_TABLE = re.compile(r"<\s*(?:table|tr|td|th)\b", re.IGNORECASE)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def _as_dict(value: Any) -> dict[str, Any]:
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value


def _contains(quote: str, text: str) -> bool:
    normalized_quote = norm(quote).strip()
    return bool(normalized_quote and normalized_quote in norm(text))


def _table_cell_norm(text: str) -> str:
    normalized = norm(text)
    normalized = re.sub(r"\s*(?:\+\s*/\s*-|±)\s*", " plusminus ", normalized)
    return re.sub(r"\s+", " ", normalized).strip()


def _table_quote_cells(quote: str, chunk_kind: str | None) -> list[str]:
    if _HTML_TABLE.search(quote):
        soup = BeautifulSoup(quote, "html.parser")
        cells = [cell.get_text(" ", strip=True) for cell in soup.find_all(["td", "th"])]
        if cells:
            return cells

    if chunk_kind == "table_row":
        row_match = re.search(r"\|\s*Row\b(.*)$", quote, re.IGNORECASE | re.DOTALL)
        row = f"Row{row_match.group(1)}" if row_match else quote
        data_match = re.match(r"Row\s+.*?:\s*(.*)$", row, re.IGNORECASE | re.DOTALL)
        data = data_match.group(1) if data_match else row
        cells = []
        for part in data.split(";"):
            cell = part.split("=", 1)[-1].strip()
            if cell:
                cells.append(cell)
        return cells

    if chunk_kind == "table":
        text = BeautifulSoup(quote, "html.parser").get_text(" ", strip=True)
        return [text or quote]
    return []


def _cells_in_order(cells: list[str], text: str) -> bool:
    normalized_cells = [
        normalized
        for cell in cells
        if (normalized := _table_cell_norm(cell))
    ]
    if not normalized_cells:
        return False
    normalized_text = _table_cell_norm(text)
    cursor = 0
    for cell in normalized_cells:
        position = normalized_text.find(cell, cursor)
        if position < 0:
            return False
        cursor = position + len(cell)
    return True


def _page_label(block: dict[str, Any] | None, page_pdf: int | None) -> str | None:
    if block:
        return block.get("page_label")
    return f"PDF p.{page_pdf}" if page_pdf is not None else None


def _block_label(
    block: dict[str, Any] | None, blocks_by_id: dict[str, dict[str, Any]]
) -> str | None:
    if not block:
        return None
    if block.get("label"):
        return block["label"]
    for key in ("caption_of", "caption_block"):
        linked = blocks_by_id.get(block.get(key))
        if linked and linked.get("label"):
            return linked["label"]
    return None


def verify_quote(
    quote: str,
    chunk: dict[str, Any],
    document: Any,
    *,
    page_texts: dict[int, str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    chunk = _as_dict(chunk)
    document_blocks = (
        document.blocks if hasattr(document, "blocks") else document.get("blocks", [])
    )
    blocks = [_as_dict(block) for block in document_blocks]
    blocks_by_id = {block["block_id"]: block for block in blocks}
    chunk_blocks = [
        blocks_by_id[block_id]
        for block_id in chunk.get("block_ids", [])
        if block_id in blocks_by_id
    ]
    normalized_quote = norm(quote).strip()
    flags = []
    if not _contains(quote, chunk.get("body", "")):
        flags.append("quote_not_in_chunk")

    derived_texts = [
        match.group(1)
        for match in _DERIVED.finditer(chunk.get("body", ""))
    ]
    derived_texts.extend(
        block["derived_description"]
        for block in chunk_blocks
        if block.get("derived_description")
    )
    derived_block = next(
        (
            block
            for block in chunk_blocks
            if block.get("type") == "figure"
            and normalized_quote
            and normalized_quote
            in norm(block.get("derived_description", ""))
        ),
        None,
    )
    is_derived_quote = any(
        normalized_quote and normalized_quote in norm(text)
        for text in derived_texts
    )

    found_block = None
    found_page = None
    match_type = "none"
    if is_derived_quote and (
        derived_block is not None or chunk.get("kind") == "figure"
    ):
        found_block = derived_block or next(
            (block for block in chunk_blocks if block.get("type") == "figure"),
            None,
        )
        found_page = found_block.get("page_pdf") if found_block else None
        match_type = "derived"
        flags.append("derived_from_figure")
    if match_type == "none" and normalized_quote:
        cells = _table_quote_cells(quote, chunk.get("kind"))
        table_blocks = [
            block
            for block in chunk_blocks
            if block.get("type") == "table" or block.get("table") is not None
        ]
        for block in table_blocks:
            if cells and _cells_in_order(cells, block.get("text_layer", "")):
                found_block = block
                found_page = block.get("page_pdf")
                match_type = "table_cells"
                break
    if match_type == "none" and normalized_quote:
        for block in chunk_blocks:
            if _contains(quote, block.get("text_layer", "")):
                found_block = block
                found_page = block.get("page_pdf")
                match_type = "exact"
                break
        if match_type == "none":
            positions = {block["block_id"]: index for index, block in enumerate(blocks)}
            for left, right in zip(chunk_blocks, chunk_blocks[1:]):
                if (
                    left.get("page_pdf") == right.get("page_pdf")
                    and positions.get(right["block_id"], -2)
                    == positions.get(left["block_id"], -1) + 1
                    and _contains(
                        quote,
                        f"{left.get('text_layer', '')} {right.get('text_layer', '')}",
                    )
                ):
                    found_block = left
                    found_page = left.get("page_pdf")
                    match_type = "exact"
                    break

    page_texts = page_texts or {}
    chunk_pages = sorted(
        set(chunk.get("pages_pdf") or [block["page_pdf"] for block in chunk_blocks])
    )
    if match_type == "none" and normalized_quote:
        for page_pdf in chunk_pages:
            if _contains(quote, page_texts.get(page_pdf, "")):
                found_page = page_pdf
                candidates = [
                    block for block in chunk_blocks if block.get("page_pdf") == page_pdf
                ]
                found_block = max(
                    candidates,
                    key=lambda block: partial_ratio(
                        normalized_quote, norm(block.get("text_layer", ""))
                    ),
                    default=None,
                )
                match_type = "exact"
                break

    if match_type == "none" and normalized_quote:
        candidates = [
            (block, block.get("page_pdf"), block.get("text_layer", ""))
            for block in chunk_blocks
        ]
        candidates.extend(
            (None, page_pdf, page_texts.get(page_pdf, "")) for page_pdf in chunk_pages
        )
        best_block = None
        best_page = None
        best_score = 0
        for block, page_pdf, text in candidates:
            score = partial_ratio(normalized_quote, norm(text)) if text else 0
            if score > best_score:
                best_block, best_page, best_score = block, page_pdf, score
        if best_score >= 95:
            found_block = best_block
            found_page = best_page
            match_type = "fuzzy"

    if match_type == "none":
        flags.append("quote_not_found")
    provenance = {
        "quote": quote,
        "chunk_id": chunk.get("chunk_id"),
        "block_id": found_block.get("block_id") if found_block else None,
        "page_pdf": found_block.get("page_pdf", found_page) if found_block else found_page,
        "page_journal": found_block.get("page_journal") if found_block else None,
        "page_label": _page_label(
            found_block,
            found_block.get("page_pdf", found_page) if found_block else found_page,
        ),
        "section": " > ".join(found_block.get("section_path", []))
        if found_block
        else None,
        "label": _block_label(found_block, blocks_by_id),
        "bbox": list(found_block["bbox"]) if found_block and found_block.get("bbox") else None,
        "match": match_type,
    }
    return provenance, flags


def verify_field(
    value: Any,
    evidence: list[dict[str, Any]],
    chunks_by_id: dict[str, dict[str, Any]],
    document: Any,
    *,
    page_texts: dict[int, str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    provenance = []
    flags = []
    quotes = []
    for item in evidence:
        quote = str(item.get("quote", ""))
        quotes.append(quote)
        chunk_id = item.get("chunk_id")
        chunk = chunks_by_id.get(chunk_id, {"chunk_id": chunk_id})
        citation, quote_flags = verify_quote(
            quote, chunk, document, page_texts=page_texts
        )
        provenance.append(citation)
        flags.extend(quote_flags)

    numbers = set(_NUMBER.findall(json.dumps(value, ensure_ascii=False)))
    normalized_quotes = norm(" ".join(quotes))
    for number in numbers:
        if not re.search(rf"(?<!\d){re.escape(number)}(?!\d)", normalized_quotes):
            flags.append("number_not_in_quote")
            break
    return provenance, list(dict.fromkeys(flags))
