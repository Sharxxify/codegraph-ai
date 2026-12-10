"""LLM HTTP client supporting local Ollama (default) and OpenAI-compatible BYOK endpoints."""
from __future__ import annotations

import logging
from typing import Optional

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class OllamaClient:
    """HTTP client for local Ollama or an OpenAI-compatible API endpoint."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        timeout: Optional[int] = None,
        provider: Optional[str] = None,
        api_key: Optional[str] = None,
    ) -> None:
        self.provider = (provider or settings.llm_provider or "ollama").strip().lower()
        if self.provider == "openai_compatible":
            self.base_url = (base_url or settings.llm_base_url).rstrip("/")
            self.model = model or settings.llm_model
            self.api_key = api_key if api_key is not None else settings.llm_api_key
        else:
            self.base_url = (base_url or settings.ollama_base_url).rstrip("/")
            self.model = model or settings.ollama_model
            self.api_key = ""
        self.timeout = timeout or settings.ollama_timeout

    def _auth_headers(self) -> dict[str, str]:
        if self.api_key:
            return {"Authorization": f"Bearer {self.api_key}"}
        return {}

    def is_available(self) -> bool:
        """Check if the configured LLM provider and model are reachable."""
        if self.provider == "openai_compatible":
            if not self.base_url or not self.model:
                return False
            try:
                with httpx.Client(timeout=5.0) as client:
                    resp = client.get(f"{self.base_url}/models", headers=self._auth_headers())
                    return resp.status_code < 500
            except Exception as exc:
                logger.warning("OpenAI-compatible endpoint check failed: %s", exc)
                return False

        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                models = [m["name"] for m in resp.json().get("models", [])]
                for m in models:
                    if m == self.model or m.startswith(self.model.split(":")[0]):
                        return True
                logger.warning(
                    "Ollama is running but model '%s' not found. Available: %s",
                    self.model,
                    models,
                )
                return False
        except Exception as exc:
            logger.warning("Ollama unavailable: %s", exc)
            return False

    def generate(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        """
        Send a generation request to the configured LLM provider.

        Returns the response text.
        Raises RuntimeError if the provider is unavailable or returns an error.
        """
        if self.provider == "openai_compatible":
            return self._generate_openai_compatible(prompt, system_prompt)

        payload: dict = {
            "model": self.model,
            "prompt": prompt,
            "stream": False,
        }
        if system_prompt:
            payload["system"] = system_prompt

        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    f"{self.base_url}/api/generate",
                    json=payload,
                )
                resp.raise_for_status()
                data = resp.json()
                return data.get("response", "").strip()
        except httpx.ConnectError:
            raise RuntimeError(
                f"Cannot connect to Ollama at {self.base_url}. "
                "Please ensure Ollama is running: `ollama serve`"
            )
        except httpx.TimeoutException:
            raise RuntimeError(
                f"Ollama request timed out after {self.timeout}s. "
                "Consider reducing the context size or increasing OLLAMA_TIMEOUT."
            )
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Ollama HTTP error {exc.response.status_code}: {exc.response.text[:300]}"
            )
        except Exception as exc:
            raise RuntimeError(f"Ollama generation failed: {exc}") from exc

    def _generate_openai_compatible(self, prompt: str, system_prompt: Optional[str] = None) -> str:
        if not self.base_url or not self.model:
            raise RuntimeError("LLM_BASE_URL and LLM_MODEL must be set when LLM_PROVIDER=openai_compatible.")

        messages: list[dict[str, str]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=self._auth_headers(),
                    json={
                        "model": self.model,
                        "messages": messages,
                        "temperature": 0.1,
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                choices = data.get("choices") or []
                if not choices:
                    raise RuntimeError("LLM response contained no choices.")
                return (choices[0].get("message", {}).get("content") or "").strip()
        except httpx.ConnectError:
            raise RuntimeError(f"Cannot connect to LLM endpoint at {self.base_url}.")
        except httpx.TimeoutException:
            raise RuntimeError(f"LLM request timed out after {self.timeout}s.")
        except httpx.HTTPStatusError as exc:
            raise RuntimeError(f"LLM HTTP error {exc.response.status_code}: {exc.response.text[:300]}")
        except Exception as exc:
            raise RuntimeError(f"LLM generation failed: {exc}") from exc

    def get_available_models(self) -> list[str]:
        """Return list of available model names."""
        try:
            with httpx.Client(timeout=5.0) as client:
                resp = client.get(f"{self.base_url}/api/tags")
                resp.raise_for_status()
                return [m["name"] for m in resp.json().get("models", [])]
        except Exception:
            return []


# Default shared client instance
_default_client: Optional[OllamaClient] = None


def get_ollama_client() -> OllamaClient:
    """FastAPI dependency for the Ollama client."""
    global _default_client
    if _default_client is None:
        _default_client = OllamaClient()
    return _default_client
