"""Prepare post text for the LinkedIn Posts API.

The `commentary` field uses LinkedIn's "little text format". Per the official docs, every reserved
character must be escaped with a backslash, even when it is not used as formatting:
    | { } @ [ ] ( ) < > # \\ * _ ~
The one exception here is a hashtag such as #Hiring, which LinkedIn accepts as plain text.
"""

import re

RESERVED = set("|{}@[]()<>#\\*_~")
HASHTAG = re.compile(r"(?<![\w#\\])#[A-Za-z0-9]+")


def to_little_text(text: str) -> str:
    out: list[str] = []
    position = 0
    for match in HASHTAG.finditer(text):
        out.append(_escape(text[position : match.start()]))
        out.append(match.group())  # a hashtag stays as it is
        position = match.end()
    out.append(_escape(text[position:]))
    return "".join(out)


def _escape(chunk: str) -> str:
    return "".join("\\" + ch if ch in RESERVED else ch for ch in chunk)
