from app.ai.base import AIResponse, call_openai_compatible
from app.config import settings

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"


async def call_openrouter(
    messages: list[dict[str, str]],
    model: str | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1200,
) -> AIResponse:
    chosen_model = model or settings.openrouter_primary_model
    return await call_openai_compatible(
        provider="openrouter",
        base_url=OPENROUTER_URL,
        api_key=settings.openrouter_api_key,
        model=chosen_model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
        extra_headers={
            "HTTP-Referer": "https://applypilot.local",
            "X-Title": "ApplyPilot AI",
        },
        extra_payload={"reasoning": {"effort": "low"}},
    )
