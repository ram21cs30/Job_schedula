"""Canva MCP: generate a brand-new AI image from a text prompt.

This reuses the SAME OAuth login as the REST client (app/services/canva/oauth.py,
app/services/canva/credentials.py) -- no separate app or login needed. The only extra
step is a one-time switch in the Canva developer portal:
Outside Canva > Configuration > Integration methods > turn ON "Canva MCP".

Docs: https://www.canva.dev/docs/apps/mcp/tools/generate-image/
Endpoint: https://api.canva.com/connect/v1/mcp (Streamable HTTP, one call per generation).

No video-generation tool exists here (or anywhere in Canva's API) yet, so there is no
generate_video() in this module. See app/services/canva/generator.py for the fallback order.
"""

import asyncio
import logging

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

logger = logging.getLogger(__name__)

MCP_URL = "https://api.canva.com/connect/v1/mcp"
POLL_ATTEMPTS = 20
POLL_DELAY = 1.5


class McpError(Exception):
    """The MCP call failed, or Canva MCP is not turned on for this app."""


def _result_dict(result) -> dict:
    if result.is_error:
        text = " ".join(getattr(c, "text", "") for c in result.content) or "unknown error"
        raise McpError(f"Canva MCP tool returned an error: {text[:300]}")
    return result.structured_content or {}


async def _generate_image_async(token: str, prompt: str) -> str:
    """Return a Canva media id for the generated image."""
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30.0) as http_client:
        async with streamable_http_client(MCP_URL, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                started = _result_dict(await session.call_tool("generate-image", {"prompt": prompt}))
                job_id = started.get("jobId")
                if not job_id:
                    raise McpError("Canva MCP did not return a job id for generate-image.")

                for _ in range(POLL_ATTEMPTS):
                    body = _result_dict(await session.call_tool("get-generate-image-job", {"jobId": job_id}))
                    status = body.get("status")
                    if status == "SUCCESS":
                        results = body.get("result", {}).get("results") or []
                        if not results:
                            raise McpError("Canva MCP reported success with no image.")
                        return results[0]["id"]
                    if status == "FAILURE":
                        raise McpError(body.get("failureMessage") or body.get("failureType") or "Image generation failed.")
                    await asyncio.sleep(POLL_DELAY)
                raise McpError("Image generation was not ready in time.")


def generate_image(token: str, prompt: str) -> str:
    """Blocking wrapper around the async MCP call. Returns a Canva media id, usable as an
    `asset_id` in an autofill "image" field (see app/services/canva/client.py:autofill)."""
    try:
        return asyncio.run(_generate_image_async(token, prompt))
    except McpError:
        raise
    except Exception as exc:  # the mcp/httpx2 stack raises its own exception types
        raise McpError(
            f"Could not reach Canva MCP ({type(exc).__name__}). "
            "Check that 'Canva MCP' is turned on under Outside Canva > Configuration in the developer portal."
        ) from exc
