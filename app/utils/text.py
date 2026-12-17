"""Small text helpers."""

import html
import re

from bs4 import BeautifulSoup


def html_to_text(raw: str | None, max_chars: int = 10000) -> str | None:
    """Turn HTML (even HTML that was escaped as '&lt;p&gt;') into clean plain text."""
    if not raw or not raw.strip():
        return None
    if "&lt;" in raw and "<" not in raw:
        raw = html.unescape(raw)
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup(["script", "style"]):
        tag.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for block in soup.find_all(["p", "li", "div", "h1", "h2", "h3", "h4", "ul", "ol"]):
        block.append("\n")
    text = html.unescape(soup.get_text())
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        return None
    if len(text) > max_chars:
        text = text[: max_chars - 3].rsplit(" ", 1)[0] + "..."
    return text
