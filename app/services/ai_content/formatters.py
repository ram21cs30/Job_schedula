"""Make the same post suit different platforms."""

import re


def to_whatsapp(content: str) -> str:
    """WhatsApp bold uses *single stars*. The first line becomes the bold headline.

    WhatsApp groups have no official posting API, so this text is for copy and paste.
    """
    lines = content.strip().splitlines()
    if not lines:
        return ""
    first = lines[0].strip().strip("*")
    lines[0] = f"*{first}*" if first else ""
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def for_platform(content: str, platform: str) -> str:
    if platform == "whatsapp":
        return to_whatsapp(content)
    return content.strip()
