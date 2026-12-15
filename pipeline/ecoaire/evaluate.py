import json
from collections import Counter, defaultdict
from typing import Any

from .config import ROOT, load_papers, path_for
from .normalize import norm
from .schemas import Chunk

GROUPS = ("H", "O", "C", "E", "causal")
JUDGE_CRITERIA = (
    "faithfulness",
    "relevance",
    "completeness",
    "precision",
    "calibration",
)
EXPERT_DIRECTIONS = {
    "supported": "supports",
    "questioned": "contradicts",
    "undecided": "mixed",
}


def _load_chunks(doc_id: str) -> dict[str, dict[str, Any]]:
    path = path_for("work", "chunks", f"{doc_id}.jsonl")
    chunks = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            chunk = Chunk.model_validate_json(line).model_dump(mode="json")
            chunks[chunk["chunk_id"]] = chunk
    return chunks


def _load_record(doc_id: str) -> dict[str, Any]:
    path = path_for("work", "records", f"{doc_id}.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _load_gold(doc_id: str) -> dict[str, Any]:
    return json.loads(
        (ROOT / "data" / "gold" / f"{doc_id}.json").read_text(encoding="utf-8")
    )


def _gold_quotes(gold: dict[str, Any], group: str) -> list[str]:
    source = gold.get("causal_claims", []) if group == "causal" else gold.get(group, {})
    rows = source.get("provenance", []) if isinstance(source, dict) else []
    return [str(row["quote"]) for row in rows if isinstance(row, dict) and row.get("quote")]


def _recall(found: int, total: int) -> float | None:
    return round(found / total, 4) if total else None


def _quote_verification_summary(verification: Counter) -> dict[str, int]:
    return {
        "exact": verification.get("exact", 0),
        "fuzzy": verification.get("fuzzy", 0),
        "table_cells": verification.get("table_cells", 0),
        "derived": verification.get("derived", 0),
        "none": verification.get("none", 0),
        "total": sum(verification.values()),
    }


def _direction(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip().casefold().replace("_", " ")
    if text in {"supports", "support", "supported"}:
        return "supports"
    if text in {"contradicts", "contradict", "questioned"}:
        return "contradicts"
    if text in {"mixed", "partly", "partly supports", "partially supports", "partial"}:
        return "mixed"
    if text in {"not tested", "not_tested", "not-tested"}:
        return "not_tested"
    return text


def _field_summary(record: dict[str, Any]) -> dict[str, Any]:
    summary = {}
    for group, group_data in record.get("groups", {}).items():
        status_names: dict[str, list[str]] = defaultdict(list)
        matches = Counter()
        support = Counter()
        flags = Counter()
        judge_pass = 0
        judge_total = 0
        for name, field in group_data.get("fields", {}).items():
            status_names[field.get("status", "unknown")].append(name)
            for provenance in field.get("provenance", []):
                matches[provenance.get("match", "none")] += 1
            if field.get("support") and field["support"].get("verdict"):
                support[field["support"]["verdict"]] += 1
            flags.update(field.get("flags", []))
            if field.get("judge") is not None:
                judge_total += 1
                judge_pass += bool(field["judge"].get("pass"))
        summary[group] = {
            "field_statuses": dict(status_names),
            "quote_matches": dict(matches),
            "support_verdicts": dict(support),
            "judge_pass": judge_pass,
            "judge_total": judge_total,
            "flags": dict(flags),
        }
    return summary


def evaluate_records(doc_ids: list[str] | None = None) -> dict[str, Any]:
    ids = doc_ids or [paper["id"] for paper in load_papers()["papers"]]
    per_paper_group = {}
    total_quotes = 0
    total_found = 0
    total_at_k = Counter()
    verification = Counter()
    agreement: dict[str, Counter] = defaultdict(Counter)
    support: dict[str, Counter] = defaultdict(Counter)
    judge: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"pass": 0, "total": 0, "scores": []}
    )
    flags: dict[str, Counter] = defaultdict(Counter)
    flags_by_rule: Counter = Counter()
    direction_rows = []
    extraction_summary = {}

    for doc_id in ids:
        record = _load_record(doc_id)
        gold = _load_gold(doc_id)
        chunks = _load_chunks(doc_id)
        extraction_summary[doc_id] = _field_summary(record)
        per_paper_group[doc_id] = {}
        for group in GROUPS:
            quotes = _gold_quotes(gold, group)
            retrieved = sorted(
                record.get("retrieval", {}).get(group, []),
                key=lambda item: (
                    -float(item.get("rerank_score", 0.0)),
                    item.get("chunk_id", ""),
                ),
            )
            bodies = [
                chunks[item["chunk_id"]]["body"]
                for item in retrieved
                if item.get("chunk_id") in chunks
            ]
            found = sum(
                any(norm(quote) in norm(body) for body in bodies)
                for quote in quotes
            )
            at_k = {}
            for k in (6, 15, 30):
                top_bodies = [
                    chunks[item["chunk_id"]]["body"]
                    for item in retrieved[:k]
                    if item.get("chunk_id") in chunks
                ]
                count = sum(
                    any(norm(quote) in norm(body) for body in top_bodies)
                    for quote in quotes
                )
                at_k[str(k)] = {
                    "found": count,
                    "total": len(quotes),
                    "recall": _recall(count, len(quotes)),
                }
                total_at_k[k] += count
            per_paper_group[doc_id][group] = {
                "found": found,
                "total": len(quotes),
                "recall": _recall(found, len(quotes)),
                "recall_at_k": at_k,
            }
            total_quotes += len(quotes)
            total_found += found

        for group, group_data in record.get("groups", {}).items():
            for field in group_data.get("fields", {}).values():
                for provenance in field.get("provenance", []):
                    verification[provenance.get("match", "none")] += 1
                gold_result = field.get("gold") or {}
                if gold_result.get("agreement"):
                    agreement[group][gold_result["agreement"]] += 1
                support_result = field.get("support") or {}
                if support_result.get("verdict"):
                    support[group][support_result["verdict"]] += 1
                judge_result = field.get("judge") or {}
                if judge_result:
                    judge[group]["total"] += 1
                    judge[group]["pass"] += bool(judge_result.get("pass"))
                    for criterion in JUDGE_CRITERIA:
                        score = judge_result.get(criterion)
                        if isinstance(score, (int, float)):
                            judge[group]["scores"].append(float(score))
                field_flags = field.get("flags", [])
                flags[group].update(field_flags)
                flags_by_rule.update(field_flags)

        direction_field = (
            record.get("groups", {}).get("E", {}).get("fields", {}).get("direction", {})
        )
        candidate = _direction(direction_field.get("value"))
        gold_direction = _direction(gold.get("E", {}).get("direction"))
        expert_verdict = (gold.get("expert_annotation") or {}).get("verdict")
        expert_direction = EXPERT_DIRECTIONS.get(
            str(expert_verdict).casefold(), None
        )
        direction_rows.append(
            {
                "doc_id": doc_id,
                "candidate": candidate,
                "gold": gold_direction,
                "gold_exact": candidate == gold_direction if gold_direction else None,
                "expert_verdict": expert_verdict,
                "expert_direction": expert_direction,
                "expert_exact": candidate == expert_direction
                if expert_direction
                else None,
            }
        )

    overall_at_k = {
        str(k): {
            "found": total_at_k[k],
            "total": total_quotes,
            "recall": _recall(total_at_k[k], total_quotes),
        }
        for k in (6, 15, 30)
    }
    support_rates = {}
    for group, counts in support.items():
        total = sum(counts.values())
        support_rates[group] = {
            "counts": dict(counts),
            "total": total,
            "rates": {
                verdict: _recall(count, total)
                for verdict, count in counts.items()
            },
        }
    all_support = sum(support.values(), Counter())
    support_total = sum(all_support.values())
    judge_rates = {}
    for group, values in judge.items():
        total = values["total"]
        judge_rates[group] = {
            "pass": values["pass"],
            "total": total,
            "pass_rate": _recall(values["pass"], total),
            "mean_score": round(sum(values["scores"]) / len(values["scores"]), 4)
            if values["scores"]
            else None,
        }
    flag_counts = {
        group: dict(counts) for group, counts in flags.items()
    }
    direction_gold = [
        row for row in direction_rows if row["gold_exact"] is not None
    ]
    direction_expert = [
        row for row in direction_rows if row["expert_exact"] is not None
    ]
    result = {
        "retrieval_recall": {
            "per_paper_group": per_paper_group,
            "overall": {
                "found": total_found,
                "total": total_quotes,
                "recall": _recall(total_found, total_quotes),
                "recall_at_k": overall_at_k,
            },
        },
        "quote_verification": _quote_verification_summary(verification),
        "gold_agreement": {
            "per_group": {group: dict(counts) for group, counts in agreement.items()},
            "overall": dict(sum(agreement.values(), Counter())),
        },
        "E_direction_exact_match": {
            "per_paper": direction_rows,
            "vs_gold": {
                "matched": sum(row["gold_exact"] is True for row in direction_gold),
                "total": len(direction_gold),
            },
            "vs_expert": {
                "matched": sum(row["expert_exact"] is True for row in direction_expert),
                "total": len(direction_expert),
            },
        },
        "support_verdicts": {
            "per_group": support_rates,
            "overall": {
                "counts": dict(all_support),
                "total": support_total,
                "rates": {
                    verdict: _recall(count, support_total)
                    for verdict, count in all_support.items()
                },
            },
        },
        "judge": {
            "per_group": judge_rates,
            "overall": {
                "pass": sum(values["pass"] for values in judge.values()),
                "total": sum(values["total"] for values in judge.values()),
                "pass_rate": _recall(
                    sum(values["pass"] for values in judge.values()),
                    sum(values["total"] for values in judge.values()),
                ),
                "mean_score": round(
                    sum(
                        score
                        for values in judge.values()
                        for score in values["scores"]
                    )
                    / sum(len(values["scores"]) for values in judge.values()),
                    4,
                )
                if sum(len(values["scores"]) for values in judge.values())
                else None,
            },
        },
        "flags_by_rule": {
            "overall": dict(flags_by_rule),
            "by_group": flag_counts,
        },
        "field_summary": extraction_summary,
    }
    output_path = path_for("work", "eval.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return result
