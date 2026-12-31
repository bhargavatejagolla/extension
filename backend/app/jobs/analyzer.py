import json
from app.ai.json_utils import parse_json_with_repair
from app.ai.router import ai_router


async def analyze_job_match(
    *,
    job_title: str,
    company: str,
    job_description: str,
    profile: dict | None,
    resume_text: str,
) -> dict:
    candidate_context = json.dumps(profile, ensure_ascii=False) if profile else resume_text[:6000]
    prompt = f"""You are an expert ATS and multi-dimensional job-fit evaluator.
Compare the candidate's verified profile/resume against the job posting and return ONLY valid JSON:
{{
  "ats_score": 0,
  "dimensions": {{
    "technical_skills": 0,
    "project_relevance": 0,
    "education": 0,
    "experience": 0,
    "preferences": 0
  }},
  "matched_keywords": ["..."],
  "missing_keywords": ["..."],
  "mandatory_requirements": ["..."],
  "desirable_requirements": ["..."],
  "recommendation": "Short 2-sentence assessment of fit and what to emphasize."
}}

Rules:
- All scores must be integers 0-100 based strictly on genuine overlap.
- Only list keywords as matched if they are genuinely present in the candidate's profile/resume.
- Separate mandatory vs desirable requirements from the job description.

Job Title: {job_title}
Company: {company}
Job Description:
{job_description[:6000]}

Candidate Profile/Resume:
{candidate_context[:6000]}"""

    res = await ai_router.complete(
        [{"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=2000,
    )
    data = await parse_json_with_repair(res.content)
    dims = data.get("dimensions") or {}
    return {
        "ats_score": max(0, min(100, int(data.get("ats_score", 0)))),
        "dimensions": {
            "technical_skills": max(0, min(100, int(dims.get("technical_skills", 0)))),
            "project_relevance": max(0, min(100, int(dims.get("project_relevance", 0)))),
            "education": max(0, min(100, int(dims.get("education", 0)))),
            "experience": max(0, min(100, int(dims.get("experience", 0)))),
            "preferences": max(0, min(100, int(dims.get("preferences", 0)))),
        },
        "matched_keywords": data.get("matched_keywords", [])[:12],
        "missing_keywords": data.get("missing_keywords", [])[:12],
        "mandatory_requirements": data.get("mandatory_requirements", [])[:8],
        "desirable_requirements": data.get("desirable_requirements", [])[:8],
        "recommendation": data.get("recommendation", ""),
        "provider": res.provider,
        "model": res.model,
    }
