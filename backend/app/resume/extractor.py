from app.ai.json_utils import parse_json_with_repair
from app.ai.router import ai_router

DEFAULT_PROFILE_SCHEMA = {
    "full_name": "",
    "email": "",
    "phone": "",
    "location": "",
    "linkedin": "",
    "github": "",
    "portfolio": "",
    "summary": "",
    "skills": [],
    "experience": [],
    "projects": [],
    "education": [],
    "preferences": {
        "notice_period": "",
        "expected_ctc": "",
        "current_ctc": "",
        "work_authorization": "",
        "willing_to_relocate": "Yes",
    },
}


def _extract_json_block(text: str) -> dict:
    cleaned = text.strip()
    match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(1)
    else:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start != -1 and end != -1 and end > start:
            cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)


async def extract_profile_from_resume(raw_text: str) -> dict:
    prompt = f"""Extract structured profile data from this resume text.
Return ONLY valid JSON matching this exact structure (no markdown commentary outside JSON):
{{
  "full_name": "",
  "email": "",
  "phone": "",
  "location": "",
  "linkedin": "",
  "github": "",
  "portfolio": "",
  "summary": "",
  "skills": ["skill1", "skill2"],
  "experience": [
    {{"company": "", "role": "", "duration": "", "bullets": [""]}}
  ],
  "projects": [
    {{"name": "", "tech_stack": [""], "description": "", "link": ""}}
  ],
  "education": [
    {{"institution": "", "degree": "", "year": "", "gpa": ""}}
  ]
}}

Rules:
- Only include facts explicitly present in the resume text.
- Never invent skills, companies, dates, or links.
- Keep bullets concise and accurate.

Resume text:
{raw_text[:12000]}"""

    res = await ai_router.complete(
        [{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=4000,
    )
    parsed = await parse_json_with_repair(res.content)
    merged = {**DEFAULT_PROFILE_SCHEMA, **parsed}
    if "preferences" not in merged or not isinstance(merged["preferences"], dict):
        merged["preferences"] = dict(DEFAULT_PROFILE_SCHEMA["preferences"])
    return merged
