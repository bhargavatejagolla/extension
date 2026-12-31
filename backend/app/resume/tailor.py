from html import escape
import json
from pathlib import Path
import re
import time
import fitz  # PyMuPDF
from docx import Document

from app.ai.json_utils import parse_json_with_repair
from app.ai.router import ai_router
from app.config import settings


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


def _safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_")
    return slug[:40] or "job"


async def tailor_resume_for_job(
    *,
    profile: dict,
    job_title: str,
    company: str,
    job_description: str,
) -> dict:
    prompt = f"""You are an expert resume tailor.
Tailor the candidate's resume for the target job while staying 100% truthful to their real background.
Return ONLY valid JSON:
{{
  "summary": "2-3 sentence tailored professional summary",
  "skills": ["most relevant skills ordered first"],
  "experience": [
    {{"company": "", "role": "", "duration": "", "bullets": ["tailored truthful bullet"]}}
  ],
  "projects": [
    {{"name": "", "tech_stack": [""], "description": "", "link": ""}}
  ],
  "changes_made": ["Short note explaining each tailoring improvement"]
}}

STRICT RULES:
- NEVER invent companies, roles, dates, degrees, metrics, or skills not present in the candidate's profile.
- You may rephrase existing bullets to highlight relevant impact and keywords from the job description.
- Reorder skills and projects so the most relevant ones appear first.

Target Job: {job_title} at {company}
Job Description:
{job_description[:5000]}

Candidate Profile:
{json.dumps(profile, ensure_ascii=False)[:7000]}"""

    res = await ai_router.complete(
        [{"role": "user", "content": prompt}],
        temperature=0.2,
        max_tokens=4000,
    )
    tailored = await parse_json_with_repair(res.content)

    merged_resume = {
        "full_name": profile.get("full_name", ""),
        "email": profile.get("email", ""),
        "phone": profile.get("phone", ""),
        "location": profile.get("location", ""),
        "linkedin": profile.get("linkedin", ""),
        "github": profile.get("github", ""),
        "portfolio": profile.get("portfolio", ""),
        "summary": tailored.get("summary") or profile.get("summary", ""),
        "skills": tailored.get("skills") or profile.get("skills", []),
        "experience": tailored.get("experience") or profile.get("experience", []),
        "projects": tailored.get("projects") or profile.get("projects", []),
        "education": profile.get("education", []),
        "changes_made": tailored.get("changes_made", []),
    }

    tailored_dir = settings.resolved_upload_dir.parent / "tailored"
    tailored_dir.mkdir(parents=True, exist_ok=True)
    stamp = int(time.time())
    base_name = f"{_safe_slug(merged_resume['full_name'] or 'Resume')}_{_safe_slug(company or job_title)}_{stamp}"

    pdf_path = tailored_dir / f"{base_name}.pdf"
    docx_path = tailored_dir / f"{base_name}.docx"

    _render_pdf(merged_resume, pdf_path)
    _render_docx(merged_resume, docx_path)

    return {
        "tailored": merged_resume,
        "pdf_filename": pdf_path.name,
        "docx_filename": docx_path.name,
        "provider": res.provider,
        "model": res.model,
    }


def _render_pdf(data: dict, out_path: Path) -> None:
    contact_parts = [
        p
        for p in [
            data.get("email"),
            data.get("phone"),
            data.get("location"),
            data.get("linkedin"),
            data.get("github"),
            data.get("portfolio"),
        ]
        if p
    ]
    exp_html = ""
    for exp in data.get("experience", []):
        bullets = "".join(f"<li>{escape(str(b))}</li>" for b in exp.get("bullets", []) if b)
        exp_html += f"""
        <div class="item">
          <div class="row"><strong>{escape(str(exp.get('role', '')))}</strong> — {escape(str(exp.get('company', '')))} <span class="muted">({escape(str(exp.get('duration', '')))})</span></div>
          <ul>{bullets}</ul>
        </div>
        """

    proj_html = ""
    for proj in data.get("projects", []):
        stack = ", ".join(str(s) for s in proj.get("tech_stack", []) if s)
        stack_str = f" <span class='muted'>[{escape(stack)}]</span>" if stack else ""
        proj_html += f"""
        <div class="item">
          <div><strong>{escape(str(proj.get('name', '')))}</strong>{stack_str}</div>
          <p>{escape(str(proj.get('description', '')))}</p>
        </div>
        """

    edu_html = ""
    for edu in data.get("education", []):
        edu_html += f"""
        <div class="item">
          <strong>{escape(str(edu.get('degree', '')))}</strong> — {escape(str(edu.get('institution', '')))}
          <span class="muted">({escape(str(edu.get('year', '')))} {escape(str(edu.get('gpa', '')))})</span>
        </div>
        """

    skills_str = escape(", ".join(str(s) for s in data.get("skills", []) if s))

    html = f"""
    <html>
    <head>
      <style>
        body {{ font-family: sans-serif; font-size: 10pt; color: #111827; line-height: 1.38; }}
        h1 {{ font-size: 17pt; margin: 0 0 3px 0; color: #0f172a; }}
        .contact {{ font-size: 8.8pt; color: #475569; margin-bottom: 10px; }}
        h2 {{ font-size: 10.5pt; text-transform: uppercase; letter-spacing: 0.5px; border-bottom: 1px solid #cbd5e1; padding-bottom: 2px; margin: 10px 0 6px 0; color: #0f172a; }}
        p {{ margin: 3px 0; }}
        ul {{ margin: 3px 0 6px 16px; padding: 0; }}
        li {{ margin-bottom: 2px; }}
        .item {{ margin-bottom: 6px; }}
        .muted {{ color: #475569; font-size: 9pt; }}
      </style>
    </head>
    <body>
      <h1>{escape(str(data.get('full_name') or 'Candidate'))}</h1>
      <div class="contact">{escape(' | '.join(contact_parts))}</div>
      {f"<h2>Summary</h2><p>{escape(str(data.get('summary')))}</p>" if data.get('summary') else ""}
      {f"<h2>Skills</h2><p>{skills_str}</p>" if skills_str else ""}
      {f"<h2>Experience</h2>{exp_html}" if exp_html else ""}
      {f"<h2>Projects</h2>{proj_html}" if proj_html else ""}
      {f"<h2>Education</h2>{edu_html}" if edu_html else ""}
    </body>
    </html>
    """

    story = fitz.Story(html=html)
    writer = fitz.DocumentWriter(str(out_path))
    mediabox = fitz.paper_rect("letter")
    where = mediabox + (36, 36, -36, -36)
    more = True
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device, None)
        writer.end_page()
    writer.close()


def _render_docx(data: dict, out_path: Path) -> None:
    doc = Document()
    doc.add_heading(str(data.get("full_name") or "Candidate"), level=0)
    contact_parts = [
        p
        for p in [
            data.get("email"),
            data.get("phone"),
            data.get("location"),
            data.get("linkedin"),
            data.get("github"),
            data.get("portfolio"),
        ]
        if p
    ]
    if contact_parts:
        doc.add_paragraph(" | ".join(contact_parts))

    if data.get("summary"):
        doc.add_heading("Summary", level=1)
        doc.add_paragraph(str(data["summary"]))

    if data.get("skills"):
        doc.add_heading("Skills", level=1)
        doc.add_paragraph(", ".join(str(s) for s in data["skills"] if s))

    if data.get("experience"):
        doc.add_heading("Experience", level=1)
        for exp in data["experience"]:
            doc.add_paragraph(f"{exp.get('role', '')} — {exp.get('company', '')} ({exp.get('duration', '')})").bold = True
            for b in exp.get("bullets", []):
                if b:
                    doc.add_paragraph(str(b), style="List Bullet")

    if data.get("projects"):
        doc.add_heading("Projects", level=1)
        for proj in data["projects"]:
            stack = ", ".join(str(s) for s in proj.get("tech_stack", []) if s)
            title = f"{proj.get('name', '')}" + (f" [{stack}]" if stack else "")
            doc.add_paragraph(title).bold = True
            if proj.get("description"):
                doc.add_paragraph(str(proj["description"]))

    if data.get("education"):
        doc.add_heading("Education", level=1)
        for edu in data["education"]:
            doc.add_paragraph(
                f"{edu.get('degree', '')} — {edu.get('institution', '')} ({edu.get('year', '')} {edu.get('gpa', '')})"
            )

    doc.save(str(out_path))
