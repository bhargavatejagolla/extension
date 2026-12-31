from dataclasses import dataclass
from typing import Any
import httpx


class AIProviderError(Exception):
    def __init__(self, provider: str, model: str, status_code: int | None, detail: str):
        self.provider = provider
        self.model = model
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"[{provider}:{model}] ({status_code}) {detail}")


@dataclass
class AIResponse:
    provider: str
    model: str
    content: str
    usage: dict[str, Any] | None = None


async def call_openai_compatible(
    *,
    provider: str,
    base_url: str,
    api_key: str,
    model: str,
    messages: list[dict[str, str]],
    temperature: float = 0.2,
    max_tokens: int = 1200,
    extra_headers: dict[str, str] | None = None,
    extra_payload: dict[str, Any] | None = None,
    timeout: float = 45.0,
) -> AIResponse:
    if not api_key:
        raise AIProviderError(provider, model, None, "API key is not configured")

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if extra_headers:
        headers.update(extra_headers)

    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if extra_payload:
        payload.update(extra_payload)

    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            resp = await client.post(base_url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise AIProviderError(provider, model, None, f"Network error: {exc}") from exc

    if resp.status_code >= 400:
        raise AIProviderError(provider, model, resp.status_code, resp.text[:400])

    data = resp.json()
    choices = data.get("choices") or []
    if not choices:
        raise AIProviderError(provider, model, resp.status_code, "Empty choices in response")

    content = ((choices[0].get("message") or {}).get("content") or "").strip()
    if not content:
        raise AIProviderError(provider, model, resp.status_code, "Empty content in response")
    return AIResponse(
        provider=provider,
        model=data.get("model") or model,
        content=content,
        usage=data.get("usage"),
    )
