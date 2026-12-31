import json
import re
from app.ai.json_utils import parse_json_with_repair
from app.ai.knowledge import hybrid_retrieve
from app.ai.router import ai_router
from app.database.db import get_db


def normalize_question(question: str) -> str:
    cleaned = re.sub(r"[^\w\s]", " ", question.lower())
    return " ".join(cleaned.split())


def classify_question(question: str) -> dict:
    q = question.lower()
    if any(k in q for k in ("expected ctc", "expected salary", "compensation", "salary expectation", "pay")):
        return {"category": "job_specific_preference", "is_job_specific": True}
    if any(k in q for k in ("notice period", "relocate", "willing to travel", "work authorization", "visa")):
        return {"category": "preference", "is_job_specific": False}
    if any(k in q for k in ("why do you want", "why this company", "why join", "interested in")):
        return {"category": "company_context", "is_job_specific": True}
    if any(k in q for k in ("project", "built", "architecture", "challenge", "experience with", "describe your")):
        return {"category": "project_rag", "is_job_specific": False}
    if any(k in q for k in ("years of experience", "how many years")):
        return {"category": "experience_calc", "is_job_specific": False}
    if any(k in q for k in ("full name", "email", "phone", "linkedin", "github", "portfolio", "city", "location")):
        return {"category": "profile_fact", "is_job_specific": False}
    return {"category": "general", "is_job_specific": False}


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


async def find_memorized_answer(question: str, job_url: str = "") -> dict | None:
    norm = normalize_question(question)
    if not norm:
        return None
    q_tokens = set(norm.split())

    conn = await get_db()
    try:
        cursor = await conn.execute(
            """
            SELECT id, question_normalized, question_raw, answer, category, is_job_specific, job_url, evidence_json, source
            FROM qa_memory ORDER BY id DESC LIMIT 100
            """
        )
        rows = await cursor.fetchall()
    finally:
        await conn.close()

    for row in rows:
        if row["is_job_specific"] and row["job_url"] and row["job_url"] != job_url:
            continue
        if row["question_normalized"] == norm:
            return {
                "answer": row["answer"],
                "category": row["category"],
                "evidence": json.loads(row["evidence_json"] or "[]"),
                "supported": True,
                "confidence": 1.0,
                "source": "memory_exact",
                "matched_question": row["question_raw"],
            }

    best_score = 0.0
    best_row = None
    for row in rows:
        if row["is_job_specific"] and row["job_url"] and row["job_url"] != job_url:
            continue
        r_tokens = set(row["question_normalized"].split())
        if not r_tokens:
            continue
        overlap = len(q_tokens & r_tokens) / max(len(q_tokens | r_tokens), 1)
        if overlap > best_score:
            best_score = overlap
            best_row = row

    if best_row and best_score >= 0.72:
        return {
            "answer": best_row["answer"],
            "category": best_row["category"],
            "evidence": json.loads(best_row["evidence_json"] or "[]"),
            "supported": True,
            "confidence": round(best_score, 2),
            "source": "memory_fuzzy",
            "matched_question": best_row["question_raw"],
        }
    return None


async def answer_application_question(
    *,
    question: str,
    profile: dict | None,
    resume_text: str,
    job_title: str = "",
    company: str = "",
    job_description: str = "",
    job_url: str = "",
    use_memory: bool = True,
) -> dict:
    cls = classify_question(question)

    if use_memory:
        memorized = await find_memorized_answer(question, job_url=job_url)
        if memorized:
            return memorized

    if not profile and not resume_text:
        raise ValueError("Upload a default resume first.")

    retrieved = await hybrid_retrieve(question, top_k=5)
    evidence_context = (
        json.dumps(retrieved, ensure_ascii=False)
        if retrieved["chunks"]
        else (json.dumps(profile, ensure_ascii=False)[:4500] if profile else resume_text[:4500])
    )

    prompt = f"""You are ApplyPilot's evidence-grounded career copilot.
Answer the application question using ONLY verified facts from the retrieved career knowledge and profile.
Return ONLY valid JSON:
{{
  "answer": "First-person answer (or exact refusal message if unsupported)",
  "evidence": ["Short fact citations, e.g. 'Project: MediSentry (Python, FastAPI)'"],
  "supported": true,
  "confidence": 0.9
}}

STRICT RULES:
- Question category: {cls['category']}
- NEVER invent experience, years, metrics, degrees, or salary expectations not in the verified context.
- If the context does not contain enough verified information to answer truthfully, set "supported": false, "confidence": 0.0, "evidence": [], and set "answer": "I don't have enough verified information to answer this accurately."

Question: {question}
Target Role: {job_title} at {company}
Job Description: {job_description[:2000]}

Retrieved Career Knowledge & Graph Evidence:
{evidence_context[:5500]}

Profile Contact & Preferences:
{json.dumps({k: profile.get(k) for k in ("full_name", "location", "preferences") if profile and k in profile}, ensure_ascii=False)}"""

    res = await ai_router.complete(
        [{"role": "user", "content": prompt}],
        temperature=0.15,
        max_tokens=1500,
    )
    try:
        parsed = await parse_json_with_repair(res.content)
        return {
            "answer": str(parsed.get("answer") or "").strip(),
            "category": cls["category"],
            "is_job_specific": cls["is_job_specific"],
            "evidence": parsed.get("evidence") or [],
            "supported": bool(parsed.get("supported", True)),
            "confidence": float(parsed.get("confidence", 0.8)),
            "source": f"{res.provider}:{res.model}",
            "matched_question": None,
        }
    except Exception:
        return {
            "answer": res.content,
            "category": cls["category"],
            "is_job_specific": cls["is_job_specific"],
            "evidence": [c["title"] for c in retrieved["chunks"][:3]],
            "supported": True,
            "confidence": 0.7,
            "source": f"{res.provider}:{res.model}",
            "matched_question": None,
        }


async def save_qa_memory(
    question: str,
    answer: str,
    *,
    source: str = "user",
    category: str | None = None,
    is_job_specific: bool | None = None,
    job_url: str = "",
    evidence: list[str] | None = None,
) -> None:
    norm = normalize_question(question)
    if not norm or not answer.strip():
        return
    cls = classify_question(question)
    cat = category or cls["category"]
    job_spec = 1 if (is_job_specific if is_job_specific is not None else cls["is_job_specific"]) else 0
    ev_json = json.dumps(evidence or [])

    conn = await get_db()
    try:
        cursor = await conn.execute(
            "SELECT id FROM qa_memory WHERE question_normalized = ? AND job_url = ? LIMIT 1",
            (norm, job_url if job_spec else ""),
        )
        existing = await cursor.fetchone()
        if existing:
            await conn.execute(
                """
                UPDATE qa_memory
                SET answer = ?, source = ?, question_raw = ?, category = ?, is_job_specific = ?, evidence_json = ?
                WHERE id = ?
                """,
                (answer.strip(), source, question.strip(), cat, job_spec, ev_json, existing["id"]),
            )
        else:
            await conn.execute(
                """
                INSERT INTO qa_memory (question_normalized, question_raw, answer, category, is_job_specific, job_url, evidence_json, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (norm, question.strip(), answer.strip(), cat, job_spec, job_url if job_spec else "", ev_json, source),
            )
        await conn.commit()
    finally:
        await conn.close()
