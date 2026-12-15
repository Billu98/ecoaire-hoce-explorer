import re

from ecoaire.chunk import serialize_table_row
from ecoaire.ingest import journal_page, make_block_id, parse_html_table, table_grid
from ecoaire.normalize import norm
from ecoaire.retrieve import rrf


def test_norm_matches_parser_benchmark_normalizer():
    assert norm("<p>“Café’s 12–14”</p>") == '"café\'s 12-14"'
    assert norm("inter-\nannual") == "interannual"


def test_rrf_fuses_rankings_with_one_based_ranks():
    result = rrf([["a", "b"], ["b", "c"]])
    assert result[0] == ("b", 1 / 62 + 1 / 61)
    assert result[1:] == [("a", 1 / 61), ("c", 1 / 62)]


def test_html_table_preserves_empty_middle_cells():
    html = (
        "<table><tr><th>Species</th><th>Disturbed</th><th>Control</th></tr>"
        "<tr><td>Taxon A</td><td></td><td>1.2</td></tr></table>"
    )
    assert parse_html_table(html) == [
        ["Species", "Disturbed", "Control"],
        ["Taxon A", "", "1.2"],
    ]
    assert table_grid(html) == {
        "header": ["Species", "Disturbed", "Control"],
        "rows": [["Taxon A", "", "1.2"]],
    }


def test_table_row_serialization_skips_empty_cells():
    grid = {
        "header": ["Species", "Disturbed", "Control"],
        "rows": [["Taxon A", "", "1.2"]],
    }
    assert serialize_table_row(
        grid, grid["rows"][0], "Table 1. Stressor levels. Additional notes."
    ) == "Table 1. Stressor levels. | Row Taxon A: Species=Taxon A; Control=1.2"


def test_block_id_and_journal_page_offset():
    assert make_block_id("kang2007", 7, 12) == "kang2007:p7:b012"
    assert re.fullmatch(r"kang2007:p7:b\d{3}", make_block_id("kang2007", 7, 12))
    assert journal_page(7, 194) == 201
