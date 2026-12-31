import json
import re
from typing import Any
from app.ai.router import ai_router


def extract_json_block(text: str) -> dict[str, Any]:
    cleaned = text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    parsed = json.loads(cleaned)
    if not isinstance(parsed, dict):
        raise ValueError("Expected JSON object")
    return parsed


async def parse_json_with_repair(raw_text: str) -> dict[str, Any]:
    try:
        return extract_json_block(raw_text)
    except Exception:
        repair_prompt = (
            "Convert the following text into a single valid JSON object only (no markdown, no explanation):\n\n"
            + raw_text[:4000]
        )
        repaired = await ai_router.complete(
            [{"role": "user", "content": repair_prompt}],
            temperature=0.0,
            max_tokens=1500,
        )
        return extract_json_block(repaired.content)
