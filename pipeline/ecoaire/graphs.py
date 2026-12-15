import hashlib
import json
import re
from typing import Any

from .config import ROOT, load_papers, path_for
from .schemas import Document

CONCEPT_LABELS = {
    "disturbance": "Human-caused ecosystem alteration",
    "invasion_success": "Non-native species success",
    "propagule_pressure": "Propagule pressure",
    "habitat_suitability": "Habitat suitability",
    "biotic_interaction": "Biotic interaction",
    "biotic_resistance": "Biotic resistance",
    "native_biodiversity": "Native biodiversity",
    "other": "Other concept",
}


class _Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.edges: dict[tuple[Any, ...], dict[str, Any]] = {}

    def node(
        self,
        node_id: str,
        node_type: str,
        label: str,
        doc_id: str | None,
        detail: Any,
    ) -> None:
        if node_id not in self.nodes:
            self.nodes[node_id] = {
                "id": node_id,
                "type": node_type,
                "label": label,
                "doc_id": doc_id,
                "detail": detail,
            }
        elif self.nodes[node_id]["doc_id"] != doc_id:
            self.nodes[node_id]["doc_id"] = None

    def edge(
        self,
        source: str,
        target: str,
        edge_type: str,
        label: str,
        doc_id: str | None = None,
        sign: str | None = None,
        **extra: Any,
    ) -> None:
        edge = {
            "source": source,
            "target": target,
            "type": edge_type,
            "label": label,
            "doc_id": doc_id,
            "sign": sign,
            **extra,
        }
        key = (
            source,
            target,
            edge_type,
            label,
            doc_id,
            sign,
            json.dumps(extra, sort_keys=True, ensure_ascii=False),
        )
        self.edges[key] = edge

    def as_dict(self) -> dict[str, Any]:
        return {
            "nodes": sorted(self.nodes.values(), key=lambda node: node["id"]),
            "edges": sorted(
                self.edges.values(),
                key=lambda edge: (
                    edge["source"],
                    edge["target"],
                    edge["type"],
                    edge["label"],
                ),
            ),
        }


def _load_json(path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.casefold()).strip("-") or "unknown"


def _records(doc_ids: list[str]) -> list[dict[str, Any]]:
    return [
        _load_json(path_for("work", "records", f"{doc_id}.json"))
        for doc_id in doc_ids
    ]


def _term_data(concepts: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        term["term_id"]: term
        for term in concepts.get("terms", [])
        if term.get("term_id")
    }


def _term_node(
    graph: _Graph,
    term_id: str,
    doc_id: str,
    source_text: str,
    mappings: dict[str, dict[str, Any]],
) -> str:
    mapping = mappings.get(term_id.removeprefix("term:"), {})
    label = mapping.get("short_label") or source_text
    graph.node(
        term_id,
        "term",
        label,
        doc_id,
        {
            "text": source_text,
            "concept": mapping.get("concept"),
            "reason": mapping.get("reason"),
        },
    )
    return term_id


def build_graphs(doc_ids: list[str] | None = None) -> dict[str, Any]:
    ids = doc_ids or [paper["id"] for paper in load_papers()["papers"]]
    records = _records(ids)
    comparison = _load_json(path_for("work", "comparison.json"))
    concepts = _load_json(path_for("work", "concepts.json"))
    mappings = _term_data(concepts)
    gold_records = {
        doc_id: _load_json(ROOT / "data" / "gold" / f"{doc_id}.json")
        for doc_id in ids
    }
    documents = {
        doc_id: Document.model_validate_json(
            path_for("work", "documents", f"{doc_id}.json").read_text(
                encoding="utf-8"
            )
        )
        for doc_id in ids
    }

    hierarchy = _Graph()
    causal = _Graph()
    knowledge = _Graph()
    provenance = _Graph()
    canonical_id = "hyp:canonical"
    hypothesis = load_papers()["hypothesis"]
    hierarchy.node(
        canonical_id,
        "hypothesis",
        hypothesis["label"],
        None,
        {"statement": hypothesis["statement"], "canonical": True},
    )

    relation_by_doc = {
        item["doc_id"]: item for item in comparison.get("relations", [])
    }
    records_by_doc = {record["doc_id"]: record for record in records}
    for doc_id in ids:
        record = records_by_doc[doc_id]
        relation = relation_by_doc.get(doc_id, {})
        hyp_id = f"hyp:{doc_id}"
        hierarchy.node(
            hyp_id,
            "hypothesis",
            doc_id,
            doc_id,
            {"relation": relation.get("relation")},
        )
        rationale = relation.get("rationale", "")
        hierarchy.edge(
            canonical_id,
            hyp_id,
            relation.get("relation", "related"),
            rationale,
            doc_id,
            None,
            detail=rationale,
        )

        paper_id = f"paper:{doc_id}"
        knowledge.node(
            paper_id,
            "paper",
            gold_records[doc_id].get("citation", doc_id),
            doc_id,
            {"doi": gold_records[doc_id].get("doi")},
        )
        knowledge.node(
            hyp_id,
            "hypothesis",
            doc_id,
            doc_id,
            {"relation": relation.get("relation")},
        )
        knowledge.edge(
            paper_id,
            hyp_id,
            "tests",
            "Tests the disturbance hypothesis",
            doc_id,
        )

        groups = record.get("groups", {})
        operational = groups.get("O", {}).get("fields", {})
        for field_name, edge_type, count_mode in (
            ("disturbance_variable", "measures_disturbance_as", "single"),
            ("invasion_success_variable", "measures_invasion_as", "single"),
            ("covariates", "controls_for", "list"),
        ):
            field = operational.get(field_name, {})
            value = field.get("value")
            values = value if count_mode == "list" and isinstance(value, list) else [value]
            for index, term_text in enumerate(values):
                if term_text is None:
                    continue
                field_name_id = f"O.{field_name}"
                term_id = f"term:{doc_id}:{field_name_id}:{index}"
                _term_node(knowledge, term_id, doc_id, str(term_text), mappings)
                mapping = mappings.get(term_id.removeprefix("term:"), {})
                knowledge.edge(
                    paper_id,
                    term_id,
                    edge_type,
                    mapping.get("short_label", str(term_text)),
                    doc_id,
                )
                concept_id = mapping.get("concept")
                if concept_id:
                    concept_node_id = f"concept:{concept_id}"
                    knowledge.node(
                        concept_node_id,
                        "concept",
                        CONCEPT_LABELS.get(concept_id, concept_id),
                        None,
                        {"concept": concept_id},
                    )
                    knowledge.edge(
                        term_id,
                        concept_node_id,
                        "operationalizes",
                        concept_id,
                        doc_id,
                    )

        context_fields = groups.get("C", {}).get("fields", {})
        taxa_value = context_fields.get("taxa", {}).get("value") or []
        taxa = taxa_value if isinstance(taxa_value, list) else [taxa_value]
        for taxon in taxa:
            if not taxon:
                continue
            taxon_id = f"taxon:{_slug(str(taxon))}"
            knowledge.node(taxon_id, "taxon", str(taxon), None, {"name": str(taxon)})
            knowledge.edge(paper_id, taxon_id, "studies", str(taxon), doc_id)
        region = context_fields.get("region", {}).get("value")
        if region:
            region_id = f"region:{doc_id}"
            knowledge.node(region_id, "region", str(region), doc_id, {"value": region})
            knowledge.edge(paper_id, region_id, "located_in", str(region), doc_id)
        methods = operational.get("methods", {}).get("value") or []
        for index, method in enumerate(methods):
            method_id = f"method:{doc_id}:{index}"
            knowledge.node(method_id, "method", str(method), doc_id, {"value": method})
            knowledge.edge(paper_id, method_id, "uses", str(method), doc_id)

        claims = (
            groups.get("causal", {})
            .get("fields", {})
            .get("causal_claims", {})
            .get("value")
            or []
        )
        for index, claim in enumerate(claims):
            if not isinstance(claim, dict):
                continue
            cause_id = f"term:{doc_id}:causal_claims.cause:{index}"
            effect_id = f"term:{doc_id}:causal_claims.effect:{index}"
            cause = str(claim.get("cause", ""))
            effect = str(claim.get("effect", ""))
            _term_node(causal, cause_id, doc_id, cause, mappings)
            _term_node(causal, effect_id, doc_id, effect, mappings)
            claim_type = claim.get("claim_type", "tested_association")
            causal.edge(
                cause_id,
                effect_id,
                str(claim_type),
                str(claim_type),
                doc_id,
                claim.get("sign"),
            )
            for term_id, text in ((cause_id, cause), (effect_id, effect)):
                concept_id = mappings.get(term_id.removeprefix("term:"), {}).get(
                    "concept"
                )
                if concept_id:
                    concept_node_id = f"concept:{concept_id}"
                    causal.node(
                        concept_node_id,
                        "concept",
                        CONCEPT_LABELS.get(concept_id, concept_id),
                        None,
                        {"concept": concept_id},
                    )
                    causal.edge(term_id, concept_node_id, "maps_to", concept_id, doc_id)

    evidence_rows = []
    for doc_id in ids:
        record = records_by_doc[doc_id]
        evidence_fields = record.get("groups", {}).get("E", {}).get("fields", {})
        direction = evidence_fields.get("direction", {})
        strength = evidence_fields.get("strength", {})
        effects = evidence_fields.get("effect_sizes", {})
        field_ids = [
            f"field:{doc_id}:E.{name}"
            for name in ("direction", "strength", "effect_sizes", "summary", "uncertainty")
            if name in evidence_fields
        ]
        evidence_rows.append(
            {
                "doc_id": doc_id,
                "direction": direction.get("value"),
                "strength": strength.get("value"),
                "key_effect_sizes": effects.get("value"),
                "field_ids": field_ids,
            }
        )

    for record in records:
        doc_id = record["doc_id"]
        doc = documents[doc_id]
        block_map = {
            block.block_id: block.model_dump(mode="json") for block in doc.blocks
        }
        paper_id = f"paper:{doc_id}"
        provenance.node(
            paper_id,
            "paper",
            gold_records[doc_id].get("citation", doc_id),
            doc_id,
            {"doi": gold_records[doc_id].get("doi")},
        )
        for group, group_data in record.get("groups", {}).items():
            for field_name, field in group_data.get("fields", {}).items():
                field_id = f"field:{doc_id}:{group}.{field_name}"
                provenance.node(
                    field_id,
                    "field",
                    f"{group}.{field_name}",
                    doc_id,
                    {
                        "value": field.get("value"),
                        "status": field.get("status"),
                    },
                )
                for item in field.get("provenance", []):
                    quote = str(item.get("quote", ""))
                    quote_id = "quote:" + hashlib.sha1(
                        quote.encode("utf-8")
                    ).hexdigest()[:10]
                    provenance.node(
                        quote_id,
                        "quote",
                        quote[:120],
                        doc_id,
                        {
                            "quote": quote,
                            "match": item.get("match"),
                            "page_label": item.get("page_label"),
                        },
                    )
                    provenance.edge(
                        field_id,
                        quote_id,
                        "cited_by",
                        field_name,
                        doc_id,
                    )
                    block_id = item.get("block_id")
                    if not block_id:
                        continue
                    block = block_map.get(block_id)
                    if not block:
                        continue
                    block_node_id = f"block:{block_id}"
                    provenance.node(
                        block_node_id,
                        "block",
                        block.get("label") or block.get("type", "block"),
                        doc_id,
                        {
                            "page_pdf": block.get("page_pdf"),
                            "page_journal": block.get("page_journal"),
                            "page_label": block.get("page_label"),
                            "section": block.get("section_path", []),
                            "label": block.get("label"),
                            "bbox": block.get("bbox"),
                        },
                    )
                    provenance.edge(
                        quote_id,
                        block_node_id,
                        "found_in",
                        item.get("match", ""),
                        doc_id,
                    )
                    provenance.edge(
                        block_node_id,
                        paper_id,
                        "in",
                        doc_id,
                        doc_id,
                    )

    graphs = {
        "hierarchy": hierarchy.as_dict(),
        "causal": causal.as_dict(),
        "knowledge": knowledge.as_dict(),
        "evidence": evidence_rows,
        "provenance": provenance.as_dict(),
    }
    validate_graph_endpoints(graphs)
    output_path = path_for("work", "graphs.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(graphs, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return graphs


def validate_graph_endpoints(graphs: dict[str, Any]) -> None:
    for name, graph in graphs.items():
        if name == "evidence":
            continue
        node_ids = {node["id"] for node in graph.get("nodes", [])}
        for edge in graph.get("edges", []):
            if edge["source"] not in node_ids or edge["target"] not in node_ids:
                raise ValueError(
                    f"{name} edge endpoint missing: {edge['source']} -> {edge['target']}"
                )
