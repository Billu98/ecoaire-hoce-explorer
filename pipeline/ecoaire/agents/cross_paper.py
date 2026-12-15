import json
from typing import Any

from ..config import load_papers, path_for
from ..llm import generate_structured
from .prompts import load_prompt, render_prompt

WORK = path_for("work")
RECORDS = WORK / "records"


def _load_record(doc_id: str) -> dict[str, Any]:
    return json.loads((RECORDS / f"{doc_id}.json").read_text(encoding="utf-8"))


def _verified_record(record: dict[str, Any]) -> dict[str, Any]:
    groups = {}
    for group, data in record.get("groups", {}).items():
        fields = {}
        for name, value in data.get("fields", {}).items():
            fields[name] = {
                "value": value.get("value"),
                "status": value.get("status"),
                "quotes": [
                    {
                        "quote": item.get("quote"),
                        "page_label": item.get("page_label"),
                    }
                    for item in value.get("provenance", [])
                    if item.get("match") in {"exact", "fuzzy", "table_cells"}
                ],
            }
        groups[group] = fields
    return {"doc_id": record["doc_id"], "groups": groups}


def compare_records(doc_ids: list[str] | None = None) -> dict[str, Any]:
    ids = doc_ids or [paper["id"] for paper in load_papers()["papers"]]
    records = [_load_record(doc_id) for doc_id in ids]
    hypothesis = load_papers()["hypothesis"]["statement"]
    studies = [
        {
            "doc_id": record["doc_id"],
            "hoce_json_values_and_quotes": json.dumps(
                _verified_record(record), ensure_ascii=False
            ),
        }
        for record in records
    ]
    prompt = render_prompt(
        "comparer",
        {"hypothesis": hypothesis},
        repeats={"studies": studies},
        default_repeat="studies",
    )
    result = generate_structured(
        prompt,
        load_prompt("comparer").output_schema,
        role="comparer",
        schema_name="comparer",
    )
    path = WORK / "comparison.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def concept_terms(doc_ids: list[str] | None = None) -> list[dict[str, str]]:
    ids = doc_ids or [paper["id"] for paper in load_papers()["papers"]]
    terms = []

    def add(doc_id: str, field: str, index: int, value: Any) -> None:
        if value is None or not str(value).strip():
            return
        terms.append(
            {
                "term_id": f"{doc_id}:{field}:{index}",
                "doc_id": doc_id,
                "field": field,
                "text": str(value),
            }
        )

    for doc_id in ids:
        record = _load_record(doc_id)
        operationalization = (
            record.get("groups", {}).get("O", {}).get("fields", {})
        )
        for name in ("disturbance_variable", "invasion_success_variable"):
            field = operationalization.get(name, {})
            add(doc_id, f"O.{name}", 0, field.get("value"))
        covariates = operationalization.get("covariates", {}).get("value") or []
        for index, value in enumerate(covariates):
            add(doc_id, "O.covariates", index, value)
        claims = (
            record.get("groups", {})
            .get("causal", {})
            .get("fields", {})
            .get("causal_claims", {})
            .get("value")
            or []
        )
        for index, claim in enumerate(claims):
            if not isinstance(claim, dict):
                continue
            for endpoint in ("cause", "effect"):
                add(
                    doc_id,
                    f"causal_claims.{endpoint}",
                    index,
                    claim.get(endpoint),
                )
    return terms


def map_concepts(doc_ids: list[str] | None = None) -> dict[str, Any]:
    terms = concept_terms(doc_ids)
    hypothesis = load_papers()["hypothesis"]["statement"]
    rendered_terms = [
        {
            **term,
            "term_text": term["text"],
        }
        for term in terms
    ]
    prompt = render_prompt(
        "concept_mapper",
        {"hypothesis": hypothesis},
        repeats={"terms": rendered_terms},
        default_repeat="terms",
    )
    result = generate_structured(
        prompt,
        load_prompt("concept_mapper").output_schema,
        role="concept_mapper",
        schema_name="concept_mapper",
    )
    output = {"terms": result["terms"], "source_terms": terms}
    path = WORK / "concepts.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(output, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return output
