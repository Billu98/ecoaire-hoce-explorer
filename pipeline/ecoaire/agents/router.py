from pathlib import Path
from typing import Any

import yaml

from ..config import ROOT

_EXPERT_DIRECTIONS = {
    "supported": "supports",
    "questioned": "contradicts",
    "undecided": "mixed",
}
_MATCHED_QUOTE_TYPES = {"exact", "fuzzy", "table_cells", "derived"}
_RULES_PATH = ROOT / "pipeline" / "specs" / "review_rules.yaml"


def _block_map(context: dict[str, Any]) -> dict[str, dict[str, Any]]:
    blocks = context.get("blocks", [])
    result = {}
    for block in blocks:
        if hasattr(block, "model_dump"):
            block = block.model_dump(mode="json")
        result[block["block_id"]] = block
    return result


def quote_not_found(field: dict[str, Any], context: dict[str, Any]) -> bool:
    return any(
        item.get("match") not in _MATCHED_QUOTE_TYPES
        for item in field.get("provenance", [])
    )


def derived_from_figure(field: dict[str, Any], context: dict[str, Any]) -> bool:
    return any(
        item.get("match") == "derived"
        for item in field.get("provenance", [])
    )


def page_mismatch(field: dict[str, Any], context: dict[str, Any]) -> bool:
    chunks = context.get("chunks_by_id", {})
    for item in field.get("provenance", []):
        chunk = chunks.get(item.get("chunk_id"))
        if not chunk or item.get("match") not in _MATCHED_QUOTE_TYPES:
            continue
        if hasattr(chunk, "model_dump"):
            chunk = chunk.model_dump(mode="json")
        pages = chunk.get("pages_pdf", [])
        if item.get("page_pdf") is not None and item["page_pdf"] not in pages:
            return True
    return False


def number_not_in_quote(field: dict[str, Any], context: dict[str, Any]) -> bool:
    return "number_not_in_quote" in field.get("verification_flags", [])


def not_reported(field: dict[str, Any], context: dict[str, Any]) -> bool:
    return field.get("status") == "not_reported"


def support_not_full(field: dict[str, Any], context: dict[str, Any]) -> bool:
    return (
        field.get("status") != "not_reported"
        and (field.get("support") or {}).get("verdict") != "supported"
    )


def judge_fail(field: dict[str, Any], context: dict[str, Any]) -> bool:
    judge = field.get("judge") or {}
    if judge.get("pass") is False:
        return True
    return any(
        isinstance(judge.get(key), (int, float)) and judge[key] <= 2
        for key in ("faithfulness", "relevance", "completeness", "precision", "calibration")
    )


def low_confidence(field: dict[str, Any], context: dict[str, Any]) -> bool:
    return isinstance(field.get("confidence"), (int, float)) and field["confidence"] < 0.6


def parser_disagreement(field: dict[str, Any], context: dict[str, Any]) -> bool:
    blocks = _block_map(context)
    chunks = context.get("chunks_by_id", {})
    cited_ids = {item.get("block_id") for item in field.get("provenance", [])}
    for item in field.get("provenance", []):
        chunk = chunks.get(item.get("chunk_id"))
        if chunk:
            if hasattr(chunk, "model_dump"):
                chunk = chunk.model_dump(mode="json")
            cited_ids.update(chunk.get("block_ids", []))
    return any(
        "parsers_disagree_on_cells" in blocks.get(block_id, {}).get("flags", [])
        for block_id in cited_ids
        if block_id
    )


def gold_disagreement(field: dict[str, Any], context: dict[str, Any]) -> bool:
    return (field.get("gold") or {}).get("agreement") == "different"


def expert_disagreement(field: dict[str, Any], context: dict[str, Any]) -> bool:
    if context.get("group") != "E" or context.get("field_name") != "direction":
        return False
    annotation = context.get("expert_annotation") or {}
    verdict = annotation.get("verdict")
    if not verdict:
        return False
    expected = _EXPERT_DIRECTIONS.get(str(verdict).casefold())
    return expected is not None and str(field.get("value", "")).casefold() != expected


def causal_overclaim(field: dict[str, Any], context: dict[str, Any]) -> bool:
    if context.get("group") != "causal" or context.get("field_name") != "causal_claims":
        return False
    groups = context.get("groups", {})
    design = (
        groups.get("C", {})
        .get("fields", {})
        .get("design", {})
        .get("value", "")
    )
    if "observational" not in str(design).casefold():
        return False
    claims = field.get("value") or []
    return any(
        isinstance(claim, dict)
        and claim.get("claim_type") == "causal_interpretation"
        for claim in claims
    )


RULE_FUNCTIONS = {
    "quote_not_found": quote_not_found,
    "derived_from_figure": derived_from_figure,
    "page_mismatch": page_mismatch,
    "number_not_in_quote": number_not_in_quote,
    "not_reported": not_reported,
    "support_not_full": support_not_full,
    "judge_fail": judge_fail,
    "low_confidence": low_confidence,
    "parser_disagreement": parser_disagreement,
    "gold_disagreement": gold_disagreement,
    "expert_disagreement": expert_disagreement,
    "causal_overclaim": causal_overclaim,
}


def load_review_rules(path: Path = _RULES_PATH) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data.get("rules", [])


def route_flags(
    field: dict[str, Any],
    context: dict[str, Any],
    rules: list[dict[str, Any]] | None = None,
) -> list[str]:
    flags = []
    for rule in rules if rules is not None else load_review_rules():
        rule_id = rule["id"]
        function = RULE_FUNCTIONS.get(rule_id)
        if function and function(field, context):
            flags.append(rule_id)
    return flags
