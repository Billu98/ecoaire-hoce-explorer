import copy
import json
import re
from typing import Any

import yaml

from ..config import ROOT, load_config, load_papers, path_for
from ..llm import generate_structured
from ..retrieve import hybrid_search
from ..schemas import Chunk, Document
from .prompts import load_prompt, render_prompt
from .router import load_review_rules, route_flags
from .strict_schema import planner_schema, strict_extractor_schema
from .verify import verify_field

FIELDS_PATH = ROOT / "pipeline" / "specs" / "fields.yaml"
RECORD_DIR = path_for("work", "records")
GROUPS = ("H", "O", "C", "E", "causal")


def load_field_specs() -> dict[str, Any]:
    lines = []
    for line in FIELDS_PATH.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^(\s*type:\s*)(.*?)\s*$", line)
        if match:
            line = f"{match.group(1)}{json.dumps(match.group(2))}"
        lines.append(line)
    return yaml.safe_load("\n".join(lines))


def _hypothesis() -> tuple[str, str]:
    hypothesis = load_papers()["hypothesis"]
    return hypothesis["statement"], hypothesis["label"]


def _substitute(value: Any, values: dict[str, str]) -> Any:
    if isinstance(value, str):
        for key, replacement in values.items():
            value = value.replace("{" + key + "}", replacement)
        return value
    if isinstance(value, list):
        return [_substitute(item, values) for item in value]
    if isinstance(value, dict):
        return {key: _substitute(item, values) for key, item in value.items()}
    return value


def _group_spec(group: str) -> dict[str, Any]:
    raw = load_field_specs()["groups"][group]
    hypothesis, label = _hypothesis()
    return _substitute(
        copy.deepcopy(raw),
        {"hypothesis": hypothesis, "hypothesis_label": label},
    )


def _group_yaml(group_spec: dict[str, Any]) -> str:
    return yaml.safe_dump(group_spec, sort_keys=False, allow_unicode=True)


def _document(doc_id: str) -> Document:
    path = path_for("work", "documents", f"{doc_id}.json")
    return Document.model_validate_json(path.read_text(encoding="utf-8"))


def _chunks(doc_id: str) -> dict[str, dict[str, Any]]:
    path = path_for("work", "chunks", f"{doc_id}.jsonl")
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            chunk = Chunk.model_validate_json(line).model_dump(mode="json")
            result[chunk["chunk_id"]] = chunk
    return result


def _gold(doc_id: str) -> dict[str, Any]:
    path = ROOT / "data" / "gold" / f"{doc_id}.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _gold_group(gold: dict[str, Any], group: str) -> dict[str, Any]:
    if group == "causal":
        return {"causal_claims": gold.get("causal_claims")} if "causal_claims" in gold else {}
    return gold.get(group, {})


def _citation(doc_id: str, document: Document, gold: dict[str, Any]) -> str:
    if gold.get("citation"):
        return str(gold["citation"])
    authors = ", ".join(document.authors)
    return " ".join(part for part in (authors, str(document.year or ""), document.title) if part)


def _page_labels(chunk: dict[str, Any], blocks_by_id: dict[str, dict[str, Any]]) -> list[str]:
    labels = {
        blocks_by_id[block_id]["page_label"]
        for block_id in chunk.get("block_ids", [])
        if block_id in blocks_by_id
    }
    if labels:
        return sorted(labels, key=lambda value: (not value.isdigit(), int(value) if value.isdigit() else value))
    return [f"PDF p.{page}" for page in chunk.get("pages_pdf", [])]


def _support_page_label(labels: list[str]) -> str:
    return ", ".join(
        f"{label.removeprefix('PDF p.')} (PDF)"
        if label.startswith("PDF p.")
        else label
        for label in labels
    )


def _chunk_for_prompt(
    chunk: dict[str, Any], blocks_by_id: dict[str, dict[str, Any]]
) -> dict[str, Any]:
    page = ", ".join(_page_labels(chunk, blocks_by_id))
    return {
        **chunk,
        "section": " > ".join(chunk.get("section_path", [])),
        "page": page,
        "page_journal": page,
    }


def _bounded_field_hits(
    hits: list[dict[str, Any]],
    chunk_map: dict[str, dict[str, Any]],
    *,
    limit: int = 16,
) -> list[dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    for hit in hits:
        current = by_id.get(hit["chunk_id"])
        if current is None or hit["rerank_score"] > current["rerank_score"]:
            by_id[hit["chunk_id"]] = hit

    tables_by_blocks = {
        tuple(chunk.get("block_ids", [])): chunk
        for chunk in chunk_map.values()
        if chunk.get("kind") == "table"
    }
    row_parents: dict[str, str] = {}
    for hit in list(by_id.values()):
        if hit.get("kind") != "table_row":
            continue
        parent = tables_by_blocks.get(tuple(hit.get("block_ids", [])))
        if not parent:
            continue
        parent_hit = {
            "chunk_id": parent["chunk_id"],
            "kind": "table",
            "block_ids": parent.get("block_ids", []),
            "pages_journal": parent.get("pages_journal", []),
            "pages_pdf": parent.get("pages_pdf", []),
            "section_path": parent.get("section_path", []),
            "body": parent["body"],
            "rrf_score": hit.get("rrf_score", 0.0),
            "rerank_score": hit["rerank_score"],
        }
        existing = by_id.get(parent_hit["chunk_id"])
        if existing is None or parent_hit["rerank_score"] > existing["rerank_score"]:
            by_id[parent_hit["chunk_id"]] = parent_hit
        row_parents[hit["chunk_id"]] = parent_hit["chunk_id"]

    ranked = sorted(
        (hit for hit in by_id.values() if hit["chunk_id"] not in row_parents.values()),
        key=lambda hit: (-float(hit.get("rerank_score", 0.0)), hit["chunk_id"]),
    )
    selected: dict[str, dict[str, Any]] = {}
    for hit in ranked:
        parent_id = row_parents.get(hit["chunk_id"])
        bundle = [hit]
        if parent_id and parent_id not in selected:
            bundle.append(by_id[parent_id])
        new_ids = [item["chunk_id"] for item in bundle if item["chunk_id"] not in selected]
        if len(selected) + len(new_ids) > limit:
            continue
        for item in bundle:
            selected[item["chunk_id"]] = item

    return sorted(
        selected.values(),
        key=lambda hit: (-float(hit.get("rerank_score", 0.0)), hit["chunk_id"]),
    )


def _retrieval_union(
    doc_id: str,
    group_spec: dict[str, Any],
    group_yaml: str,
    document: Document,
    chunk_map: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    hypothesis, _ = _hypothesis()
    planner_prompt = render_prompt(
        "query_planner",
        {
            "hypothesis": hypothesis,
            "group_spec_yaml": group_yaml,
            "title": document.title,
            "abstract": document.abstract,
        },
    )
    queries = generate_structured(
        planner_prompt,
        planner_schema(group_spec),
        role="planner",
        schema_name="query_planner",
    )["queries"]

    by_id: dict[str, dict[str, Any]] = {}
    queries_by_field: dict[str, list[str]] = {}
    extractor_k = int(load_config().get("retrieval", {}).get("extractor_k", 12))
    for field_name, field_spec in group_spec["fields"].items():
        field_queries = [str(query) for query in queries.get(field_name, []) if query]
        queries_by_field[field_name] = field_queries
        if not field_queries:
            continue
        field_hits = hybrid_search(
            field_queries,
            doc_id=doc_id,
            k=extractor_k,
            rerank_query=field_spec["description"],
        )
        for hit in _bounded_field_hits(field_hits, chunk_map):
            existing = by_id.get(hit["chunk_id"])
            if existing is None or hit["rerank_score"] > existing["rerank_score"]:
                by_id[hit["chunk_id"]] = hit

    tables_by_blocks = {
        tuple(chunk.get("block_ids", [])): chunk
        for chunk in chunk_map.values()
        if chunk.get("kind") == "table"
    }
    parents = []
    for hit in list(by_id.values()):
        if hit.get("kind") != "table_row":
            continue
        parent = tables_by_blocks.get(tuple(hit.get("block_ids", [])))
        if not parent:
            continue
        parent_hit = {
            "chunk_id": parent["chunk_id"],
            "kind": "table",
            "block_ids": parent.get("block_ids", []),
            "pages_journal": parent.get("pages_journal", []),
            "pages_pdf": parent.get("pages_pdf", []),
            "section_path": parent.get("section_path", []),
            "body": parent["body"],
            "rrf_score": hit.get("rrf_score", 0.0),
            "rerank_score": hit["rerank_score"],
        }
        parents.append(parent_hit)
    for parent in parents:
        current = by_id.get(parent["chunk_id"])
        if current is None or parent["rerank_score"] > current["rerank_score"]:
            by_id[parent["chunk_id"]] = parent

    document_blocks = {
        block.block_id: block.model_dump(mode="json") for block in document.blocks
    }
    ranked = sorted(
        by_id.values(),
        key=lambda hit: (-float(hit.get("rerank_score", 0.0)), hit["chunk_id"]),
    )
    top = ranked[:30]
    required = {
        parent["chunk_id"]
        for hit in top
        if hit.get("kind") == "table_row"
        for parent in parents
        if parent["block_ids"] == hit.get("block_ids")
    }
    selected = {hit["chunk_id"]: hit for hit in top}
    for chunk_id in required:
        if chunk_id in by_id:
            selected[chunk_id] = by_id[chunk_id]
    while len(selected) > 30:
        removable = [
            hit
            for chunk_id, hit in selected.items()
            if chunk_id not in required
            and hit.get("kind") != "table_row"
        ]
        if not removable:
            break
        worst = min(
            removable,
            key=lambda hit: (float(hit.get("rerank_score", 0.0)), hit["chunk_id"]),
        )
        del selected[worst["chunk_id"]]
    ranked = sorted(
        selected.values(),
        key=lambda hit: (-float(hit.get("rerank_score", 0.0)), hit["chunk_id"]),
    )
    for hit in ranked:
        hit["pages"] = _page_labels(hit, document_blocks)
    return ranked, queries_by_field


def _support_and_judge(
    group: str,
    field_name: str,
    field_spec: dict[str, Any],
    field: dict[str, Any],
    chunks_by_id: dict[str, dict[str, Any]],
    blocks_by_id: dict[str, dict[str, Any]],
) -> None:
    evidence = field.pop("_evidence", [])
    cited_quotes = []
    cited_chunks = {}
    for item in evidence:
        chunk = chunks_by_id.get(item.get("chunk_id"))
        if chunk:
            page_labels = _page_labels(chunk, blocks_by_id)
            page = ", ".join(page_labels)
            section = " > ".join(chunk.get("section_path", []))
            cited_quotes.append(
                {
                    "page": _support_page_label(page_labels),
                    "section": section,
                    "quote": item.get("quote", ""),
                }
            )
            cited_chunks.setdefault(
                item.get("chunk_id"),
                {
                    "page": page,
                    "section": section,
                    "chunk_body": chunk.get("body", ""),
                },
            )
    values = {
        "group": group,
        "field": field_name,
        "field_description": field_spec.get("description", ""),
        "value_json": json.dumps(field.get("value"), ensure_ascii=False),
        "status": field.get("status", ""),
    }
    if field.get("status") != "not_reported":
        support_prompt = render_prompt(
            "support_check",
            values,
            repeats={"quotes": cited_quotes},
        )
        field["support"] = generate_structured(
            support_prompt,
            load_prompt("support_check").output_schema,
            role="support_check",
            schema_name="support_checker",
        )
    else:
        field["support"] = None

    judge_prompt = render_prompt(
        "judge",
        values,
        repeats={"chunks": list(cited_chunks.values())},
        default_repeat="chunks",
    )
    field["judge"] = generate_structured(
        judge_prompt,
        load_prompt("judge").output_schema,
        role="judge",
        schema_name="judge",
    )


def _gold_comparison(
    group: str,
    field_name: str,
    field_spec: dict[str, Any],
    value: Any,
    reference: Any,
) -> dict[str, Any]:
    prompt = render_prompt(
        "gold_compare",
        {
            "group": group,
            "field": field_name,
            "field_description": field_spec.get("description", ""),
            "gold_value_json": json.dumps(reference, ensure_ascii=False),
            "candidate_value_json": json.dumps(value, ensure_ascii=False),
        },
    )
    return generate_structured(
        prompt,
        load_prompt("gold_compare").output_schema,
        role="gold_compare",
        schema_name="gold_comparer",
    )


def _page_texts(doc_id: str) -> dict[int, str]:
    import pymupdf

    from ..config import paper_config

    paper = paper_config(doc_id)
    with pymupdf.open(ROOT / paper["pdf"]) as pdf:
        return {index + 1: page.get_text() for index, page in enumerate(pdf)}


def extract_group(doc_id: str, group: str) -> dict[str, Any]:
    if group not in GROUPS:
        raise ValueError(f"Unknown group {group}; expected one of {', '.join(GROUPS)}")
    document = _document(doc_id)
    gold = _gold(doc_id)
    gold_group = _gold_group(gold, group)
    group_spec = _group_spec(group)
    group_yaml = _group_yaml(group_spec)
    chunk_map = _chunks(doc_id)
    blocks_by_id = {
        block.block_id: block.model_dump(mode="json") for block in document.blocks
    }

    retrieved, queries_by_field = _retrieval_union(
        doc_id, group_spec, group_yaml, document, chunk_map
    )
    retrieval_by_id = {
        hit["chunk_id"]: {
            "chunk_id": hit["chunk_id"],
            "rerank_score": float(hit.get("rerank_score", 0.0)),
            "pages": hit.get("pages", []),
        }
        for hit in retrieved
    }
    hypothesis, _ = _hypothesis()
    extraction_chunks = [
        _chunk_for_prompt(hit, blocks_by_id) for hit in retrieved
    ]
    extractor_prompt = render_prompt(
        "extractor",
        {
            "hypothesis": hypothesis,
            "group": group,
            "group_spec_yaml": group_yaml,
            "doc_id": doc_id,
            "citation": _citation(doc_id, document, gold),
        },
        repeats={"chunks": extraction_chunks},
        default_repeat="chunks",
    )
    extractor_output = generate_structured(
        extractor_prompt,
        strict_extractor_schema(group_spec),
        role="extractor",
        schema_name="extractor",
    )

    page_texts = _page_texts(doc_id)
    fields = {}
    for field_name, field_spec in group_spec["fields"].items():
        extracted = extractor_output["fields"][field_name]
        provenance, verification_flags = verify_field(
            extracted.get("value"),
            extracted.get("evidence", []),
            chunk_map,
            document,
            page_texts=page_texts,
        )
        field = {
            "value": extracted.get("value"),
            "status": extracted["status"],
            "confidence": extracted["confidence"],
            "note": extracted["note"],
            "provenance": provenance,
            "support": None,
            "judge": None,
            "flags": list(verification_flags),
            "verification_flags": verification_flags,
            "_evidence": extracted.get("evidence", []),
            "gold": {"value": None, "agreement": None, "reason": None},
        }
        _support_and_judge(
            group, field_name, field_spec, field, chunk_map, blocks_by_id
        )
        if field_name in gold_group:
            reference = gold_group[field_name]
            comparison = _gold_comparison(
                group,
                field_name,
                field_spec,
                field["value"],
                reference,
            )
            field["gold"] = {
                "value": reference,
                "agreement": comparison["agreement"],
                "reason": comparison["reason"],
            }
        fields[field_name] = field

    record_path = RECORD_DIR / f"{doc_id}.json"
    record_path.parent.mkdir(parents=True, exist_ok=True)
    if record_path.exists():
        record = json.loads(record_path.read_text(encoding="utf-8"))
    else:
        record = {"doc_id": doc_id, "groups": {}, "retrieval": {}}
    record["groups"][group] = {"fields": fields}
    record["retrieval"][group] = list(retrieval_by_id.values())

    router_context = {
        "group": group,
        "expert_annotation": gold.get("expert_annotation"),
        "groups": record["groups"],
        "chunks_by_id": chunk_map,
        "blocks": list(blocks_by_id.values()),
        "field_queries": queries_by_field,
    }
    rules = load_review_rules()
    for field_name, field in fields.items():
        field["flags"] = list(
            dict.fromkeys(
                field["flags"]
                + route_flags(
                    field,
                    {**router_context, "field_name": field_name},
                    rules,
                )
            )
        )
        field.pop("verification_flags", None)

    record_path.write_text(
        json.dumps(record, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return record


def extract_document(doc_id: str, group: str | None = None) -> dict[str, Any]:
    groups = [group] if group else list(GROUPS)
    record = None
    for group_name in groups:
        record = extract_group(doc_id, group_name)
    return record or {"doc_id": doc_id, "groups": {}, "retrieval": {}}


def records_for_all(doc_ids: list[str] | None = None) -> list[dict[str, Any]]:
    ids = doc_ids or [paper["id"] for paper in load_papers()["papers"]]
    return [extract_document(doc_id) for doc_id in ids]
