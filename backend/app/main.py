from contextlib import asynccontextmanager
import base64
from pathlib import Path
import json
import shutil
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.ai.knowledge import hybrid_retrieve, rebuild_career_knowledge
from app.ai.qa import answer_application_question, save_qa_memory
from app.ai.router import ai_router
from app.autofill.mapper import map_form_fields
from app.config import settings
from app.database.db import get_db, init_db
from app.database.supabase_sync import supabase_enabled, supabase_select, sync_table_upsert
from app.jobs.analyzer import analyze_job_match
from app.resume.extractor import extract_profile_from_resume
from app.resume.parser import extract_text_from_file
from app.resume.tailor import tailor_resume_for_job


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="ApplyPilot AI Backend", version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AITestRequest(BaseModel):
    prompt: str = "Reply with a short JSON object: {\"status\": \"ok\", \"message\": \"ApplyPilot AI ready\"}"
    provider: str | None = None
    model: str | None = None


class ProfileUpdateRequest(BaseModel):
    profile: dict


class JobAnalyzeRequest(BaseModel):
    job_title: str = ""
    company: str = ""
    job_description: str


class TailorResumeRequest(BaseModel):
    job_title: str = ""
    company: str = ""
    job_description: str


class QAAnswerRequest(BaseModel):
    question: str
    job_title: str = ""
    company: str = ""
    job_description: str = ""
    job_url: str = ""
    use_memory: bool = True


class QASaveRequest(BaseModel):
    question: str
    answer: str
    source: str = "user"
    job_url: str = ""
    evidence: list[str] = []


class AutofillMapRequest(BaseModel):
    fields: list[dict]
    job_title: str = ""
    company: str = ""
    job_description: str = ""


class ApplicationLogRequest(BaseModel):
    job_title: str
    company: str
    job_url: str
    ats_platform: str = ""
    match_score: int = 0
    status: str = "applied"


async def _load_default_resume_and_profile() -> tuple[str, dict | None]:
    conn = await get_db()
    try:
        r_cur = await conn.execute(
            "SELECT raw_text FROM resumes WHERE is_default = 1 ORDER BY id DESC LIMIT 1"
        )
        r_row = await r_cur.fetchone()
        p_cur = await conn.execute("SELECT profile_json FROM profile WHERE id = 1")
        p_row = await p_cur.fetchone()
        raw_text = r_row["raw_text"] if r_row else ""
        profile = json.loads(p_row["profile_json"]) if p_row else None
    finally:
        await conn.close()

    if not raw_text and supabase_enabled():
        r_rows = await supabase_select("ap_profile", "id=eq.2&select=profile_json")
        if r_rows and isinstance(r_rows[0].get("profile_json"), dict):
            raw_text = str(r_rows[0]["profile_json"].get("raw_text") or "")

    if profile is None and supabase_enabled():
        rows = await supabase_select("ap_profile", "id=eq.1&select=profile_json")
        if rows and isinstance(rows[0].get("profile_json"), dict):
            profile = rows[0]["profile_json"]
            await rebuild_career_knowledge(profile)

    return raw_text, profile


@app.get("/health")
async def health():
    return {
        "ok": True,
        "service": "applypilot-backend",
        "version": "0.3.0",
        "supabase_configured": supabase_enabled(),
    }


@app.get("/api/ai/status")
async def ai_status():
    return {
        "openrouter": {
            "configured": bool(settings.openrouter_api_key),
            "primary_model": settings.openrouter_primary_model,
            "fallback_model": settings.openrouter_fallback_model,
        },
        "groq": {
            "configured": bool(settings.groq_api_key),
            "model": settings.groq_model,
        },
    }


@app.get("/api/ai/diagnostics")
async def ai_diagnostics():
    """Safe diagnostic endpoint reporting live provider availability without revealing secrets."""
    import time
    import httpx

    results: dict[str, dict] = {}
    async with httpx.AsyncClient(timeout=8.0) as client:
        if settings.groq_api_key:
            t0 = time.perf_counter()
            try:
                r = await client.get(
                    "https://api.groq.com/openai/v1/models",
                    headers={"Authorization": f"Bearer {settings.groq_api_key}"},
                )
                models = [m.get("id") for m in (r.json().get("data") or [])] if r.status_code == 200 else []
                results["groq"] = {
                    "ok": r.status_code == 200,
                    "status": r.status_code,
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                    "configured_model": settings.groq_model,
                    "model_available": settings.groq_model in models,
                }
            except Exception as exc:
                results["groq"] = {"ok": False, "error": type(exc).__name__}
        else:
            results["groq"] = {"ok": False, "error": "not_configured"}

        if settings.openrouter_api_key:
            t0 = time.perf_counter()
            try:
                r = await client.get("https://openrouter.ai/api/v1/models")
                results["openrouter"] = {
                    "ok": r.status_code == 200,
                    "status": r.status_code,
                    "latency_ms": int((time.perf_counter() - t0) * 1000),
                    "primary_model": settings.openrouter_primary_model,
                    "fallback_model": settings.openrouter_fallback_model,
                }
            except Exception as exc:
                results["openrouter"] = {"ok": False, "error": type(exc).__name__}
        else:
            results["openrouter"] = {"ok": False, "error": "not_configured"}

    return {"ok": True, "providers": results}


@app.post("/api/ai/test")
async def ai_test(req: AITestRequest):
    try:
        res = await ai_router.complete(
            [{"role": "user", "content": req.prompt}],
            preferred_provider=req.provider,
            preferred_model=req.model,
            max_tokens=300,
        )
        return {
            "ok": True,
            "provider": res.provider,
            "model": res.model,
            "content": res.content,
            "usage": res.usage,
        }
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/resume/upload")
async def upload_default_resume(file: UploadFile = File(...)):
    filename = Path(file.filename or "resume.pdf").name
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".docx"}:
        raise HTTPException(status_code=400, detail="Only PDF and DOCX files are supported.")

    dest_path = settings.resolved_upload_dir / f"default_resume{suffix}"
    with dest_path.open("wb") as out:
        shutil.copyfileobj(file.file, out)

    try:
        raw_text = extract_text_from_file(dest_path)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Failed to parse resume: {exc}") from exc

    conn = await get_db()
    try:
        await conn.execute("UPDATE resumes SET is_default = 0")
        cursor = await conn.execute(
            """
            INSERT INTO resumes (filename, file_path, file_type, raw_text, is_default)
            VALUES (?, ?, ?, ?, 1)
            """,
            (filename, str(dest_path), suffix.lstrip("."), raw_text),
        )
        await conn.commit()
        resume_id = cursor.lastrowid
    finally:
        await conn.close()

    file_b64 = base64.b64encode(dest_path.read_bytes()).decode("ascii")
    await sync_table_upsert(
        "ap_profile",
        {
            "id": 2,
            "profile_json": {
                "filename": filename,
                "file_type": suffix.lstrip("."),
                "raw_text": raw_text,
                "file_b64": file_b64,
            },
        },
        on_conflict="id",
    )

    return {
        "ok": True,
        "resume": {
            "id": resume_id,
            "filename": filename,
            "file_type": suffix.lstrip("."),
            "char_count": len(raw_text),
            "preview": raw_text[:500],
        },
    }


@app.get("/api/resume/default")
async def get_default_resume():
    conn = await get_db()
    try:
        cursor = await conn.execute(
            "SELECT id, filename, file_type, raw_text, created_at FROM resumes WHERE is_default = 1 ORDER BY id DESC LIMIT 1"
        )
        row = await cursor.fetchone()
        if row:
            return {
                "ok": True,
                "resume": {
                    "id": row["id"],
                    "filename": row["filename"],
                    "file_type": row["file_type"],
                    "char_count": len(row["raw_text"]),
                    "preview": row["raw_text"][:500],
                    "created_at": row["created_at"],
                },
            }
    finally:
        await conn.close()

    if supabase_enabled():
        rows = await supabase_select("ap_profile", "id=eq.2&select=profile_json,updated_at")
        if rows and isinstance(rows[0].get("profile_json"), dict):
            r = rows[0]["profile_json"]
            raw_text = str(r.get("raw_text") or "")
            return {
                "ok": True,
                "resume": {
                    "id": 1,
                    "filename": r.get("filename", "resume.pdf"),
                    "file_type": r.get("file_type", "pdf"),
                    "char_count": len(raw_text),
                    "preview": raw_text[:500],
                    "created_at": rows[0].get("updated_at"),
                },
            }
    return {"ok": True, "resume": None}


@app.get("/api/resume/default/file")
async def download_default_resume_file():
    conn = await get_db()
    try:
        cursor = await conn.execute(
            "SELECT filename, file_path, file_type FROM resumes WHERE is_default = 1 ORDER BY id DESC LIMIT 1"
        )
        row = await cursor.fetchone()
        if row and Path(row["file_path"]).exists():
            media_type = (
                "application/pdf"
                if row["file_type"] == "pdf"
                else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            )
            return FileResponse(path=row["file_path"], filename=row["filename"], media_type=media_type)
    finally:
        await conn.close()

    if supabase_enabled():
        rows = await supabase_select("ap_profile", "id=eq.2&select=profile_json")
        if rows and isinstance(rows[0].get("profile_json"), dict):
            r = rows[0]["profile_json"]
            b64 = r.get("file_b64")
            if b64:
                ftype = r.get("file_type", "pdf")
                fname = r.get("filename", f"default_resume.{ftype}")
                settings.resolved_upload_dir.mkdir(parents=True, exist_ok=True)
                restored = settings.resolved_upload_dir / f"default_resume.{ftype}"
                restored.write_bytes(base64.b64decode(b64))
                media_type = (
                    "application/pdf"
                    if ftype == "pdf"
                    else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                )
                return FileResponse(path=str(restored), filename=fname, media_type=media_type)

    raise HTTPException(status_code=404, detail="Default resume file not found.")


@app.get("/api/profile")
async def get_profile():
    conn = await get_db()
    try:
        cursor = await conn.execute("SELECT profile_json, updated_at FROM profile WHERE id = 1")
        row = await cursor.fetchone()
        if row:
            return {"ok": True, "profile": json.loads(row["profile_json"]), "updated_at": row["updated_at"]}
    finally:
        await conn.close()

    if supabase_enabled():
        rows = await supabase_select("ap_profile", "id=eq.1&select=profile_json,updated_at")
        if rows:
            return {"ok": True, "profile": rows[0]["profile_json"], "updated_at": rows[0].get("updated_at")}
    return {"ok": True, "profile": None}


@app.put("/api/profile")
async def save_profile(req: ProfileUpdateRequest):
    conn = await get_db()
    try:
        await conn.execute(
            """
            INSERT INTO profile (id, profile_json, updated_at)
            VALUES (1, ?, datetime('now'))
            ON CONFLICT(id) DO UPDATE SET
              profile_json = excluded.profile_json,
              updated_at = datetime('now')
            """,
            (json.dumps(req.profile),),
        )
        await conn.commit()
    finally:
        await conn.close()
    kb_stats = await rebuild_career_knowledge(req.profile)
    await sync_table_upsert("ap_profile", {"id": 1, "profile_json": req.profile}, on_conflict="id")
    return {"ok": True, "knowledge": kb_stats}


@app.post("/api/profile/extract")
async def extract_profile():
    raw_text, _ = await _load_default_resume_and_profile()
    if not raw_text:
        raise HTTPException(status_code=400, detail="Upload a default resume first.")
    try:
        extracted = await extract_profile_from_resume(raw_text)
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Profile extraction failed: {exc}") from exc

    conn = await get_db()
    try:
        await conn.execute(
            """
            INSERT INTO profile (id, profile_json, updated_at)
            VALUES (1, ?, datetime('now'))
            ON CONFLICT(id) DO UPDATE SET
              profile_json = excluded.profile_json,
              updated_at = datetime('now')
            """,
            (json.dumps(extracted),),
        )
        await conn.commit()
    finally:
        await conn.close()

    kb_stats = await rebuild_career_knowledge(extracted)
    await sync_table_upsert("ap_profile", {"id": 1, "profile_json": extracted}, on_conflict="id")
    return {"ok": True, "profile": extracted, "knowledge": kb_stats}


@app.post("/api/jobs/analyze")
async def analyze_job(req: JobAnalyzeRequest):
    raw_text, profile = await _load_default_resume_and_profile()
    if not raw_text and not profile:
        raise HTTPException(status_code=400, detail="Upload a default resume first.")
    try:
        analysis = await analyze_job_match(
            job_title=req.job_title,
            company=req.company,
            job_description=req.job_description,
            profile=profile,
            resume_text=raw_text,
        )
        return {"ok": True, "analysis": analysis}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Job analysis failed: {exc}") from exc


@app.post("/api/resume/tailor")
async def tailor_resume(req: TailorResumeRequest):
    raw_text, profile = await _load_default_resume_and_profile()
    if not profile and not raw_text:
        raise HTTPException(status_code=400, detail="Upload a default resume and extract profile first.")
    if not profile:
        profile = await extract_profile_from_resume(raw_text)
    try:
        result = await tailor_resume_for_job(
            profile=profile,
            job_title=req.job_title,
            company=req.company,
            job_description=req.job_description,
        )
        return {"ok": True, **result}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Resume tailoring failed: {exc}") from exc


@app.get("/api/resume/download/{filename}")
async def download_tailored_resume(filename: str):
    safe_name = Path(filename).name
    tailored_dir = (settings.resolved_upload_dir.parent / "tailored").resolve()
    target = (tailored_dir / safe_name).resolve()
    if target.parent != tailored_dir or not target.exists():
        raise HTTPException(status_code=404, detail="Tailored file not found.")
    media_type = (
        "application/pdf"
        if target.suffix.lower() == ".pdf"
        else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    return FileResponse(path=str(target), filename=safe_name, media_type=media_type)


@app.post("/api/qa/answer")
async def qa_answer(req: QAAnswerRequest):
    raw_text, profile = await _load_default_resume_and_profile()
    try:
        result = await answer_application_question(
            question=req.question,
            profile=profile,
            resume_text=raw_text,
            job_title=req.job_title,
            company=req.company,
            job_description=req.job_description,
            job_url=req.job_url,
            use_memory=req.use_memory,
        )
        return {"ok": True, **result}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Q&A generation failed: {exc}") from exc


@app.post("/api/qa/save")
async def qa_save(req: QASaveRequest):
    await save_qa_memory(
        req.question,
        req.answer,
        source=req.source,
        job_url=req.job_url,
        evidence=req.evidence,
    )
    await sync_table_upsert(
        "ap_qa_memory",
        {
            "question_normalized": " ".join(req.question.lower().split()),
            "question_raw": req.question.strip(),
            "answer": req.answer.strip(),
            "job_url": req.job_url,
            "evidence_json": req.evidence,
            "source": req.source,
        },
        on_conflict="question_normalized",
    )
    return {"ok": True}


@app.get("/api/knowledge/stats")
async def knowledge_stats():
    conn = await get_db()
    try:
        c_row = await (await conn.execute("SELECT COUNT(*) AS cnt FROM knowledge_chunks")).fetchone()
        g_row = await (await conn.execute("SELECT COUNT(*) AS cnt FROM knowledge_graph")).fetchone()
        return {"ok": True, "chunks": c_row["cnt"], "edges": g_row["cnt"]}
    finally:
        await conn.close()


@app.post("/api/knowledge/search")
async def knowledge_search(req: dict):
    query = str(req.get("query") or "").strip()
    if not query:
        return {"ok": True, "chunks": [], "graph_edges": []}
    return {"ok": True, **(await hybrid_retrieve(query, top_k=5))}


@app.get("/api/qa/list")
async def qa_list():
    conn = await get_db()
    try:
        cursor = await conn.execute(
            "SELECT id, question_raw, answer, source, created_at FROM qa_memory ORDER BY id DESC LIMIT 30"
        )
        rows = await cursor.fetchall()
        return {"ok": True, "items": [dict(r) for r in rows]}
    finally:
        await conn.close()


@app.post("/api/autofill/map")
async def autofill_map(req: AutofillMapRequest):
    raw_text, profile = await _load_default_resume_and_profile()
    if not raw_text and not profile:
        raise HTTPException(status_code=400, detail="Upload a default resume first.")
    try:
        mapped = await map_form_fields(
            fields=req.fields,
            profile=profile,
            resume_text=raw_text,
            job_title=req.job_title,
            company=req.company,
            job_description=req.job_description,
        )
        return {"ok": True, **mapped}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Autofill mapping failed: {exc}") from exc


@app.post("/api/applications")
async def log_application(req: ApplicationLogRequest):
    conn = await get_db()
    try:
        cursor = await conn.execute(
            """
            INSERT INTO applications (job_title, company, job_url, ats_platform, match_score, status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (req.job_title, req.company, req.job_url, req.ats_platform, req.match_score, req.status),
        )
        await conn.commit()
        app_id = cursor.lastrowid
    finally:
        await conn.close()

    await sync_table_upsert(
        "ap_applications",
        {
            "job_title": req.job_title,
            "company": req.company,
            "job_url": req.job_url,
            "ats_platform": req.ats_platform,
            "match_score": req.match_score,
            "status": req.status,
        },
    )
    return {"ok": True, "id": app_id}


@app.get("/api/applications")
async def list_applications():
    conn = await get_db()
    try:
        cursor = await conn.execute(
            "SELECT id, job_title, company, job_url, ats_platform, match_score, status, created_at FROM applications ORDER BY id DESC LIMIT 50"
        )
        rows = [dict(r) for r in await cursor.fetchall()]
    finally:
        await conn.close()
    if not rows and supabase_enabled():
        rows = await supabase_select("ap_applications", "order=id.desc&limit=50")
    return {"ok": True, "items": rows}
