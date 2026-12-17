"""A real server for browser tests.

Starts the real FastAPI app (serving the built React app) in a TEMPORARY folder with its own database,
plus a tiny fake Ollama, so nothing touches your real data/app.db or .env.
"""

import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeOllama:
    """Answers /api/chat and /api/tags like Ollama does, instantly."""

    def __init__(self) -> None:
        self.port = free_port()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep test output quiet
                pass

            def _send(self, payload: dict):
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                self._send({"models": [{"name": "fake-model:1b"}, {"name": "qwen2.5:3b"}]})

            def do_POST(self):
                size = int(self.headers.get("Content-Length", 0))
                request = json.loads(self.rfile.read(size) or b"{}")
                prompt = request["messages"][-1]["content"]
                company = re.search(r"Company: (.+)", prompt)
                title = re.search(r"Job title: (.+)", prompt)
                if company and title:
                    text = f"{company.group(1)} is hiring a {title.group(1)}. Join the team."
                else:
                    text = "Fresh openings this week."
                outer.requests += 1
                self._send({"message": {"role": "assistant", "content": text}})

        self.requests = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()  # refuse new connections, like a stopped Ollama


class FakeMeta:
    """A pretend Meta Graph API: one Page (100) with one Instagram account (200). Remembers every call."""

    TOKEN = "FAKE-META-TOKEN"

    def __init__(self, missing_permission: str | None = "pages_manage_posts") -> None:
        self.port = free_port()
        self.calls: list[tuple[str, str]] = []
        self.missing_permission = missing_permission
        self.fail_publish = False  # make the final Instagram publish call fail with a server error
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _send(self, payload: dict, status: int = 200):
                body = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _route(self):
                path = self.path.split("?")[0].removeprefix("/v27.0")
                size = int(self.headers.get("Content-Length", 0))
                if size:
                    self.rfile.read(size)
                outer.calls.append((self.command, path))
                m = self.command
                if m == "GET" and path == "/me":
                    return self._send({"id": "61597008817176", "name": "Ram"})
                if path == "/me/accounts":
                    return self._send({"data": [{"id": "100", "name": "Demo Page", "instagram_business_account": {"id": "200", "username": "demo_ig"}}]})
                if path in ("/me/assigned_pages", "/me/assigned_instagram_accounts"):
                    return self._send({"data": []})
                if path == "/me/permissions":
                    wanted = ["instagram_basic", "instagram_content_publish", "pages_show_list", "pages_read_engagement", "pages_manage_posts"]
                    return self._send({"data": [{"permission": p, "status": "granted"} for p in wanted if p != outer.missing_permission]})
                if m == "GET" and path == "/100":
                    return self._send({"id": "100", "name": "Demo Page", "access_token": "FAKE-PAGE-TOKEN", "instagram_business_account": {"id": "200", "username": "demo_ig"}})
                if m == "GET" and path == "/200":
                    return self._send({"id": "200", "username": "demo_ig"})
                if path == "/100/photos":
                    return self._send({"id": "555", "post_id": "100_999"})
                if m == "GET" and path == "/555":
                    return self._send({"images": [{"width": 1080, "height": 1080, "source": "https://cdn.test/1080.jpg"}]})
                if m == "DELETE" and path == "/555":
                    return self._send({"success": True})
                if path == "/100/feed":
                    return self._send({"id": "100_321"})
                if path == "/200/media":
                    return self._send({"id": "container1"})
                if m == "GET" and path == "/container1":
                    return self._send({"status_code": "FINISHED"})
                if path == "/200/media_publish":
                    if outer.fail_publish:
                        return self._send({"error": {"code": 2, "message": "Service temporarily unavailable"}}, 500)
                    return self._send({"id": "media1"})
                if m == "GET" and path == "/media1":
                    return self._send({"permalink": "https://www.instagram.com/p/DEMO/"})
                return self._send({"error": {"code": 803, "message": f"unknown path {path}"}}, 404)

            do_GET = do_POST = do_DELETE = _route

        self.server = ThreadingHTTPServer(("127.0.0.1", self.port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def paths(self) -> list[str]:
        return [path for _method, path in self.calls]

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class LiveServer:
    def __init__(self, workdir: Path, *, password: str = "", ollama: FakeOllama | None = None, meta: FakeMeta | None = None) -> None:
        self.workdir = workdir
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.db_path = workdir / "e2e.db"
        self.password = password
        self.ollama = ollama or FakeOllama()
        self._own_ollama = ollama is None
        self.meta = meta
        self.process: subprocess.Popen | None = None
        self.worker: subprocess.Popen | None = None

    def start(self) -> "LiveServer":
        # Only what Windows and Chromium need. Your real .env and settings are not passed on.
        keep = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "COMSPEC")
        env = {k: os.environ[k] for k in keep if k in os.environ}
        env |= {
            "PYTHONPATH": str(ROOT),
            "DATABASE_URL": f"sqlite:///{self.db_path.as_posix()}",
            "OLLAMA_BASE_URL": f"http://127.0.0.1:{self.ollama.port}",
            "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "DASHBOARD_PASSWORD": self.password,
            "BRAND_NAME": "Demo Page",
            "LOG_LEVEL": "WARNING",
        }
        if self.meta:
            env |= {"META_ACCESS_TOKEN": FakeMeta.TOKEN, "META_GRAPH_BASE_URL": f"http://127.0.0.1:{self.meta.port}"}
        self.env = env
        self.log = open(self.workdir / "server.log", "wb")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=self.workdir, env=env, stdout=self.log, stderr=subprocess.STDOUT,
        )
        deadline = time.time() + 40
        while time.time() < deadline:
            if self.process.poll() is not None:
                raise RuntimeError("Server exited early:\n" + (self.workdir / "server.log").read_text(errors="replace")[-2000:])
            try:
                if httpx.get(f"{self.url}/health", timeout=1).status_code == 200:
                    return self
            except httpx.HTTPError:
                time.sleep(0.3)
        raise RuntimeError("Server did not start in time")

    def start_worker(self) -> None:
        """Run the real background worker too (publishes due posts once a minute)."""
        self.worker_log = open(self.workdir / "worker.log", "wb")
        self.worker = subprocess.Popen(
            [sys.executable, "-m", "app.worker"], cwd=self.workdir, env=self.env, stdout=self.worker_log, stderr=subprocess.STDOUT
        )

    def stop(self) -> None:
        for process in (self.worker, self.process):
            if process and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
        if self.worker:
            self.worker_log.close()
        self.log.close()
        if self._own_ollama:
            self.ollama.stop()

    # --- helpers used by tests and screenshots ---

    def api(self, method: str, path: str, **kwargs):
        headers = kwargs.pop("headers", {})
        if self.password:
            headers["X-Password"] = self.password
        return httpx.request(method, f"{self.url}{path}", headers=headers, timeout=60, **kwargs)

    def sql(self, statement: str, *params):
        import sqlite3

        connection = sqlite3.connect(self.db_path)
        try:
            with connection:
                return connection.execute(statement, params).fetchall()
        finally:
            connection.close()
