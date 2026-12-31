import json
import re
from app.ai.qa import find_memorized_answer
from app.ai.router import ai_router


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


def _deterministic_match(label: str, profile: dict | None) -> str | None:
    if not profile:
        return None
    l = label.lower().strip()
    full_name = (profile.get("full_name") or "").strip()
    parts = full_name.split()
    first_name = parts[0] if parts else ""
    last_name = " ".join(parts[1:]) if len(parts) > 1 else ""
    prefs = profile.get("preferences") or {}

    if "first name" in l or "given name" in l or l == "first":
        return first_name or None
    if "last name" in l or "family name" in l or "surname" in l or l == "last":
        return last_name or None
    if "full name" in l or l == "name" or "your name" in l:
        return full_name or None
    if "email" in l or "e-mail" in l:
        return profile.get("email") or None
    if "phone" in l or "mobile" in l or "contact number" in l:
        return profile.get("phone") or None
    if "linkedin" in l:
        return profile.get("linkedin") or None
    if "github" in l:
        return profile.get("github") or None
    if "portfolio" in l or "website" in l or "personal site" in l:
        return profile.get("portfolio") or profile.get("github") or None
    if "city" in l or "location" in l or "address" in l:
        return profile.get("location") or None
    if "notice period" in l:
        return prefs.get("notice_period") or None
    if "expected" in l and ("ctc" in l or "salary" in l or "compensation" in l):
        return prefs.get("expected_ctc") or None
    if "current" in l and ("ctc" in l or "salary" in l):
        return prefs.get("current_ctc") or None
    return None


async def map_form_fields(
    *,
    fields: list[dict],
    profile: dict | None,
    resume_text: str,
    job_title: str = "",
    company: str = "",
    job_description: str = "",
) -> dict:
    filled: dict[str, str] = {}
    sources: dict[str, str] = {}
    pending_for_ai: list[dict] = []

    for f in fields:
        fid = str(f.get("fieldId") or "")
        label = str(f.get("label") or f.get("placeholder") or f.get("name") or "").strip()
        ftype = str(f.get("type") or "").lower()
        if not fid or not label or ftype in {"file", "password", "hidden", "submit", "button"}:
            continue

        direct = _deterministic_match(label, profile)
        if direct:
            filled[fid] = direct
            sources[fid] = "profile"
            continue

        memorized = await find_memorized_answer(label)
        if memorized:
            filled[fid] = memorized["answer"]
            sources[fid] = memorized["source"]
            continue

        pending_for_ai.append(
            {
                "fieldId": fid,
                "label": label,
                "type": ftype,
                "options": (f.get("options") or [])[:25],
            }
        )

    if pending_for_ai:
        candidate_ctx = json.dumps(profile, ensure_ascii=False) if profile else resume_text[:5000]
        prompt = f"""Fill out these job application form fields truthfully using ONLY the candidate's profile/resume.
Return ONLY a valid JSON object mapping each "fieldId" to its string value.
If a field has "options", pick the exact matching option string.
If you cannot determine a truthful answer, omit that fieldId.

Target Job: {job_title} at {company}
Job Description: {job_description[:2000]}

Fields:
{json.dumps(pending_for_ai, ensure_ascii=False)}

Candidate Profile/Resume:
{candidate_ctx[:5500]}"""

        try:
            res = await ai_router.complete(
                [{"role": "user", "content": prompt}],
                temperature=0.15,
                max_tokens=2500,
            )
            ai_map = _extract_json_block(res.content)
            for fid, val in ai_map.items():
                if isinstance(val, (str, int, float)) and str(val).strip():
                    filled[str(fid)] = str(val).strip()
                    sources[str(fid)] = f"ai:{res.model}"
        except Exception:
            # Return deterministic + memorized fields even if AI providers are temporarily rate-limited
            pass

    return {"values": filled, "sources": sources}
