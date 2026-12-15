from ecoaire.export import _plain_table_quote


def test_johnson_and_kang_table_quotes_export_as_plain_cells():
    quote = "<tr><th>Species</th><td>0.29 ± 0.09</td></tr>"

    assert _plain_table_quote("johnson2008", quote) == "Species | 0.29 ± 0.09"
    assert _plain_table_quote("kang2007", quote) == "Species | 0.29 ± 0.09"


def test_other_quotes_remain_unchanged():
    quote = "<tr><td>0.29</td></tr>"

    assert _plain_table_quote("haase2023", quote) == quote
    assert _plain_table_quote("johnson2008", "A prose quote.") == "A prose quote."
