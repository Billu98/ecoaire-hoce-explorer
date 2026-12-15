from collections import Counter

from ecoaire.agents.cross_paper import _verified_record
from ecoaire.agents.router import page_mismatch, quote_not_found
from ecoaire.agents.verify import verify_quote
from ecoaire.chunk import (
    _block_body_text,
    _context_prompt,
    _sentences,
    build_chunks,
)
from ecoaire.config import model_config
from ecoaire.evaluate import _field_summary, _quote_verification_summary
from ecoaire.llm import _key
from ecoaire.schemas import Block, Document


def _block(block_id, kind, *, text="", text_layer="", table=None, **extra):
    return Block(
        block_id=block_id,
        doc_id="sample",
        type=kind,
        page_pdf=1,
        page_journal=None,
        page_label="PDF p.1",
        bbox=(10, 10, 100, 40),
        section_path=["Methods"],
        text=text,
        text_layer=text_layer,
        table=table,
        source={"parser": "test", "version": "1"},
        **extra,
    )


def _document(blocks):
    return Document(
        doc_id="sample",
        doi="",
        title="Sample",
        authors=[],
        year=None,
        venue=None,
        abstract="",
        sections=[],
        n_references=0,
        blocks=blocks,
    )


def _table_document(text_layer):
    return _document(
        [
            _block(
                "sample:p1:b001",
                "table",
                text="Marker table",
                text_layer=text_layer,
                table={"header": ["Estimate"], "rows": []},
            )
        ]
    )


def test_html_table_quote_matches_text_layer_cells_with_sign_variants():
    quote = (
        "<tr><td>0.29</td><td>+/− 0.09</td><td>(1.342)</td></tr>"
    )
    provenance, flags = verify_quote(
        quote,
        {
            "chunk_id": "sample:c1",
            "kind": "table",
            "block_ids": ["sample:p1:b001"],
            "pages_pdf": [1],
            "body": quote,
        },
        _table_document("0.29 ± 0.09 (1.342)"),
    )

    assert provenance["match"] == "table_cells"
    assert provenance["block_id"] == "sample:p1:b001"
    assert flags == []


def test_table_cells_must_appear_in_order_and_table_row_serializations_parse():
    text_layer = "0.29 ± 0.09 (1.342)"
    out_of_order = "<tr><td>(1.342)</td><td>0.29</td><td>± 0.09</td></tr>"
    provenance, flags = verify_quote(
        out_of_order,
        {
            "chunk_id": "sample:c1",
            "kind": "table",
            "block_ids": ["sample:p1:b001"],
            "pages_pdf": [1],
            "body": out_of_order,
        },
        _table_document(text_layer),
    )
    assert provenance["match"] == "none"
    assert "quote_not_found" in flags

    row = "Table 1. Estimates. | Row 0.29: Estimate=0.29 +/− 0.09; Statistic=(1.342)"
    provenance, flags = verify_quote(
        row,
        {
            "chunk_id": "sample:c2",
            "kind": "table_row",
            "block_ids": ["sample:p1:b001"],
            "pages_pdf": [1],
            "body": row,
        },
        _table_document(text_layer),
    )
    assert provenance["match"] == "table_cells"
    assert flags == []


def test_text_and_figure_chunk_bodies_prefer_cleaned_text_layer():
    figure = _block(
        "sample:p1:b001",
        "figure",
        label="Fig. 2",
        caption_block="sample:p1:b002",
    )
    caption = _block(
        "sample:p1:b002",
        "caption",
        text="Marker caption",
        text_layer="PDF **caption** # $ text.",
    )
    heading = _block(
        "sample:p1:b003",
        "heading",
        text="Marker heading",
        text_layer="PDF **heading** # $ text",
    )
    paragraph = _block(
        "sample:p1:b004",
        "paragraph",
        text="Marker says Fig. 2 result.",
        text_layer="PDF says Fig. 2 result.",
    )
    fallback = _block(
        "sample:p1:b005",
        "paragraph",
        text="Marker fallback.",
        text_layer="",
    )
    chunks = build_chunks(
        _document([figure, caption, heading, paragraph, fallback]), with_context=False
    )

    figure_body = next(chunk.body for chunk in chunks if chunk.kind == "figure")
    text_body = next(chunk.body for chunk in chunks if chunk.kind == "text")
    assert "PDF caption text." in figure_body
    assert "PDF says Fig. 2 result." in figure_body
    assert "Marker caption" not in figure_body
    assert "**" not in figure_body and "#" not in figure_body and "$" not in figure_body
    assert "PDF says Fig. 2 result." in text_body
    assert "PDF heading text" in text_body
    assert "Marker fallback." in text_body
    assert "Marker says" not in text_body


def test_sentence_splitter_protects_abbreviations_initials_and_decimals():
    text = (
        "Fig. 2, Figs. 3, Eq. 1, Eqs. 2, et al., e.g., i.e., ca., approx., "
        "vs., No., Ref., Refs., Suppl., P. T. J. Johnson, and 0.29 are cited. "
        "Next sentence."
    )
    assert _sentences(text) == [
        "Fig. 2, Figs. 3, Eq. 1, Eqs. 2, et al., e.g., i.e., ca., approx., "
        "vs., No., Ref., Refs., Suppl., P. T. J. Johnson, and 0.29 are cited.",
        "Next sentence.",
    ]


def test_figure_reference_captures_only_sentence_with_extended_data_label():
    figure = _block(
        "sample:p1:b001",
        "figure",
        label="Extended Data Fig. 5",
        caption_block="sample:p1:b002",
    )
    caption = _block(
        "sample:p1:b002",
        "caption",
        text="Marker caption",
        text_layer="PDF caption.",
    )
    paragraph = _block(
        "sample:p1:b003",
        "paragraph",
        text="Extended Data Fig. 5a shows X. Next sentence.",
        text_layer="Extended Data Fig. 5a shows X. Next sentence.",
    )
    chunks = build_chunks(
        _document([figure, caption, paragraph]), with_context=False
    )

    figure_body = next(chunk.body for chunk in chunks if chunk.kind == "figure")
    assert figure_body == (
        "Extended Data Fig. 5\n\nPDF caption.\n\nExtended Data Fig. 5a shows X."
    )


def test_table_cells_are_treated_as_verified_by_router_and_summaries():
    field = {
        "provenance": [
            {
                "match": "table_cells",
                "chunk_id": "sample:c1",
                "page_pdf": 1,
                "quote": "Estimate=0.29",
                "page_label": "PDF p.1",
            }
        ]
    }
    context = {"chunks_by_id": {"sample:c1": {"pages_pdf": [1]}}}
    assert not quote_not_found(field, context)
    assert not page_mismatch(field, context)
    assert not quote_not_found(
        {"provenance": [{"match": "derived"}]},
        context,
    )

    record = {
        "doc_id": "sample",
        "groups": {"O": {"fields": {"covariates": {**field, "value": "x"}}}},
    }
    assert (
        _field_summary(record)["O"]["quote_matches"]["table_cells"] == 1
    )
    verified = _verified_record(record)
    assert (
        verified["groups"]["O"]["covariates"]["quotes"][0]["quote"]
        == "Estimate=0.29"
    )
    assert _quote_verification_summary(
        Counter({"exact": 1, "table_cells": 2, "derived": 1, "none": 1})
    ) == {
        "exact": 1,
        "fuzzy": 0,
        "table_cells": 2,
        "derived": 1,
        "none": 1,
        "total": 5,
    }


def test_unchanged_context_inputs_keep_a_stable_offline_cache_key():
    body = _block_body_text({"text": "An unchanged chunk.", "text_layer": ""})
    prompt = _context_prompt("Document text", ["Methods"], body)
    context_model = model_config("context")
    first = _key(
        {
            "model": context_model.name,
            "effort": context_model.effort,
            "prompt": prompt,
        }
    )
    same_inputs_different_order = _key(
        {
            "prompt": prompt,
            "effort": context_model.effort,
            "model": context_model.name,
        }
    )
    assert first == same_inputs_different_order
