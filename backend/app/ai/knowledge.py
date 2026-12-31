import json
import re
from app.database.db import get_db


def _tokenize(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9\+\#\.]{2,}", text.lower())}


async def rebuild_career_knowledge(profile: dict) -> dict:
    """Populate knowledge_chunks and knowledge_graph triples from verified profile JSON."""
    chunks: list[tuple[str, str, str, str]] = []
    edges: list[tuple[str, str, str, str]] = []

    candidate = (profile.get("full_name") or "Candidate").strip()

    for skill in profile.get("skills") or []:
        s = str(skill).strip()
        if s:
            edges.append((candidate, "has_skill", s, "profile"))
    if profile.get("skills"):
        chunks.append(
            ("skills", "Technical Skills", ", ".join(str(s) for s in profile["skills"]), json.dumps({"type": "skills"}))
        )

    for exp in profile.get("experience") or []:
        company = str(exp.get("company") or "").strip()
        role = str(exp.get("role") or "").strip()
        duration = str(exp.get("duration") or "").strip()
        bullets = " ".join(str(b) for b in (exp.get("bullets") or []) if b)
        title = f"{role} at {company}".strip()
        content = f"{role} at {company} ({duration}). {bullets}".strip()
        if content:
            chunks.append(("experience", title or "Experience", content, json.dumps({"company": company, "role": role})))
        if company:
            edges.append((candidate, "worked_at", company, "experience"))
        if role and company:
            edges.append((role, "at_company", company, "experience"))

    for proj in profile.get("projects") or []:
        name = str(proj.get("name") or "").strip()
        stack = [str(s).strip() for s in (proj.get("tech_stack") or []) if str(s).strip()]
        desc = str(proj.get("description") or "").strip()
        link = str(proj.get("link") or "").strip()
        content = f"Project {name} [{', '.join(stack)}]: {desc} {link}".strip()
        if content:
            chunks.append(("project", name or "Project", content, json.dumps({"tech_stack": stack})))
        if name:
            edges.append((candidate, "built_project", name, "project"))
            for tech in stack:
                edges.append((tech, "used_in", name, "project"))

    for edu in profile.get("education") or []:
        inst = str(edu.get("institution") or "").strip()
        deg = str(edu.get("degree") or "").strip()
        yr = str(edu.get("year") or "").strip()
        gpa = str(edu.get("gpa") or "").strip()
        content = f"{deg} at {inst} ({yr} {gpa})".strip()
        if content:
            chunks.append(("education", inst or "Education", content, json.dumps({"degree": deg})))
        if inst:
            edges.append((candidate, "studied_at", inst, "education"))

    prefs = profile.get("preferences") or {}
    pref_text = ", ".join(f"{k}: {v}" for k, v in prefs.items() if v)
    if pref_text:
        chunks.append(("preference", "Candidate Preferences", pref_text, json.dumps(prefs)))

    conn = await get_db()
    try:
        await conn.execute("DELETE FROM knowledge_chunks")
        await conn.execute("DELETE FROM knowledge_graph")
        await conn.executemany(
            "INSERT INTO knowledge_chunks (category, title, content, metadata_json) VALUES (?, ?, ?, ?)",
            chunks,
        )
        await conn.executemany(
            "INSERT INTO knowledge_graph (subject, relation, object, source) VALUES (?, ?, ?, ?)",
            edges,
        )
        await conn.commit()
    finally:
        await conn.close()

    return {"chunks": len(chunks), "edges": len(edges)}


async def hybrid_retrieve(query: str, *, top_k: int = 5, categories: list[str] | None = None) -> dict:
    """Combine keyword overlap over knowledge_chunks with 1-hop Career Knowledge Graph expansion."""
    q_tokens = _tokenize(query)
    conn = await get_db()
    try:
        c_cur = await conn.execute("SELECT id, category, title, content, metadata_json FROM knowledge_chunks")
        all_chunks = await c_cur.fetchall()
        g_cur = await conn.execute("SELECT subject, relation, object, source FROM knowledge_graph")
        all_edges = await g_cur.fetchall()
    finally:
        await conn.close()

    matched_edges: list[dict] = []
    graph_boost_terms: set[str] = set()
    for e in all_edges:
        subj = e["subject"]
        obj = e["object"]
        edge_tokens = _tokenize(f"{subj} {obj}")
        if q_tokens & edge_tokens:
            matched_edges.append(
                {"subject": subj, "relation": e["relation"], "object": obj, "source": e["source"]}
            )
            graph_boost_terms.update(_tokenize(obj))
            graph_boost_terms.update(_tokenize(subj))

    expanded_tokens = q_tokens | graph_boost_terms
    scored: list[tuple[float, dict]] = []
    for row in all_chunks:
        if categories and row["category"] not in categories:
            continue
        text_tokens = _tokenize(f"{row['title']} {row['content']}")
        if not text_tokens:
            continue
        direct_hits = len(q_tokens & text_tokens)
        graph_hits = len(expanded_tokens & text_tokens)
        score = direct_hits * 2.0 + graph_hits * 0.6
        if score > 0 or not q_tokens:
            scored.append(
                (
                    score,
                    {
                        "category": row["category"],
                        "title": row["title"],
                        "content": row["content"],
                        "score": round(score, 2),
                    },
                )
            )

    scored.sort(key=lambda x: x[0], reverse=True)
    return {
        "chunks": [item for _, item in scored[:top_k]],
        "graph_edges": matched_edges[:12],
    }
