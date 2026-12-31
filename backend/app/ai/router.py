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
        for candidate in (
            settings.openrouter_primary_model,
            settings.openrouter_fallback_model,
            "nvidia/nemotron-3.5-lightning:free",
            "openrouter/free",
        ):
            if candidate and candidate not in openrouter_models:
                openrouter_models.append(candidate)

        if settings.openrouter_api_key:
            for model in openrouter_models:
                try:
                    return await call_openrouter(
                        messages, model=model, temperature=temperature, max_tokens=max_tokens
                    )
                except AIProviderError as exc:
                    errors.append(str(exc))

        if settings.groq_api_key and preferred_provider != "groq":
            groq_models = [settings.groq_model]
            if "openai/gpt-oss-20b" not in groq_models:
                groq_models.append("openai/gpt-oss-20b")
            for g_model in groq_models:
                try:
                    return await call_groq(
                        messages, model=g_model, temperature=temperature, max_tokens=max_tokens
                    )
                except AIProviderError as exc:
                    errors.append(str(exc))

        raise RuntimeError("All configured AI providers failed: " + " | ".join(errors))


ai_router = AIRouter()
