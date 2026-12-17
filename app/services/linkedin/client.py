"""LinkedIn REST client (official API, version header required).

Posts API:  https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/posts-api
Images API: https://learn.microsoft.com/en-us/linkedin/marketing/community-management/shares/images-api
"""

import logging
import time
from pathlib import Path
from urllib.parse import quote

import httpx

from app.services.linkedin.text import to_little_text
from app.services.publishers.base import PublishResult
from app.utils.http_client import new_client

logger = logging.getLogger(__name__)

BASE = "https://api.linkedin.com"
sleep = time.sleep  # tests replace this
IMAGE_POLLS = 8


class LinkedInAPIError(Exception):
    """A LinkedIn call failed before any post was created."""

    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


def describe_error(response: httpx.Response) -> str:
    """A short, safe explanation for an error answer."""
    try:
        detail = str(response.json().get("message", ""))[:200]
    except ValueError:
        detail = ""
    hints = {
        401: "The saved login is no longer valid. Log in to LinkedIn again.",
        403: "Access denied. Check that your app is approved for w_organization_social and that you "
        "are an administrator of the Page.",
        429: "LinkedIn says too many requests.",
    }
    hint = hints.get(response.status_code, "")
    return " ".join(p for p in (f"LinkedIn answered {response.status_code}.", hint, detail) if p)


class LinkedInClient:
    def __init__(self, access_token: str, version: str, client: httpx.Client | None = None) -> None:
        self._token = access_token
        self._version = version
        self._client = client or new_client()

    def _headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self._token}",
            "Linkedin-Version": self._version,
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }

    # ---------- organizations ----------

    def list_admin_organizations(self) -> list[str]:
        """Numeric ids of Pages where this login is an approved administrator."""
        try:
            response = self._client.get(
                f"{BASE}/rest/organizationAcls",
                params={"q": "roleAssignee", "role": "ADMINISTRATOR", "state": "APPROVED"},
                headers=self._headers(), timeout=20.0,
            )  # fmt: skip
        except httpx.HTTPError as exc:
            raise LinkedInAPIError(f"Could not reach LinkedIn ({type(exc).__name__}).", retryable=True) from exc
        if response.status_code != 200:
            raise LinkedInAPIError(describe_error(response))
        ids = []
        for element in response.json().get("elements", []):
            urn = element.get("organization", "")
            if urn.startswith("urn:li:organization:"):
                ids.append(urn.rsplit(":", 1)[1])
        return ids

    # ---------- analytics ----------

    def get_share_statistics(self, org_id: str, post_urns: list[str]) -> dict[str, dict]:
        """Organic numbers per post: {urn: {impressionCount, clickCount, likeCount, ...}}.

        Docs: .../organizations/share-statistics. Needs an analytics scope and the Page
        administrator role. Posts LinkedIn returns no row for are simply missing here.
        """
        found: dict[str, dict] = {}
        for kind, param in ((":share:", "shares"), (":ugcPost:", "ugcPosts")):
            urns = [u for u in post_urns if kind in u]
            if not urns:
                continue
            listed = ",".join(quote(u, safe="") for u in urns)
            url = (
                f"{BASE}/rest/organizationalEntityShareStatistics?q=organizationalEntity"
                f"&organizationalEntity={quote(f'urn:li:organization:{org_id}', safe='')}&{param}=List({listed})"
            )
            try:
                response = self._client.get(url, headers=self._headers(), timeout=30.0)
            except httpx.HTTPError as exc:
                raise LinkedInAPIError(f"Could not reach LinkedIn ({type(exc).__name__}).", retryable=True) from exc
            if response.status_code != 200:
                raise LinkedInAPIError(
                    describe_error(response) + " Analytics needs r_organization_social or rw_organization_admin."
                )
            for element in response.json().get("elements", []):
                urn = element.get("share") or element.get("ugcPost")
                if urn:
                    found[urn] = element.get("totalShareStatistics") or element
        return found

    # ---------- images ----------

    def upload_image(self, owner_urn: str, path: str) -> str:
        """Upload a PNG or JPG and return its image URN. Nothing is posted yet."""
        data = Path(path).read_bytes()
        try:
            init = self._client.post(
                f"{BASE}/rest/images", params={"action": "initializeUpload"},
                json={"initializeUploadRequest": {"owner": owner_urn}},
                headers=self._headers(), timeout=30.0,
            )  # fmt: skip
            if init.status_code not in (200, 201):
                raise LinkedInAPIError(describe_error(init), retryable=init.status_code in (429, 500, 502, 503, 504))
            value = init.json()["value"]
            upload_url, image_urn = value["uploadUrl"], value["image"]

            put = self._client.put(
                upload_url, content=data, timeout=60.0,
                headers={"Authorization": f"Bearer {self._token}", "Content-Type": "application/octet-stream"},
            )  # fmt: skip
            if put.status_code >= 300:
                raise LinkedInAPIError(f"Image upload answered {put.status_code}.", retryable=put.status_code >= 500)

            for _ in range(IMAGE_POLLS):  # wait until LinkedIn has processed the image
                status = self._client.get(
                    f"{BASE}/rest/images/{quote(image_urn, safe='')}",
                    headers=self._headers(), timeout=20.0,
                )  # fmt: skip
                state = status.json().get("status") if status.status_code == 200 else None
                if state == "AVAILABLE":
                    return image_urn
                if state == "PROCESSING_FAILED":
                    raise LinkedInAPIError("LinkedIn could not process the image.")
                sleep(1.5)
            raise LinkedInAPIError("The image was not ready in time.", retryable=True)
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            raise LinkedInAPIError(f"Image upload failed ({type(exc).__name__}).", retryable=True) from exc

    # ---------- posts ----------

    def create_post(
        self, org_id: str, text: str, image_urn: str | None = None, alt: str | None = None
    ) -> PublishResult:
        body = {
            "author": f"urn:li:organization:{org_id}",
            "commentary": to_little_text(text),
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        if image_urn:
            media = {"id": image_urn}
            if alt:
                media["altText"] = alt[:300]
            body["content"] = {"media": media}

        try:
            response = self._client.post(f"{BASE}/rest/posts", json=body, headers=self._headers(), timeout=30.0)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            # The request never reached LinkedIn, so no post exists and a retry is safe.
            return PublishResult(ok=False, error=f"Could not connect to LinkedIn ({type(exc).__name__}).", retryable=True)
        except httpx.HTTPError as exc:
            # The request may have been sent. The post might exist, so do not retry by itself.
            return PublishResult(
                ok=False, outcome_unknown=True,
                error=f"The connection broke after sending ({type(exc).__name__}). The post may be live. Check your Page.",
            )  # fmt: skip

        if response.status_code == 201:
            urn = response.headers.get("x-restli-id")
            return PublishResult(
                ok=True,
                external_id=urn,
                url=f"https://www.linkedin.com/feed/update/{urn}/" if urn else None,
            )
        message = describe_error(response)
        if response.status_code == 429:
            return PublishResult(ok=False, error=message, retryable=True)
        if response.status_code >= 500 or response.status_code == 409:
            return PublishResult(
                ok=False, outcome_unknown=True,
                error=message + " The post may be live. Check your Page before retrying.",
            )  # fmt: skip
        return PublishResult(ok=False, error=message)
