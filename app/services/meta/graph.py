"""Small client for Meta's Graph API (Instagram and Facebook). Official API only.

Docs: https://developers.facebook.com/docs/instagram-platform/content-publishing
The access token is sent as a form or query value and is never logged or put in an error message.
"""

import hashlib
import hmac
import logging

import httpx

from app.config import get_settings
from app.utils.http_client import new_client

logger = logging.getLogger(__name__)

# Meta error codes that mean "slow down". Nothing was created, so a retry is safe.
RATE_LIMIT_CODES = {4, 17, 32, 613, 80001, 80002, 80003, 80004, 80005, 80006, 80008, 80009, 80014}
TOKEN_CODES = {190, 102}
PERMISSION_CODES = {10, 200, 299}


class GraphError(Exception):
    """A Graph call failed.

    kind 'api'      Meta answered with an error.
    kind 'not_sent' the request never reached Meta (connection failed), so nothing was created.
    kind 'unknown'  the connection broke after sending, so we cannot know what happened.
    """

    def __init__(self, message: str, *, status: int = 0, code: int | None = None, kind: str = "api") -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.kind = kind

    @property
    def rate_limited(self) -> bool:
        return self.status == 429 or self.code in RATE_LIMIT_CODES

    @property
    def server_side(self) -> bool:
        return self.kind == "api" and self.status >= 500

    @property
    def permanent(self) -> bool:
        """Retrying cannot help (bad token, missing permission, bad input)."""
        return self.kind == "api" and not self.rate_limited and not self.server_side


def explain(status: int, error: dict) -> str:
    code = error.get("code")
    message = str(error.get("message", ""))[:300]
    if code in TOKEN_CODES:
        hint = "The Meta token is invalid or expired. Make a new token in Business Settings and put it in META_ACCESS_TOKEN in .env."
    elif code in PERMISSION_CODES:
        hint = (
            "A permission is missing. The token needs instagram_basic, instagram_content_publish, pages_show_list, "
            "pages_read_engagement and pages_manage_posts, and the Page and Instagram account must be assigned to the system user."
        )
    elif code in RATE_LIMIT_CODES or status == 429:
        hint = "Meta says too many requests."
    else:
        hint = ""
    return " ".join(part for part in (f"Meta answered {status}.", hint, message) if part)


class GraphClient:
    def __init__(self, token: str, http: httpx.Client | None = None, *, version: str | None = None) -> None:
        settings = get_settings()
        self._token = token
        self._secret = settings.meta_app_secret
        self._base = f"{settings.meta_graph_base_url.rstrip('/')}/{version or settings.meta_api_version}"
        self._http = http or new_client()

    def _auth(self, token: str | None) -> dict:
        value = token or self._token
        auth = {"access_token": value}
        if self._secret:  # needed when the app has "Require App Secret" turned on
            auth["appsecret_proof"] = hmac.new(self._secret.encode(), value.encode(), hashlib.sha256).hexdigest()
        return auth

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict | None = None,
        data: dict | None = None,
        files: dict | None = None,
        token: str | None = None,
        timeout: float = 30.0,
    ) -> dict:
        url = f"{self._base}/{path.lstrip('/')}"
        auth = self._auth(token)
        kwargs: dict = {"timeout": timeout}
        if method == "GET":
            kwargs["params"] = {**(params or {}), **auth}
        else:
            kwargs["params"] = params or {}
            kwargs["data"] = {**(data or {}), **auth}
            if files:
                kwargs["files"] = files
        try:
            response = self._http.request(method, url, **kwargs)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise GraphError(f"Could not connect to Meta ({type(exc).__name__}).", kind="not_sent") from exc
        except httpx.HTTPError as exc:
            raise GraphError(
                f"The connection to Meta broke after sending ({type(exc).__name__}).", kind="unknown"
            ) from exc

        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code >= 400 or (isinstance(body, dict) and "error" in body):
            error = body.get("error", {}) if isinstance(body, dict) else {}
            raise GraphError(
                explain(response.status_code, error), status=response.status_code or 400, code=error.get("code")
            )
        return body if isinstance(body, dict) else {}

    def get(self, path: str, params: dict | None = None, *, token: str | None = None) -> dict:
        return self.request("GET", path, params=params, token=token)

    def post(self, path: str, data: dict | None = None, *, files: dict | None = None, token: str | None = None, timeout: float = 60.0) -> dict:
        return self.request("POST", path, data=data, files=files, token=token, timeout=timeout)

    def delete(self, path: str, *, token: str | None = None) -> dict:
        return self.request("DELETE", path, token=token)
