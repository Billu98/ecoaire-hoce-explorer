"""Score parser outputs on our 3 papers.

Tests (olmOCR-bench style, pass/fail):
  quotes   - each verified H-O-C-E provenance quote (32) appears in the output
             exact: after light normalisation; fuzzy: rapidfuzz partial_ratio >= 95
  captions - figure/table captions survive
  table    - key rows of Johnson Table 1 and Kang Table 3 come out as table rows whose
             numeric cells appear in the right order (row) and in the right column (col)
"""
import csv, glob, html, json, os, re, sys, unicodedata
from pathlib import Path
from rapidfuzz import fuzz
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
PAPERS = ['johnson2008', 'kang2007', 'haase2023']
TOOLS = ['pdftotext', 'docling', 'mineru', 'marker', 'grobid']

CAPTIONS = {
    'johnson2008': ['Best-fit logistic regression models for each freshwater invasive species, as determined by AIC'],
    'kang2007': ['Ranges of overall nutrient input, N and P load, agricultural land area, human population density',
                 'Number of sites with presence (D only or E only), co-occurrence (E and D)'],
    'haase2023': ['Estimated effects of environmental drivers on biodiversity metrics representing community subsets'],
}

# label -> expected numeric cells by data column (None = empty cell)
TABLES = {
    'johnson2008': {
        'Impoundment status': ['0.73', None, '5.70', '2.58', '0.74'],
        'Number of boat landings': ['0.29', '0.20', '1.54', None, '0.19'],
        'Secchi depth': [None, '3.06', '12.73', None, '1.73'],
        'Conductance': ['4.36', '5.50', None, None, None],
    },
    'kang2007': {
        'Basin': ['18', '14', '1', '64', '97'],
        'Michigan': ['4', '5', '0', '30', '39'],
        'Huron': ['4', '6', '0', '16', '26'],
        'Erie': ['5', '0', '0', '9', '14'],
    },
}

def norm(s):
    s = re.sub(r'</?[A-Za-z][^<>]*>', ' ', s)
    s = unicodedata.normalize('NFKC', html.unescape(s))
    s = s.replace('\u2019', "'").replace('\u2018', "'").replace('\u201c', '"').replace('\u201d', '"')
    s = s.replace('\u2013', '-').replace('\u2014', '-').replace('\u2212', '-')
    s = re.sub(r'\$+', ' ', s)
    s = re.sub(r'[*_#`|]', ' ', s)
    s = re.sub(r'-\s*\n\s*', '', s)
    s = re.sub(r'\s+', ' ', s)
    return s.lower().strip()

def quotes(paper):
    out = []
    def walk(o):
        if isinstance(o, dict):
            if 'quote' in o:
                out.append(o['quote'])
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(json.loads((ROOT / 'data' / 'gold' / f'{paper}.json').read_text(encoding='utf-8')))
    return out

def load(tool, paper):
    p = ROOT / 'data' / 'parsed' / tool / (f'{paper}.tei.xml' if tool == 'grobid' else f'{paper}.md')
    return p.read_text(encoding='utf-8') if p.exists() else None

def rows(raw, tool):
    """All table rows as lists of cell strings (markdown pipes, HTML <tr>, TEI <row>)."""
    out = []
    if tool == 'grobid':
        soup = BeautifulSoup(raw, 'xml')
        for r in soup.find_all('row'):
            out.append([c.get_text(' ', strip=True) for c in r.find_all('cell')])
        return out
    for line in raw.splitlines():
        if line.strip().startswith('|') and not re.fullmatch(r'[\s|:\-]+', line):
            out.append([c.strip() for c in line.strip().strip('|').split('|')])
    soup = BeautifulSoup(raw, 'html.parser')
    for tr in soup.find_all('tr'):
        out.append([c.get_text(' ', strip=True) for c in tr.find_all(['td', 'th'])])
    return out

def num(cell):
    m = re.search(r'\d+(?:\.\d+)?', cell.replace('\u2013', '-').replace('\u2212', '-'))
    return m.group(0) if m else None

def table_test(trs, label, expected):
    """row: label and its numbers appear in order inside one table row (cell boundaries ignored).
    col: label in first cell and each expected number in its own correct column."""
    want = [e for e in expected if e]
    row_ok = col_ok = False
    for r in trs:
        joined = ' '.join(r)
        i = joined.lower().find(label.lower())
        if i < 0:
            continue
        nums = re.findall(r'\d+(?:\.\d+)?', joined[i + len(label):])
        it = iter(nums)
        if all(any(w == g for g in it) for w in want):
            row_ok = True
        if label.lower() in r[0].lower() and not num(r[0].lower().replace(label.lower(), '')):
            cells = r[1:]
            if len(cells) >= len(expected) and all(
                    (num(c) == e) if e else (num(c) is None)
                    for c, e in zip(cells[:len(expected)], expected)):
                col_ok = True
    return row_ok, col_ok

def main():
    res, detail = [], []
    for tool in TOOLS:
        for paper in PAPERS:
            raw = load(tool, paper)
            if raw is None:
                res.append(dict(tool=tool, paper=paper, status='missing'))
                continue
            text = BeautifulSoup(raw, 'xml').get_text(' ') if tool == 'grobid' else raw
            n = norm(text)
            qs = quotes(paper)
            qe = qf = 0
            for q in qs:
                nq = norm(q)
                e = nq in n
                f = e or fuzz.partial_ratio(nq, n) >= 95
                qe += e; qf += f
                detail.append(dict(tool=tool, paper=paper, test='quote', item=q[:80], exact=e, fuzzy=f))
            caps = CAPTIONS[paper]
            cp = 0
            for c in caps:
                ok = fuzz.partial_ratio(norm(c), n) >= 95
                cp += ok
                detail.append(dict(tool=tool, paper=paper, test='caption', item=c[:80], exact=ok, fuzzy=ok))
            trs = rows(raw, tool)
            tr_row = tr_col = tn = 0
            for label, exp in TABLES.get(paper, {}).items():
                r_ok, c_ok = table_test(trs, label, exp)
                tn += 1; tr_row += r_ok; tr_col += c_ok
                detail.append(dict(tool=tool, paper=paper, test='table', item=label, exact=c_ok, fuzzy=r_ok))
            res.append(dict(tool=tool, paper=paper, status='ok', quotes_exact=f'{qe}/{len(qs)}',
                            quotes_fuzzy=f'{qf}/{len(qs)}', captions=f'{cp}/{len(caps)}',
                            table_rows_order=f'{tr_row}/{tn}' if tn else '-',
                            table_rows_column=f'{tr_col}/{tn}' if tn else '-',
                            n_table_rows=len(trs), chars=len(text)))
    keys = ['tool', 'paper', 'status', 'quotes_exact', 'quotes_fuzzy', 'captions',
            'table_rows_order', 'table_rows_column', 'n_table_rows', 'chars']
    results = Path(__file__).resolve().parent / 'results'
    results.mkdir(parents=True, exist_ok=True)
    with (results / 'scores.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, keys); w.writeheader(); [w.writerow(r) for r in res]
    with (results / 'scores_detail.csv').open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, ['tool', 'paper', 'test', 'item', 'exact', 'fuzzy']); w.writeheader()
        [w.writerow(r) for r in detail]
    for r in res:
        print(' | '.join(str(r.get(k, '')) for k in keys))

if __name__ == '__main__':
    main()
