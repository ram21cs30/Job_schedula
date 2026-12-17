"""Start the project.

    python run.py all         the app (API + React screens) and the worker together. Open http://127.0.0.1:8000
    python run.py api         only the API and the React screens                http://127.0.0.1:8000
    python run.py worker      only the background tasks: discovery, drafts, scheduling, publishing
    python run.py build       build the React screens (needed once, and after changing frontend code)
    python run.py dev         developer mode: API + React dev server with live reload  http://localhost:5173
    python run.py dashboard   the older Streamlit dashboard (optional)          http://127.0.0.1:8501
    python run.py backup      copy the database into data/backups
    python run.py check       print a health summary of this installation
"""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PYTHON = sys.executable
VENV = ROOT / "venv"
VENV_PYTHON = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def ensure_venv() -> None:
    """The project's packages live in venv/. If you started this with another Python (for example
    plain `python` without activating the venv), run the same command again with the venv Python."""
    inside = Path(sys.prefix).resolve() == VENV.resolve()
    if VENV_PYTHON.is_file() and not inside:
        print(f"Using the project's virtual environment ({VENV_PYTHON}).")
        sys.exit(subprocess.call([str(VENV_PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]]))


def api_command(reload: bool = False) -> list[str]:
    command = [PYTHON, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"]
    return command + ["--reload"] if reload else command


def dashboard_command() -> list[str]:
    return [
        PYTHON, "-m", "streamlit", "run", str(ROOT / "app" / "dashboard" / "streamlit_app.py"),
        "--server.port", "8501", "--server.address", "127.0.0.1", "--server.headless", "true",
    ]  # fmt: skip


def worker_command() -> list[str]:
    return [PYTHON, "-m", "app.worker"]


FRONTEND = ROOT / "frontend"


def npm() -> str:
    return "npm.cmd" if sys.platform == "win32" else "npm"


def frontend_built() -> bool:
    return (FRONTEND / "dist" / "index.html").is_file()


def build_frontend() -> int:
    if not (FRONTEND / "node_modules").is_dir():
        print("Installing the React packages (first time only)...")
        code = subprocess.call([npm(), "install"], cwd=FRONTEND)
        if code:
            return code
    return subprocess.call([npm(), "run", "build"], cwd=FRONTEND)


def run_all(commands: dict[str, list[str]] | None = None, cwds: dict[str, Path] | None = None) -> int:
    """Start several parts. If you press Ctrl+C, the parts started here are stopped."""
    commands = commands or {"api": api_command(), "worker": worker_command()}
    cwds = cwds or {}
    if not frontend_built() and "api" in commands:
        print("The React screens are not built yet. Building them now (about a minute)...")
        if build_frontend():
            print("Build failed. The API still starts, but the screens will not open.")
    children = {name: subprocess.Popen(cmd, cwd=cwds.get(name, ROOT)) for name, cmd in commands.items()}
    print("Started:", ", ".join(children), "- open http://127.0.0.1:8000 - press Ctrl+C to stop all.")
    try:
        while all(child.poll() is None for child in children.values()):
            try:
                children["api"].wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass
        stopped = [name for name, child in children.items() if child.poll() is not None]
        print(f"A part stopped on its own: {stopped}. Stopping the rest.")
    except KeyboardInterrupt:
        print("Stopping...")
    finally:
        for child in children.values():
            if child.poll() is None:
                child.terminate()
        for child in children.values():
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
    return 0


def check() -> int:
    from app.config import get_settings
    from app.database.session import get_engine, get_session
    from app.services import maintenance
    from app.services.ai_content.settings import installed_ollama_models
    from app.services.linkedin import credentials, oauth
    from app.services.media.cards import chromium_available

    settings = get_settings()
    models = installed_ollama_models()
    engine = get_engine()
    print(f"Python        {sys.version.split()[0]}")
    print(f"React screens {'built' if frontend_built() else 'NOT built (python run.py build)'}")
    print(f".env file     {'found' if (ROOT / '.env').is_file() else 'MISSING: run  copy .env.example .env  and put your settings in .env, not in .env.example'}")
    print(f"Database      {settings.database_url}  integrity: {maintenance.integrity_check(engine)}")
    print(f"Ollama        {'running, models: ' + ', '.join(models) if models else 'NOT answering'}")
    print(f"Image cards   {'Chromium ready' if chromium_available() else 'Chromium missing (python -m playwright install chromium)'}")
    print(f"Encryption    {'key set' if settings.token_encryption_key else 'TOKEN_ENCRYPTION_KEY missing (python scripts/generate_key.py)'}")
    print(f"LinkedIn keys {'set' if oauth.is_configured() else 'not set (publishing is manual)'}")
    try:
        with get_session(engine) as session:
            status = credentials.connection_status(session)
        print(f"LinkedIn      {'connected, page ' + str(status.organization_id) if status.connected else 'not connected'}")
    except Exception as exc:
        print(f"LinkedIn      could not check ({type(exc).__name__})")
    print(f"Auto publish  {'ON' if settings.auto_publish_enabled else 'off'}, approval required: {settings.require_approval}")
    return 0


def main() -> int:
    target = sys.argv[1] if len(sys.argv) > 1 else ""
    if target:
        ensure_venv()
    if target == "api":
        return subprocess.call(api_command("--reload" in sys.argv), cwd=ROOT)
    if target == "worker":
        return subprocess.call(worker_command(), cwd=ROOT)
    if target == "dashboard":
        return subprocess.call(dashboard_command(), cwd=ROOT)
    if target == "build":
        return build_frontend()
    if target == "dev":
        return run_all(
            {"api": api_command(reload="--no-reload" not in sys.argv), "react": [npm(), "run", "dev"]},
            {"react": FRONTEND},
        )
    if target == "all":
        return run_all()
    if target == "backup":
        from app.database.session import get_engine
        from app.services import maintenance

        print("Backup saved:", maintenance.backup_database(get_engine()))
        return 0
    if target == "check":
        return check()
    print(__doc__)
    return 1 if target else 0


if __name__ == "__main__":
    sys.exit(main())
