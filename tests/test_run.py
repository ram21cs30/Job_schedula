import run


def test_api_command_listens_only_on_this_computer():
    command = run.api_command()
    assert "uvicorn" in command and "app.main:app" in command
    assert command[command.index("--host") + 1] == "127.0.0.1"
    assert "--reload" not in command and "--reload" in run.api_command(reload=True)


def test_dashboard_and_worker_commands():
    assert "streamlit" in run.dashboard_command() and "127.0.0.1" in run.dashboard_command()
    assert run.worker_command()[-1] == "app.worker"


def test_frontend_is_found_next_to_the_project():
    assert run.FRONTEND.name == "frontend" and (run.FRONTEND / "package.json").is_file()
    assert isinstance(run.frontend_built(), bool)


def test_unknown_target_prints_help_and_fails(capsys):
    import sys

    sys.argv = ["run.py", "nonsense"]
    assert run.main() == 1
    assert "python run.py all" in capsys.readouterr().out


def test_no_target_prints_help_and_succeeds(capsys):
    import sys

    sys.argv = ["run.py"]
    assert run.main() == 0
    assert "python run.py build" in capsys.readouterr().out


def test_a_run_from_another_python_switches_to_the_project_venv(monkeypatch):
    import subprocess
    import sys

    calls = []
    monkeypatch.setattr(sys, "prefix", "C:/Python314")  # pretend we are the system Python
    monkeypatch.setattr(subprocess, "call", lambda command: calls.append(command) or 7)
    monkeypatch.setattr(sys, "argv", ["run.py", "all"])
    try:
        run.ensure_venv()
    except SystemExit as exit_:
        assert exit_.code == 7
    assert calls and calls[0][0] == str(run.VENV_PYTHON) and calls[0][-1] == "all"


def test_nothing_happens_when_already_inside_the_venv(monkeypatch):
    import subprocess
    import sys

    monkeypatch.setattr(sys, "prefix", str(run.VENV))
    monkeypatch.setattr(subprocess, "call", lambda command: (_ for _ in ()).throw(AssertionError("must not re-run")))
    run.ensure_venv()  # returns normally
