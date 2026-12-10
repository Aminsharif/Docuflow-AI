"""Shared OpenAI chat-completions HTTP client."""

from typing import Any

import httpx

from app.core.config import Settings
from app.extraction.errors import ProviderError, ProviderNotConfiguredError


class OpenAIHTTPClient:
    """Minimal async JSON client; no SDK coupling and no document logging."""

    def __init__(
        self,
        settings: Settings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not settings.openai_api_key or not settings.openai_model:
            raise ProviderNotConfiguredError()
        self.model = settings.openai_model
        self._api_key = settings.openai_api_key
        self._base_url = settings.openai_base_url.rstrip("/")
        self._timeout = settings.ai_timeout_seconds
        self._transport = transport

    async def chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        body = {"model": self.model, **payload}
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                timeout=self._timeout,
                transport=self._transport,
            ) as client:
                response = await client.post("/chat/completions", json=body, headers=headers)
        except httpx.TimeoutException as exc:
            raise ProviderError(
                "provider_timeout",
                "The AI provider timed out.",
                retryable=True,
            ) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(
                "provider_unavailable",
                "The AI provider could not be reached.",
                retryable=True,
            ) from exc

        if response.status_code == 429 or response.status_code >= 500:
            raise ProviderError(
                "provider_unavailable",
                "The AI provider is temporarily unavailable.",
                retryable=True,
            )
        if response.status_code >= 400:
            raise ProviderError(
                "provider_rejected_request",
                "The AI provider rejected the request.",
                retryable=False,
            )

        try:
            data = response.json()
        except ValueError as exc:
            raise ProviderError(
                "invalid_provider_response",
                "The AI provider returned an invalid response.",
            ) from exc
        if not isinstance(data, dict):
            raise ProviderError(
                "invalid_provider_response",
                "The AI provider returned an invalid response.",
            )
        return data


def message_content(data: dict[str, Any]) -> str:
    choices = data.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ProviderError(
            "invalid_provider_response",
            "The AI provider returned no choices.",
        )
    first = choices[0]
    if not isinstance(first, dict):
        raise ProviderError(
            "invalid_provider_response",
            "The AI provider returned an invalid response.",
        )
    message = first.get("message")
    if not isinstance(message, dict):
        raise ProviderError(
            "invalid_provider_response",
            "The AI provider returned an invalid response.",
        )
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ProviderError(
            "invalid_provider_response",
            "The AI provider returned empty content.",
        )
    return content.strip()
