from app.ai.base import AIProviderError, AIResponse
from app.ai.groq import call_groq
from app.ai.openrouter import call_openrouter
from app.config import settings


class AIRouter:
    """Routes AI requests across OpenRouter (primary + fallback) and Groq."""

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        preferred_provider: str | None = None,
        preferred_model: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 1200,
    ) -> AIResponse:
        errors: list[str] = []

        if preferred_provider == "groq":
            try:
                return await call_groq(messages, model=preferred_model, temperature=temperature, max_tokens=max_tokens)
            except AIProviderError as exc:
                errors.append(str(exc))

        openrouter_models = []
        if preferred_provider != "groq" and preferred_model:
            openrouter_models.append(preferred_model)
        if settings.openrouter_primary_model not in openrouter_models:
            openrouter_models.append(settings.openrouter_primary_model)
        if settings.openrouter_fallback_model and settings.openrouter_fallback_model not in openrouter_models:
            openrouter_models.append(settings.openrouter_fallback_model)

        if settings.openrouter_api_key:
            for model in openrouter_models:
                try:
                    return await call_openrouter(
                        messages, model=model, temperature=temperature, max_tokens=max_tokens
                    )
                except AIProviderError as exc:
                    errors.append(str(exc))

        if settings.groq_api_key and preferred_provider != "groq":
            try:
                return await call_groq(messages, temperature=temperature, max_tokens=max_tokens)
            except AIProviderError as exc:
                errors.append(str(exc))

        raise RuntimeError("All configured AI providers failed: " + " | ".join(errors))


ai_router = AIRouter()
