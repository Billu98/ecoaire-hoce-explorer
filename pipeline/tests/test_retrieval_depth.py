from ecoaire.agents import run as agent_run
from ecoaire.config import load_config
from ecoaire.schemas import Document


def test_extractor_retrieval_uses_configured_k(monkeypatch):
    calls = []
    document = Document(
        doc_id="doc",
        doi="",
        title="Sample",
        authors=[],
        year=None,
        venue=None,
        abstract="",
        sections=[],
        n_references=0,
        blocks=[],
    )

    monkeypatch.setattr(agent_run, "_hypothesis", lambda: ("hypothesis", "label"))
    monkeypatch.setattr(agent_run, "render_prompt", lambda *args, **kwargs: "prompt")
    monkeypatch.setattr(agent_run, "planner_schema", lambda spec: {})
    monkeypatch.setattr(
        agent_run,
        "generate_structured",
        lambda *args, **kwargs: {"queries": {"field": ["query"]}},
    )

    def fake_hybrid_search(*args, **kwargs):
        calls.append(kwargs["k"])
        return []

    monkeypatch.setattr(agent_run, "hybrid_search", fake_hybrid_search)
    field_spec = {"description": "description"}
    agent_run._retrieval_union(
        "doc",
        {"fields": {"field": field_spec}},
        "group yaml",
        document,
        {},
    )
    assert load_config()["retrieval"]["extractor_k"] == 12
    assert calls == [12]


def test_field_evidence_cap_includes_parent_table_chunks():
    chunk_map = {}
    hits = []
    parents = {}
    for index in range(12):
        block_id = f"doc:p1:b{index:03d}"
        row_id = f"doc:row{index}"
        table_id = f"doc:table{index}"
        chunk_map[table_id] = {
            "chunk_id": table_id,
            "kind": "table",
            "block_ids": [block_id],
            "body": f"Table {index}",
            "pages_journal": [1],
            "pages_pdf": [1],
            "section_path": ["Results"],
        }
        parents[row_id] = table_id
        hits.append(
            {
                "chunk_id": row_id,
                "kind": "table_row",
                "block_ids": [block_id],
                "body": f"Row {index}",
                "pages_journal": [1],
                "pages_pdf": [1],
                "section_path": ["Results"],
                "rrf_score": 1.0,
                "rerank_score": float(12 - index),
            }
        )

    selected = agent_run._bounded_field_hits(hits, chunk_map, limit=16)
    selected_ids = {hit["chunk_id"] for hit in selected}
    selected_rows = [
        hit["chunk_id"] for hit in selected if hit["kind"] == "table_row"
    ]
    assert len(selected) == 16
    assert all(parents[row_id] in selected_ids for row_id in selected_rows)
    assert sum(hit["kind"] == "table" for hit in selected) == len(selected_rows)
