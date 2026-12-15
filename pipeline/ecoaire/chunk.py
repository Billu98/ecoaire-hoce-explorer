import json
import re

from .config import load_papers, path_for
from .ingest import _first_sentence, table_row_text
from .llm import generate_text
from .schemas import Chunk, Document

CONTEXT_INSTRUCTIONS = (
    "You write retrieval context for one chunk of a scientific paper. Write 1-2 sentences "
    "(max 60 words) that situate the chunk within the paper: name the paper (first author and year), "
    "the section, what the chunk is about, and how it relates to the paper's main question. Use only "
    "information present in the document and the chunk. Do not add findings, numbers or interpretations "
    "that the chunk does not state. Output only the sentences."
)
SKIPPED_TYPES = {"page_header", "page_footer", "reference"}
TEXT_TYPES = {"paragraph", "list"}
TEXT_CHUNK_TYPES = TEXT_TYPES | {"heading"}
FIGURE_LABEL = re.compile(
    r"\b(?:extended\s+data\s+)?(?:fig(?:ure)?\.?)\s+\d+[a-z]?\b",
    re.IGNORECASE,
)
_ABBREVIATION_PERIOD = re.compile(
    r"\b(?:figs?|eqs?|et\s+al|e\.g|i\.e|ca|approx|vs|no|refs?|suppl)\.",
    re.IGNORECASE,
)
_INITIAL_NAME = re.compile(
    r"(?<![A-Za-z])(?:[A-Z]\.\s+){2,}(?:[A-Z][a-z]+|[A-Z]{2,})\b"
)
_PROTECTED_PERIOD = "\ue000"


def serialize_table_row(
    grid: dict[str, list], row: list[str], caption: str
) -> str:
    return table_row_text(grid, row, caption)


def _block_body_text(block: dict) -> str:
    text_layer = block.get("text_layer") or ""
    if text_layer.strip():
        text = re.sub(r"\*\*|[#\$]", "", text_layer)
        text = re.sub(r"[^\S\n]+", " ", text)
        return text.strip()
    return (block.get("text") or "").strip()


def _token_estimate(text: str) -> int:
    return max(1, len(text) // 4)


def _sentences(text: str) -> list[str]:
    text = _ABBREVIATION_PERIOD.sub(
        lambda match: f"{match.group(0)[:-1]}{_PROTECTED_PERIOD}", text.strip()
    )
    text = _INITIAL_NAME.sub(
        lambda match: re.sub(
            r"([A-Z])\.",
            lambda initial: f"{initial.group(1)}{_PROTECTED_PERIOD}",
            match.group(0),
        ),
        text,
    )
    return [
        sentence.strip().replace(_PROTECTED_PERIOD, ".")
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“‘])", text)
        if sentence.strip()
    ]


def _split_large_block(text: str, limit: int = 400) -> list[str]:
    sentences = _sentences(text)
    if not sentences:
        return [text]
    parts: list[str] = []
    current: list[str] = []
    count = 0
    for sentence in sentences:
        estimate = _token_estimate(sentence)
        if current and count + estimate > limit:
            parts.append(" ".join(current))
            current = []
            count = 0
        current.append(sentence)
        count += estimate
    if current:
        parts.append(" ".join(current))
    return parts


def _caption_text(block: dict, block_by_id: dict[str, dict]) -> str:
    caption = block_by_id.get(block.get("caption_block"))
    return _block_body_text(caption) if caption else ""


def _figure_key(label: str) -> tuple[str, str] | None:
    match = re.search(
        r"(?:(extended\s+data)\s+)?fig(?:ure)?\.?\s+(\d+)[a-z]?",
        label,
        re.IGNORECASE,
    )
    if not match:
        return None
    return ("extended" if match.group(1) else "main", match.group(2))


def _page_values(blocks: list[dict]) -> tuple[list[int], list[int]]:
    return (
        sorted(
            {
                block["page_journal"]
                for block in blocks
                if block["page_journal"] is not None
            }
        ),
        sorted({block["page_pdf"] for block in blocks}),
    )


def _draft_chunks(document: Document) -> list[dict]:
    blocks = [block.model_dump(mode="json") for block in document.blocks]
    block_by_id = {block["block_id"]: block for block in blocks}
    body_blocks = [block for block in blocks if block["type"] not in SKIPPED_TYPES]
    drafts: list[dict] = []
    text_buffer: list[dict] = []
    text_buffer_tokens = 0

    def flush_text():
        nonlocal text_buffer, text_buffer_tokens
        if not text_buffer:
            return
        body = "\n\n".join(_block_body_text(block) for block in text_buffer)
        pages_journal, pages_pdf = _page_values(text_buffer)
        drafts.append(
            {
                "kind": "text",
                "block_ids": [block["block_id"] for block in text_buffer],
                "section_path": text_buffer[0]["section_path"],
                "pages_journal": pages_journal,
                "pages_pdf": pages_pdf,
                "body": body,
            }
        )
        text_buffer = []
        text_buffer_tokens = 0

    for index, block in enumerate(blocks):
        kind = block["type"]
        if kind in SKIPPED_TYPES:
            flush_text()
            continue
        if kind in TEXT_CHUNK_TYPES:
            text = _block_body_text(block)
            section_path = block["section_path"]
            estimate = _token_estimate(text)
            if text_buffer and text_buffer[0]["section_path"] != section_path:
                flush_text()
            if estimate > 600:
                flush_text()
                for part in _split_large_block(text):
                    drafts.append(
                        {
                            "kind": "text",
                            "block_ids": [block["block_id"]],
                            "section_path": section_path,
                            "pages_journal": (
                                [block["page_journal"]]
                                if block["page_journal"] is not None
                                else []
                            ),
                            "pages_pdf": [block["page_pdf"]],
                            "body": part,
                        }
                    )
                continue
            if text_buffer and text_buffer_tokens + estimate > 400:
                flush_text()
            text_buffer.append(block)
            text_buffer_tokens += estimate
            continue

        flush_text()
        if kind == "table":
            caption = _caption_text(block, block_by_id)
            body = "\n\n".join(part for part in (caption, block.get("html") or block["text"]) if part)
            used_blocks = [block]
            if block.get("caption_block") in block_by_id:
                used_blocks.append(block_by_id[block["caption_block"]])
            pages_journal, pages_pdf = _page_values(used_blocks)
            drafts.append(
                {
                    "kind": "table",
                    "block_ids": [item["block_id"] for item in used_blocks],
                    "section_path": block["section_path"],
                    "pages_journal": pages_journal,
                    "pages_pdf": pages_pdf,
                    "body": body,
                }
            )
            if block.get("table"):
                grid = block["table"]
                for row in grid.get("rows", []):
                    row_body = serialize_table_row(grid, row, caption)
                    drafts.append(
                        {
                            "kind": "table_row",
                            "block_ids": [item["block_id"] for item in used_blocks],
                            "section_path": block["section_path"],
                            "pages_journal": pages_journal,
                            "pages_pdf": pages_pdf,
                            "body": row_body,
                        }
                    )
        elif kind == "figure":
            caption = _caption_text(block, block_by_id) or _block_body_text(block)
            match = FIGURE_LABEL.search(caption)
            matched_label = match.group(0) if match else None
            label = block.get("label") or matched_label or ""
            related_sentences = []
            related_blocks = []
            if label:
                label_key = _figure_key(label)
                if label_key is None:
                    label_key = ("main", label)
                for candidate in body_blocks:
                    if candidate["type"] not in TEXT_TYPES:
                        continue
                    for sentence in _sentences(_block_body_text(candidate)):
                        sentence_label = FIGURE_LABEL.search(sentence)
                        if sentence_label and label_key == _figure_key(sentence_label.group(0)):
                            related_sentences.append(sentence)
                            if candidate not in related_blocks:
                                related_blocks.append(candidate)
                            if len(related_sentences) == 3:
                                break
                    if len(related_sentences) == 3:
                        break
            derived_description = block.get("derived_description")
            parts = [part for part in (label, caption) if part]
            if derived_description:
                parts.append(f"<derived_description>{derived_description}</derived_description>")
            body = "\n\n".join([*parts, *related_sentences])
            used_blocks = [block]
            if block.get("caption_block") in block_by_id:
                used_blocks.append(block_by_id[block["caption_block"]])
            used_blocks.extend(
                candidate
                for candidate in related_blocks
                if candidate["block_id"] not in {item["block_id"] for item in used_blocks}
            )
            pages_journal, pages_pdf = _page_values(used_blocks)
            drafts.append(
                {
                    "kind": "figure",
                    "block_ids": [item["block_id"] for item in used_blocks],
                    "section_path": block["section_path"],
                    "pages_journal": pages_journal,
                    "pages_pdf": pages_pdf,
                    "body": body,
                }
            )
        elif kind == "equation":
            preceding = (
                blocks[index - 1]
                if index > 0
                and blocks[index - 1]["type"] in TEXT_TYPES
                and blocks[index - 1]["section_path"] == block["section_path"]
                else None
            )
            equation = block.get("html") or block["text"]
            body = "\n\n".join(
                part
                for part in (
                    _block_body_text(preceding) if preceding else "",
                    equation,
                )
                if part
            )
            used_blocks = [preceding, block] if preceding else [block]
            pages_journal, pages_pdf = _page_values(used_blocks)
            drafts.append(
                {
                    "kind": "equation",
                    "block_ids": [item["block_id"] for item in used_blocks],
                    "section_path": block["section_path"],
                    "pages_journal": pages_journal,
                    "pages_pdf": pages_pdf,
                    "body": body,
                }
            )

    flush_text()
    return drafts


def _context_prompt(document_text: str, section_path: list[str], body: str) -> str:
    return (
        f"<document>\n{document_text}\n</document>\n"
        f"<section>{' > '.join(section_path)}</section>\n"
        f"<chunk>\n{body}\n</chunk>\n\n{CONTEXT_INSTRUCTIONS}"
    )


def build_chunks(document: Document, *, with_context: bool = True) -> list[Chunk]:
    document_text = "\n".join(
        block.text for block in document.blocks if block.type not in SKIPPED_TYPES
    )
    chunks = []
    for index, draft in enumerate(_draft_chunks(document), start=1):
        context = (
            generate_text(
                _context_prompt(document_text, draft["section_path"], draft["body"]),
                role="context",
            )
            if with_context
            else ""
        )
        chunks.append(
            Chunk(
                chunk_id=f"{document.doc_id}:c{index:04d}",
                doc_id=document.doc_id,
                kind=draft["kind"],
                block_ids=draft["block_ids"],
                section_path=draft["section_path"],
                pages_journal=draft["pages_journal"],
                pages_pdf=draft["pages_pdf"],
                body=draft["body"],
                context=context,
                text=f"{context}\n\n{draft['body']}" if context else draft["body"],
                parent_id=f"{document.doc_id}:{'/'.join(draft['section_path'])}",
            )
        )
    return chunks


def chunk_document(doc_id: str) -> list[Chunk]:
    input_path = path_for("work", "documents", f"{doc_id}.json")
    document = Document.model_validate_json(input_path.read_text(encoding="utf-8"))
    chunks = build_chunks(document)
    output = path_for("work", "chunks", f"{doc_id}.jsonl")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(
        "".join(chunk.model_dump_json() + "\n" for chunk in chunks),
        encoding="utf-8",
    )
    return chunks


def chunk_all() -> dict[str, list[Chunk]]:
    return {
        paper["id"]: chunk_document(paper["id"])
        for paper in load_papers()["papers"]
    }
