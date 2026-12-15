from typing import Literal

from pydantic import BaseModel, Field


class Block(BaseModel):
    block_id: str
    doc_id: str
    type: Literal[
        "title",
        "heading",
        "paragraph",
        "list",
        "table",
        "figure",
        "equation",
        "caption",
        "footnote",
        "page_header",
        "page_footer",
        "reference",
    ]
    page_pdf: int
    page_journal: int | None
    page_label: str
    bbox: tuple[float, float, float, float]
    section_path: list[str]
    text: str
    text_layer: str
    html: str | None = None
    table: dict | None = None
    caption_block: str | None = None
    caption_of: str | None = None
    label: str | None = None
    image: str | None = None
    derived_description: str | None = None
    derived: bool = False
    source: dict
    flags: list[str] = Field(default_factory=list)
    alternatives: dict = Field(default_factory=dict)


class Document(BaseModel):
    doc_id: str
    doi: str
    title: str
    authors: list[str]
    year: int | None
    venue: str | None
    abstract: str
    sections: list[str]
    n_references: int
    blocks: list[Block]


class Chunk(BaseModel):
    chunk_id: str
    doc_id: str
    kind: Literal["text", "table", "table_row", "figure", "equation"]
    block_ids: list[str]
    section_path: list[str]
    pages_journal: list[int]
    pages_pdf: list[int]
    body: str
    context: str
    text: str
    parent_id: str | None = None
