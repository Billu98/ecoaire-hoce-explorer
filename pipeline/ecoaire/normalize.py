import html
import re
import unicodedata


def norm(text: str) -> str:
    text = re.sub(r"</?[A-Za-z][^<>]*>", " ", text)
    text = unicodedata.normalize("NFKC", html.unescape(text))
    text = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    text = text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    text = re.sub(r"\$+", " ", text)
    text = re.sub(r"[*_#`|]", " ", text)
    text = re.sub(r"-\s*\n\s*", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.lower().strip()
