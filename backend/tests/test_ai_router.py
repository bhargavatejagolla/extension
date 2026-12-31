import unittest
from unittest.mock import AsyncMock, patch

from app.ai.base import AIProviderError, AIResponse, extract_message_text
from app.ai.json_utils import parse_json_with_repair
from app.ai.router import AIRouter
from app.config import settings


class TestAIRouterAndResilience(unittest.IsolatedAsyncioTestCase):
    def test_extract_message_text_string_and_structured_list(self):
        self.assertEqual(extract_message_text({"content": "  hello  "}), "hello")
        self.assertEqual(
            extract_message_text({"content": [{"type": "text", "text": "part1"}, {"type": "text", "text": "part2"}]}),
            "part1\npart2",
        )
        self.assertEqual(extract_message_text({"content": ""}), "")

    async def test_fallback_on_empty_429_404_and_timeout(self):
        router = AIRouter()

        async def fake_openrouter(messages, model=None, **_kwargs):
            if model == settings.openrouter_primary_model:
                raise AIProviderError("openrouter", model, 200, "Empty content in response")
            if model == settings.openrouter_fallback_model:
                raise AIProviderError("openrouter", model, 429, "Rate limited")
            raise AIProviderError("openrouter", model, 504, "Timeout")

        async def fake_groq(messages, model=None, **_kwargs):
            if model == "invalid-model":
                raise AIProviderError("groq", model, 404, "model_not_found")
            return AIResponse(provider="groq", model=model or "openai/gpt-oss-120b", content='{"ok": true}')

        with patch.object(settings, "openrouter_api_key", "test-or"), patch.object(
            settings, "groq_api_key", "test-groq"
        ), patch("app.ai.router.call_openrouter", side_effect=fake_openrouter), patch(
            "app.ai.router.call_groq", side_effect=fake_groq
        ):
            res = await router.complete([{"role": "user", "content": "hi"}])
            self.assertEqual(res.provider, "groq")
            self.assertEqual(res.content, '{"ok": true}')

    async def test_json_repair_on_malformed_output(self):
        with patch("app.ai.json_utils.ai_router.complete", new_callable=AsyncMock) as mock_complete:
            mock_complete.return_value = AIResponse(
                provider="groq", model="openai/gpt-oss-120b", content='{"fixed": "yes"}'
            )
            parsed = await parse_json_with_repair("not valid json {broken:")
            self.assertEqual(parsed, {"fixed": "yes"})
            mock_complete.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
