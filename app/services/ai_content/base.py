"""Common interface for every AI backend (Ollama now, Gemini or Groq later)."""

from abc import ABC, abstractmethod


class AIProviderError(Exception):
    """Raised when the AI backend is unreachable or returns something unusable."""


class AIProvider(ABC):
    @abstractmethod
    def generate(self, prompt: str, system: str | None = None) -> str:
        """Return the model's text answer for the given prompt."""
