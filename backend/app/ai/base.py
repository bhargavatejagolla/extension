import asyncio
from dataclasses import dataclass
import logging
import random
import time
from typing import Any
import httpx

logger = logging.getLogger("applypilot.ai")

TRANSIENT_STATUS_CODES = {429, 500, 502, 503, 504}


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
    latency_ms: int = 0
    usage: dict[str, Any] | None = None


def extract_message_text(message: dict[str, Any] | None) -> str:
    if not message:
        return ""
    raw = message.get("content")
    if isinstance(raw, str):
        return raw.strip()
    if isinstance(raw, list):
        parts: list[str] = []
        for item in raw:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
        return "\n".join(p for p in parts if p).strip()
    return ""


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
    timeout: float = 25.0,
    max_retries: int = 1,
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

    last_exc: AIProviderError | None = None
    for attempt in range(max_retries + 1):
        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(base_url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            latency_ms = int((time.perf_counter() - started) * 1000)
            logger.warning("AI network error provider=%s model=%s latency_ms=%d", provider, model, latency_ms)
            last_exc = AIProviderError(provider, model, None, f"Network error: {exc}")
            if attempt < max_retries:
                await asyncio.sleep(0.4 * (2**attempt) + random.uniform(0, 0.2))
                continue
            raise last_exc from exc

        latency_ms = int((time.perf_counter() - started) * 1000)
        if resp.status_code >= 400:
            logger.warning(
                "AI error provider=%s model=%s status=%d latency_ms=%d",
                provider,
                model,
                resp.status_code,
                latency_ms,
            )
            last_exc = AIProviderError(provider, model, resp.status_code, resp.text[:350])
            if resp.status_code in TRANSIENT_STATUS_CODES and attempt < max_retries:
                retry_after = resp.headers.get("Retry-After")
                delay = min(float(retry_after), 2.0) if (retry_after and retry_after.isdigit()) else 0.5 * (2**attempt)
                await asyncio.sleep(delay + random.uniform(0, 0.2))
                continue
            raise last_exc

        data = resp.json()
        choices = data.get("choices") or []
        if not choices:
            raise AIProviderError(provider, model, resp.status_code, "Empty choices in response")

        content = extract_message_text(choices[0].get("message"))
        if not content:
            logger.warning("AI empty content provider=%s model=%s latency_ms=%d", provider, model, latency_ms)
            raise AIProviderError(provider, model, resp.status_code, "Empty content in response")

        logger.info("AI success provider=%s model=%s latency_ms=%d", provider, model, latency_ms)
        return AIResponse(
            provider=provider,
            model=data.get("model") or model,
            content=content,
            latency_ms=latency_ms,
            usage=data.get("usage"),
        )

    assert last_exc is not None
    raise last_exc
