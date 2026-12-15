import json

from ..config import ROOT, load_papers, path_for
from ..llm import generate_vision_text
from ..schemas import Document
from .prompts import render_prompt


def analyze_figures(doc_ids: list[str] | None = None) -> dict[str, dict[str, int]]:
    ids = doc_ids or [paper["id"] for paper in load_papers()["papers"]]
    results: dict[str, dict[str, int]] = {}
    for doc_id in ids:
        document_path = path_for("work", "documents", f"{doc_id}.json")
        document = Document.model_validate_json(
            document_path.read_text(encoding="utf-8")
        )
        analyzed = 0
        skipped = 0
        for block in document.blocks:
            if block.type != "figure":
                continue
            if not block.image:
                skipped += 1
                continue
            caption = block.text
            if block.caption_block:
                caption_block = next(
                    (
                        candidate
                        for candidate in document.blocks
                        if candidate.block_id == block.caption_block
                    ),
                    None,
                )
                if caption_block:
                    caption = caption_block.text
            prompt = render_prompt(
                "figure_analyst",
                {
                    "caption": caption,
                    "image_path": block.image,
                },
            )
            block.derived_description = generate_vision_text(
                prompt,
                ROOT / block.image,
                role="figure",
            )
            block.derived = True
            if "derived" not in block.flags:
                block.flags.append("derived")
            analyzed += 1
        document_path.write_text(
            json.dumps(document.model_dump(mode="json"), indent=2, ensure_ascii=False)
            + "\n",
            encoding="utf-8",
        )
        results[doc_id] = {"analyzed": analyzed, "skipped": skipped}

    summary_path = path_for("work", "figure_analysis.json")
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return results
