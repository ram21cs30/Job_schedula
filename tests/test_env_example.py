"""`.env.example` is a template that is meant to be committed to git. It must never hold a real secret."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET_WORDS = ("TOKEN", "SECRET", "KEY", "PASSWORD")


def test_env_example_has_no_real_secrets():
    leaked = []
    for line in (ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.partition("=")
        if any(word in name for word in SECRET_WORDS) and value.strip():
            leaked.append(name)  # only the NAME is reported, never the value
    assert not leaked, (
        f"These keys in .env.example have a value: {leaked}. Move the value into .env (which git ignores) "
        "and leave it empty in .env.example. If it was ever shared, revoke the token and make a new one."
    )


def test_real_env_file_is_ignored_by_git():
    assert ".env" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
