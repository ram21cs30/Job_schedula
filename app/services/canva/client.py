"""Canva REST client: upload an asset, autofill a Brand Template, export the result.

Docs: https://www.canva.dev/docs/connect/api-reference/
Every write is an async job: POST starts it ({"job": {"id", "status": "in_progress"}}),
then GET .../{id} is polled until status is "success" or "failed".
"""

import base64
import logging
import time
from pathlib import Path

import httpx

from app.utils.http_client import new_client

logger = logging.getLogger(__name__)

BASE = "https://api.canva.com/rest/v1"
sleep = time.sleep  # tests replace this
POLL_ATTEMPTS = 20
POLL_DELAY = 1.5


class CanvaAPIError(Exception):
    """A Canva call failed."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


def _describe(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        body = {}
    detail = str(body.get("error", {}).get("message") or body.get("message") or "")[:200]
    hints = {401: "The saved login is no longer valid. Log in to Canva again.", 429: "Canva says too many requests."}
    hint = hints.get(response.status_code, "")
    return " ".join(p for p in (f"Canva answered {response.status_code}.", hint, detail) if p)


class CanvaClient:
    def __init__(self, access_token: str, client: httpx.Client | None = None) -> None:
        self._token = access_token
        self._client = client or new_client()

    def _headers(self, **extra) -> dict:
        return {"Authorization": f"Bearer {self._token}", **extra}

    def _poll(self, path: str, label: str) -> dict:
        for _ in range(POLL_ATTEMPTS):
            try:
                response = self._client.get(f"{BASE}{path}", headers=self._headers(), timeout=20.0)
            except httpx.HTTPError as exc:
                raise CanvaAPIError(f"Could not reach Canva ({type(exc).__name__}).", retryable=True) from exc
            if response.status_code != 200:
                raise CanvaAPIError(_describe(response))
            job = response.json().get("job", {})
            status = job.get("status")
            if status == "success":
                return job
            if status == "failed":
                error = job.get("error", {})
                raise CanvaAPIError(f"{label} failed: {error.get('message') or error.get('code')}")
            sleep(POLL_DELAY)
        raise CanvaAPIError(f"{label} was not ready in time.", retryable=True)

    # ---------- assets ----------

    def upload_asset(self, path: str | Path) -> str:
        """Upload an image or video file and return its asset id."""
        path = Path(path)
        data = path.read_bytes()
        name = path.name[:50]
        metadata = '{"name_base64":"' + base64.b64encode(name.encode()).decode() + '"}'
        try:
            response = self._client.post(
                f"{BASE}/asset-uploads", content=data, timeout=60.0,
                headers=self._headers(**{"Content-Type": "application/octet-stream", "Asset-Upload-Metadata": metadata}),
            )  # fmt: skip
        except httpx.HTTPError as exc:
            raise CanvaAPIError(f"Asset upload failed ({type(exc).__name__}).", retryable=True) from exc
        if response.status_code not in (200, 201):
            raise CanvaAPIError(_describe(response))
        job_id = response.json()["job"]["id"]
        job = self._poll(f"/asset-uploads/{job_id}", "Asset upload")
        return job["asset"]["id"]

    # ---------- brand templates ----------

    def list_brand_templates(self, query: str | None = None) -> list[dict]:
        """Brand Templates this login can see: [{"id", "title", "view_url", ...}, ...].
        Use this instead of guessing an id from a Canva web URL."""
        found: list[dict] = []
        continuation: str | None = None
        while True:
            params = {"limit": 100}
            if query:
                params["query"] = query
            if continuation:
                params["continuation"] = continuation
            try:
                response = self._client.get(f"{BASE}/brand-templates", params=params, headers=self._headers(), timeout=20.0)
            except httpx.HTTPError as exc:
                raise CanvaAPIError(f"Could not reach Canva ({type(exc).__name__}).", retryable=True) from exc
            if response.status_code != 200:
                raise CanvaAPIError(_describe(response))
            body = response.json()
            found.extend(body.get("items", []))
            continuation = body.get("continuation")
            if not continuation:
                return found

    # ---------- autofill ----------

    def autofill(self, brand_template_id: str, data: dict) -> str:
        """Fill the template's placeholders and return the new design's id.

        `data` keys are the field names set in the Brand Template, e.g.
        {"title": {"type": "text", "text": "..."}, "photo": {"type": "image", "asset_id": "..."}}.
        """
        body = {"brand_template_id": brand_template_id, "data": data}
        try:
            response = self._client.post(
                f"{BASE}/autofills", json=body, headers=self._headers(**{"Content-Type": "application/json"}), timeout=30.0
            )
        except httpx.HTTPError as exc:
            raise CanvaAPIError(f"Could not reach Canva ({type(exc).__name__}).", retryable=True) from exc
        if response.status_code not in (200, 201):
            raise CanvaAPIError(_describe(response))
        job_id = response.json()["job"]["id"]
        job = self._poll(f"/autofills/{job_id}", "Autofill")
        return job["result"]["design"]["id"]

    # ---------- export ----------

    def export(self, design_id: str, fmt: dict) -> list[str]:
        """Export a design. `fmt` is e.g. {"type": "png"} or {"type": "mp4", "quality": "horizontal_1080p"}.
        Returns one download URL per page, valid for 24 hours."""
        body = {"design_id": design_id, "format": fmt}
        try:
            response = self._client.post(
                f"{BASE}/exports", json=body, headers=self._headers(**{"Content-Type": "application/json"}), timeout=30.0
            )
        except httpx.HTTPError as exc:
            raise CanvaAPIError(f"Could not reach Canva ({type(exc).__name__}).", retryable=True) from exc
        if response.status_code not in (200, 201):
            raise CanvaAPIError(_describe(response))
        job_id = response.json()["job"]["id"]
        job = self._poll(f"/exports/{job_id}", "Export")
        return job["urls"]

    def download(self, url: str, dest: str | Path) -> Path:
        dest = Path(dest)
        try:
            response = self._client.get(url, timeout=60.0)
        except httpx.HTTPError as exc:
            raise CanvaAPIError(f"Could not download the export ({type(exc).__name__}).", retryable=True) from exc
        if response.status_code != 200:
            raise CanvaAPIError(f"Download answered {response.status_code}.")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(response.content)
        return dest
