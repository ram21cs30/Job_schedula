"""Logging setup. Logs go to the console and to logs/app.log. Never log secrets."""

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.config import get_settings

LOG_DIR = Path("logs")

# Secrets that can appear inside a logged web address or message. Replaced before anything is written.
SECRET_PATTERNS = [
    (re.compile(r"(access_token|appsecret_proof|client_secret|refresh_token|code)=[^&\s\"']+", re.IGNORECASE), r"\1=[hidden]"),
    (re.compile(r"/bot\d+:[\w-]+"), "/bot[hidden]"),
    (re.compile(r"(Bearer )[\w.~+/=-]+", re.IGNORECASE), r"\1[hidden]"),
    (re.compile(r"\bEAA[A-Za-z0-9]{20,}"), "[hidden]"),  # Meta access tokens start with EAA
]


def redact(text: str) -> str:
    for pattern, replacement in SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RedactingFormatter(logging.Formatter):
    """Defence in depth: whatever a library logs, secrets never reach the screen or the log file."""

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record))


def setup_logging() -> None:
    settings = get_settings()
    LOG_DIR.mkdir(exist_ok=True)

    fmt = RedactingFormatter("%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    for noisy in ("httpx", "httpcore"):  # they log every web address in full, which can include tokens
        logging.getLogger(noisy).setLevel(logging.WARNING)
    root = logging.getLogger()
    root.setLevel(settings.log_level.upper())

    if root.handlers:  # already configured, avoid duplicate lines
        return

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(console)

    file_handler = RotatingFileHandler(
        LOG_DIR / "app.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    root.addHandler(file_handler)
