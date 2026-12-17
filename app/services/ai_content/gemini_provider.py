"""Backend for Google's Gemini API (generativelanguage.googleapis.com)."""

import logging

import httpx

from app.services.ai_content.base import AIProvider, AIProviderError

logger = logging.getLogger(__name__)

BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class GeminiProvider(AIProvider):
    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 120.0,
        max_tokens: int = 450,
        temperature: float = 0.7,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.temperature = temperature

    def generate(self, prompt: str, system: str | None = None) -> str:
        payload: dict = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {
                "temperature": self.temperature,
                "maxOutputTokens": self.max_tokens,
            },
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}

        logger.info("Gemini request: model=%s", self.model)
        try:
            response = httpx.post(
                f"{BASE_URL}/models/{self.model}:generateContent",
                json=payload,
                headers={"x-goog-api-key": self.api_key},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except httpx.ConnectError as exc:
            raise AIProviderError("Cannot reach Gemini.") from exc
        except httpx.TimeoutException as exc:
            raise AIProviderError("Gemini took too long to answer.") from exc
        except httpx.HTTPStatusError as exc:
            raise AIProviderError(f"Gemini returned {exc.response.status_code}: {exc.response.text[:200]}") from exc

        try:
            text = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
        except (KeyError, IndexError, ValueError) as exc:
            raise AIProviderError("Gemini returned an answer we could not read.") from exc
        if not text:
            raise AIProviderError("Gemini returned an empty answer.")
        return text
