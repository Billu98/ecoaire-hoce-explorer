import json

import pytest

from ecoaire.config import ROOT, load_papers, path_for
from ecoaire.normalize import norm
from ecoaire.schemas import Document


def _quotes(value):
    if isinstance(value, dict):
        if isinstance(value.get("quote"), str):
            yield value
        for child in value.values():
            yield from _quotes(child)
    elif isinstance(value, list):
        for child in value:
            yield from _quotes(child)


def _quote_matches(document: Document, quote: str):
    blocks = document.blocks
    normalized_quote = norm(quote)
    for index, block in enumerate(blocks):
        if any(
            normalized_quote in norm(getattr(block, field))
            for field in ("text", "text_layer")
        ):
            yield [block]
        if index + 1 < len(blocks):
            next_block = blocks[index + 1]
            if any(
                normalized_quote in norm(
                    f"{getattr(block, left)} {getattr(next_block, right)}"
                )
                for left in ("text", "text_layer")
                for right in ("text", "text_layer")
            ):
                yield [block, next_block]


def test_gold_quote_coverage_by_paper():
    document_dir = path_for("work", "documents")
    if not document_dir.is_dir():
        pytest.skip("data/work/documents is missing")
    papers = load_papers()["papers"]
    missing = [
        paper["id"]
        for paper in papers
        if not (document_dir / f"{paper['id']}.json").exists()
    ]
    if missing:
        pytest.skip(f"Canonical documents missing: {', '.join(missing)}")

    reports = []
    failures = []
    for paper in papers:
        doc_id = paper["id"]
        document = Document.model_validate_json(
            (document_dir / f"{doc_id}.json").read_text(encoding="utf-8")
        )
        gold_path = ROOT / "data" / "gold" / f"{doc_id}.json"
        gold = json.loads(gold_path.read_text(encoding="utf-8"))
        records = list(_quotes(gold))
        document_texts = [
            norm("\n".join(getattr(block, field) for block in document.blocks))
            for field in ("text", "text_layer")
        ]
        found = 0
        on_page = 0
        for record in records:
            quote = record["quote"]
            matches = list(_quote_matches(document, quote))
            found_in_document = any(norm(quote) in text for text in document_texts)
            if found_in_document:
                found += 1
            else:
                failures.append(f"{doc_id}: quote not found in document text: {quote[:100]}")
            if not matches:
                failures.append(f"{doc_id}: no matching block or adjacent pair: {quote[:100]}")
            page_key = "page" if record.get("page") is not None else "pdf_page"
            target_page = record.get(page_key)
            if target_page is not None and any(
                any(
                    (
                        block.page_journal == target_page
                        if page_key == "page"
                        else block.page_pdf == target_page
                    )
                    for block in matching_blocks
                )
                for matching_blocks in matches
            ):
                on_page += 1
            else:
                failures.append(
                    f"{doc_id}: quote not found on expected {page_key} {target_page}: {quote[:100]}"
                )
        reports.append((doc_id, found, on_page, len(records)))

    print("paper       found/right-page/total")
    for doc_id, found, on_page, total in reports:
        print(f"{doc_id:12} {found}/{on_page}/{total}")
    assert not failures, "\n".join(failures)
