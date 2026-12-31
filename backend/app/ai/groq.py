from app.ai.base import AIResponse, call_openai_compatible
from app.config import settings

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


async def call_groq(
    messages: list[dict[str, str]],
    model: str | None = None,
    temperature: float = 0.2,
    max_tokens: int = 1200,
) -> AIResponse:
    chosen_model = model or settings.groq_model
    return await call_openai_compatible(
        provider="groq",
        base_url=GROQ_URL,
        api_key=settings.groq_api_key,
        model=chosen_model,
        messages=messages,
        temperature=temperature,
        max_tokens=max_tokens,
    )
