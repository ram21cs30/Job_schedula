"""Ollama backend. Talks to the local Ollama server over HTTP."""

import logging

import httpx

from app.services.ai_content.base import AIProvider, AIProviderError

logger = logging.getLogger(__name__)


class OllamaProvider(AIProvider):
    def __init__(
        self,
        base_url: str,
        model: str,
        timeout: float = 300.0,
        max_tokens: int = 450,
        temperature: float = 0.7,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.temperature = temperature

    def generate(self, prompt: str, system: str | None = None) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.temperature,
                "num_predict": self.max_tokens,
            },
        }

        logger.info("Ollama request: model=%s", self.model)
        try:
            response = httpx.post(
                f"{self.base_url}/api/chat", json=payload, timeout=self.timeout
            )
            response.raise_for_status()
        except httpx.ConnectError as exc:
            raise AIProviderError(
                f"Cannot reach Ollama at {self.base_url}. Is Ollama running?"
            ) from exc
        except httpx.TimeoutException as exc:
            raise AIProviderError("Ollama took too long to answer.") from exc
        except httpx.HTTPStatusError as exc:
            raise AIProviderError(
                f"Ollama returned {exc.response.status_code}: {exc.response.text[:200]}"
            ) from exc

        text = response.json().get("message", {}).get("content", "").strip()
        if not text:
            raise AIProviderError("Ollama returned an empty answer.")
        return text
