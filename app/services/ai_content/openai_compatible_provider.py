"""Backend for any provider that speaks the OpenAI chat-completions format (Groq, OpenRouter ...)."""

import logging

import httpx

from app.services.ai_content.base import AIProvider, AIProviderError

logger = logging.getLogger(__name__)


class OpenAICompatibleProvider(AIProvider):
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 120.0,
        max_tokens: int = 900,
        temperature: float = 0.7,
        label: str = "The AI provider",
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.temperature = temperature
        self.label = label

    def generate(self, prompt: str, system: str | None = None) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})

        payload = {
            "model": self.model,
            "messages": messages,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
        }

        logger.info("%s request: model=%s", self.label, self.model)
        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers={"Authorization": f"Bearer {self.api_key}"},
                timeout=self.timeout,
            )
            response.raise_for_status()
        except httpx.ConnectError as exc:
            raise AIProviderError(f"Cannot reach {self.label} at {self.base_url}.") from exc
        except httpx.TimeoutException as exc:
            raise AIProviderError(f"{self.label} took too long to answer.") from exc
        except httpx.HTTPStatusError as exc:
            raise AIProviderError(
                f"{self.label} returned {exc.response.status_code}: {exc.response.text[:200]}"
            ) from exc

        try:
            content = response.json()["choices"][0]["message"]["content"]
        except (KeyError, IndexError, ValueError) as exc:
            raise AIProviderError(f"{self.label} returned an answer we could not read.") from exc
        text = (content or "").strip()
        if not text:
            raise AIProviderError(
                f"{self.label} returned an empty answer (model '{self.model}' may have run out of "
                "tokens thinking). Try again, or pick a different free model in Settings."
            )
        return text
