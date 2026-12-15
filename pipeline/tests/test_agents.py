import pymupdf
import pytest

from ecoaire.agents.prompts import load_prompt, render_prompt
from ecoaire.agents.router import RULE_FUNCTIONS, load_review_rules, route_flags
from ecoaire.agents.run import load_field_specs
from ecoaire.agents.strict_schema import strict_extractor_schema
from ecoaire.agents.verify import verify_field, verify_quote
from ecoaire.graphs import validate_graph_endpoints
from ecoaire.ingest import (
    _add_pdf_caption_fallbacks,
    _add_synthetic_figures,
    _link_captions,
    journal_page,
    parse_caption_label,
)
from ecoaire.schemas import Block, Document


def _document(text_layer: str, *, derived_description: str | None = None) -> Document:
    block = Block(
        block_id="sample:p1:b001",
        doc_id="sample",
        type="figure" if derived_description else "paragraph",
        page_pdf=1,
        page_journal=None,
        page_label="PDF p.1",
        bbox=(10, 10, 100, 40),
        section_path=["Methods"],
        text="",
        text_layer=text_layer,
        derived_description=derived_description,
        derived=derived_description is not None,
        source={"parser": "test", "version": "1"},
    )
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
        blocks=[block],
    )


def _assert_strict_objects(schema):
    schema_types = schema["type"]
    if not isinstance(schema_types, list):
        schema_types = [schema_types]
    if "object" in schema_types:
        assert schema.get("additionalProperties") is False
        assert set(schema.get("required", [])) == set(schema.get("properties", {}))
        for child in schema.get("properties", {}).values():
            _assert_strict_objects(child)
    if "array" in schema_types:
        _assert_strict_objects(schema["items"])


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Fig. 2 | Experimental results", ("figure", "Fig. 2")),
        ("Figure 2. Experimental results", ("figure", "Fig. 2")),
        ("Extended Data Fig. 5: Experimental results", ("figure", "Extended Data Fig. 5")),
        ("Table 3  Summary of results", ("table", "Table 3")),
        ("Fig. 2", None),
        ("Figure S2. Supplementary data", None),
    ],
)
def test_caption_parsing_and_label_normalization(text, expected):
    assert parse_caption_label(text) == expected


def test_nullable_journal_pages_fall_back_to_pdf_page_labels():
    assert journal_page(4, 194) == 198
    assert journal_page(8, 581, [1, 7]) is None


def test_figure_caption_links_and_retypes_marker_table():
    marker_table = {
        "kind": "table",
        "page_pdf": 17,
        "bbox": (20, 20, 400, 300),
        "block_id": "haase2023:p17:b001",
        "text": "Preserved chart text",
        "html": "<table><tr><td>data</td></tr></table>",
        "grid": {"header": ["data"], "rows": []},
    }
    caption = {
        "kind": "caption",
        "page_pdf": 17,
        "bbox": (20, 310, 400, 350),
        "block_id": "haase2023:p17:b002",
        "label": "Fig. 5",
        "text": "Extended Data Fig. 5. Chart caption.",
    }
    _link_captions([marker_table, caption])
    assert marker_table["kind"] == "figure"
    assert marker_table["text"] == "Preserved chart text"
    assert marker_table["html"] is None
    assert marker_table["grid"] is None
    assert marker_table["label"] == "Extended Data Fig. 5"
    assert marker_table["caption_ref"] is caption
    assert caption["caption_of_ref"] is marker_table


def test_pdf_text_caption_fallback_creates_one_synthetic_figure():
    pdf = pymupdf.open()
    for _ in range(17):
        pdf.new_page(width=500, height=700)
    page = pdf[16]
    page.insert_text((40, 100), "Extended Data Fig. 5 | Missing chart caption")
    raw_blocks = []

    _add_pdf_caption_fallbacks(raw_blocks, page, 17)
    _add_pdf_caption_fallbacks(raw_blocks, page, 17)

    captions = [block for block in raw_blocks if block["kind"] == "caption"]
    assert len(captions) == 1
    caption = captions[0]
    caption["block_id"] = "haase2023:p17:b001"
    assert caption["label"] == "Extended Data Fig. 5"
    assert caption["source"]["text_layer_fallback"] is True

    _link_captions(raw_blocks)
    _add_synthetic_figures(raw_blocks, pdf, "haase2023")
    figure = next(block for block in raw_blocks if block["kind"] == "figure")
    assert figure["label"] == caption["label"]
    assert "figure_region_heuristic" in figure["flags"]
    assert figure["caption_ref"] is caption
    assert caption["caption_of_ref"] is figure
    pdf.close()


def test_extractor_schema_is_strict_at_every_object_level():
    specs = load_field_specs()["groups"]
    schemas = {
        group: strict_extractor_schema(spec) for group, spec in specs.items()
    }
    for schema in schemas.values():
        _assert_strict_objects(schema)

    disturbance = schemas["O"]["properties"]["fields"]["properties"]
    assert disturbance["covariates"]["properties"]["value"]["type"] == [
        "array",
        "null",
    ]
    assert disturbance["covariates"]["properties"]["value"]["items"]["type"] == "string"
    direction = schemas["E"]["properties"]["fields"]["properties"]["direction"]
    assert direction["properties"]["value"]["enum"] == [
        "supports",
        "contradicts",
        "mixed",
        "not_tested",
        None,
    ]
    effect_size = schemas["E"]["properties"]["fields"]["properties"]["effect_sizes"]
    effect_items = effect_size["properties"]["value"]["items"]
    assert effect_items["required"] == [
        "label",
        "value",
        "unit_or_statistic",
        "source",
    ]
    assert effect_items["properties"]["value"]["type"] == ["number", "string"]


def test_verifier_exact_fuzzy_none_and_numeric_values():
    exact_quote = "The observed estimate was 12.5 percent."
    exact_doc = _document(exact_quote)
    exact_chunk = {
        "chunk_id": "sample:c1",
        "block_ids": ["sample:p1:b001"],
        "pages_pdf": [1],
        "body": exact_quote,
    }
    provenance, flags = verify_quote(exact_quote, exact_chunk, exact_doc)
    assert provenance["match"] == "exact"
    assert provenance["page_label"] == "PDF p.1"
    assert flags == []

    fuzzy_quote = "The population increased significantly"
    fuzzy_text = "The population increasdd significantly."
    fuzzy_doc = _document(fuzzy_text)
    fuzzy_chunk = {
        **exact_chunk,
        "body": fuzzy_quote,
    }
    provenance, flags = verify_quote(
        fuzzy_quote,
        fuzzy_chunk,
        fuzzy_doc,
        page_texts={1: fuzzy_text},
    )
    assert provenance["match"] == "fuzzy"
    assert flags == []

    missing_quote = "No matching statement appears here."
    missing_doc = _document("The page contains unrelated text.")
    missing_chunk = {**exact_chunk, "body": "Unrelated chunk text."}
    provenance, flags = verify_quote(
        missing_quote,
        missing_chunk,
        missing_doc,
        page_texts={1: "The page contains unrelated text."},
    )
    assert provenance["match"] == "none"
    assert set(flags) == {"quote_not_in_chunk", "quote_not_found"}

    numeric_provenance, numeric_flags = verify_field(
        12.5,
        [{"chunk_id": "sample:c1", "quote": "The study used 12 samples."}],
        {"sample:c1": {**exact_chunk, "body": "The study used 12 samples."}},
        _document("The study used 12 samples."),
        page_texts={1: "The study used 12 samples."},
    )
    assert numeric_provenance[0]["match"] == "exact"
    assert "number_not_in_quote" in numeric_flags


def test_derived_figure_description_is_classified_for_human_review():
    description = "The chart shows a rising trend in non-native abundance."
    figure = Block(
        block_id="sample:p17:b001",
        doc_id="sample",
        type="figure",
        page_pdf=17,
        page_journal=None,
        page_label="PDF p.17",
        bbox=(10, 10, 100, 40),
        section_path=["Results"],
        text="",
        text_layer="",
        label="Extended Data Fig. 5",
        derived_description=description,
        derived=True,
        source={"parser": "test", "version": "1"},
    )
    document = Document(
        doc_id="sample",
        doi="",
        title="Sample",
        authors=[],
        year=None,
        venue=None,
        abstract="",
        sections=[],
        n_references=0,
        blocks=[figure],
    )
    provenance, flags = verify_quote(
        description,
        {
            "chunk_id": "sample:c1",
            "kind": "figure",
            "block_ids": ["sample:p17:b001"],
            "pages_pdf": [17],
            "body": f"<derived_description>{description}</derived_description>",
        },
        document,
        page_texts={17: ""},
    )
    assert provenance["match"] == "derived"
    assert provenance["block_id"] == "sample:p17:b001"
    assert provenance["page_pdf"] == 17
    assert provenance["page_journal"] is None
    assert provenance["page_label"] == "PDF p.17"
    assert provenance["label"] == "Extended Data Fig. 5"
    assert flags == ["derived_from_figure"]


@pytest.mark.parametrize(
    ("rule_id", "field", "context"),
    [
        ("quote_not_found", {"provenance": [{"match": "none"}]}, {}),
        (
            "derived_from_figure",
            {"provenance": [{"match": "derived"}]},
            {},
        ),
        (
            "page_mismatch",
            {
                "provenance": [
                    {"chunk_id": "c1", "page_pdf": 2, "match": "exact"}
                ]
            },
            {"chunks_by_id": {"c1": {"pages_pdf": [1]}}},
        ),
        (
            "number_not_in_quote",
            {"verification_flags": ["number_not_in_quote"]},
            {},
        ),
        ("not_reported", {"status": "not_reported"}, {}),
        (
            "support_not_full",
            {"status": "reported", "support": {"verdict": "partial"}},
            {},
        ),
        ("judge_fail", {"judge": {"pass": False}}, {}),
        ("low_confidence", {"confidence": 0.5}, {}),
        (
            "parser_disagreement",
            {"provenance": [{"block_id": "b1"}]},
            {
                "blocks": [
                    {"block_id": "b1", "flags": ["parsers_disagree_on_cells"]}
                ]
            },
        ),
        ("gold_disagreement", {"gold": {"agreement": "different"}}, {}),
        (
            "expert_disagreement",
            {"value": "supports"},
            {
                "group": "E",
                "field_name": "direction",
                "expert_annotation": {"verdict": "Questioned"},
            },
        ),
        (
            "causal_overclaim",
            {"value": [{"claim_type": "causal_interpretation"}]},
            {
                "group": "causal",
                "field_name": "causal_claims",
                "groups": {
                    "C": {"fields": {"design": {"value": "observational survey"}}}
                },
            },
        ),
    ],
)
def test_each_review_rule_routes_a_flag(rule_id, field, context):
    rule_ids = {rule["id"] for rule in load_review_rules()}
    assert rule_ids == set(RULE_FUNCTIONS)
    assert RULE_FUNCTIONS[rule_id](field, context)
    assert route_flags(field, context, [{"id": rule_id}]) == [rule_id]


def test_graph_endpoint_validator_checks_all_graph_edges():
    valid = {
        "hierarchy": {
            "nodes": [{"id": "hyp:canonical"}, {"id": "hyp:sample"}],
            "edges": [
                {
                    "source": "hyp:canonical",
                    "target": "hyp:sample",
                    "type": "same",
                    "label": "",
                }
            ],
        },
        "evidence": [{"doc_id": "sample", "field_ids": []}],
    }
    assert validate_graph_endpoints(valid) is None
    valid["hierarchy"]["edges"][0]["target"] = "hyp:missing"
    with pytest.raises(ValueError, match="hierarchy edge endpoint missing"):
        validate_graph_endpoints(valid)


def test_prompt_sections_placeholders_and_repetition_render_without_network():
    planner = load_prompt("query_planner")
    assert "plan retrieval" in planner.instructions
    assert "{hypothesis}" in planner.input_template
    assert planner.output_schema["type"] == "object"
    planner_text = render_prompt(
        planner,
        {
            "hypothesis": "Canonical statement",
            "group_spec_yaml": "fields: {}",
            "title": "A sample study",
            "abstract": "A sample abstract.",
        },
    )
    assert "Canonical statement" in planner_text
    assert "A sample study" in planner_text
    assert "{hypothesis}" not in planner_text

    extractor_text = render_prompt(
        "extractor",
        {
            "hypothesis": "Canonical statement",
            "group": "H",
            "group_spec_yaml": "fields: {}",
            "doc_id": "sample",
            "citation": "Sample et al. 2024",
        },
        repeats={
            "chunks": [
                {
                    "chunk_id": "sample:c0001",
                    "kind": "text",
                    "section": "Methods",
                    "page_journal": "PDF p.8",
                    "body": "First passage.",
                },
                {
                    "chunk_id": "sample:c0002",
                    "kind": "table",
                    "section": "Results",
                    "page_journal": "201",
                    "body": "Second passage.",
                },
            ]
        },
        default_repeat="chunks",
    )
    assert extractor_text.count('<chunk id="') == 2
    assert "\nFirst passage.\n" in extractor_text
    assert 'page="PDF p.8"' in extractor_text
    assert "{chunk_id}" not in extractor_text

    figure = load_prompt("figure_analyst")
    figure_text = render_prompt(
        figure,
        {"caption": "Fig. 2: Caption", "image_path": "figures/sample.png"},
    )
    assert "Plain text." in figure_text
    assert "figures/sample.png" in figure_text

    shared = {
        "group": "E",
        "field": "direction",
        "field_description": "Evidence direction.",
        "value_json": '"supports"',
        "status": "reported",
    }
    support_text = render_prompt(
        "support_check",
        shared,
        repeats={"quotes": [{"page": "201", "section": "Results", "quote": "Supports."}]},
    )
    assert "- p.201 Results: Supports." in support_text
    judge_text = render_prompt(
        "judge",
        shared,
        repeats={
            "chunks": [
                {
                    "page": "201",
                    "section": "Results",
                    "chunk_body": "The full passage.",
                }
            ]
        },
        default_repeat="chunks",
    )
    assert '<passage page="201" section="Results">The full passage.</passage>' in judge_text
    gold_text = render_prompt(
        "gold_compare",
        {
            "group": "E",
            "field": "direction",
            "field_description": "Evidence direction.",
            "gold_value_json": '"supports"',
            "candidate_value_json": '"mixed"',
        },
    )
    assert '<reference>"supports"</reference>' in gold_text
    comparer_text = render_prompt(
        "comparer",
        {"hypothesis": "Canonical statement"},
        repeats={
            "studies": [
                {"doc_id": "sample", "hoce_json_values_and_quotes": '{"H":{}}'}
            ]
        },
        default_repeat="studies",
    )
    assert '<study id="sample">{"H":{}}</study>' in comparer_text
    concept_text = render_prompt(
        "concept_mapper",
        {"hypothesis": "Canonical statement"},
        repeats={
            "terms": [
                {
                    "term_id": "sample:O.disturbance_variable:0",
                    "doc_id": "sample",
                    "field": "O.disturbance_variable",
                    "term_text": "land-use index",
                }
            ]
        },
        default_repeat="terms",
    )
    assert "sample:O.disturbance_variable:0" in concept_text
    assert "land-use index" in concept_text
