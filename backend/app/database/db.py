import aiosqlite
from app.config import settings


async def get_db() -> aiosqlite.Connection:
    db_path = settings.resolved_db_path
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = await aiosqlite.connect(str(db_path))
    conn.row_factory = aiosqlite.Row
    return conn


async def init_db() -> None:
    settings.resolved_upload_dir.mkdir(parents=True, exist_ok=True)
    conn = await get_db()
    try:
        await conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS resumes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT NOT NULL,
                file_path TEXT NOT NULL,
                file_type TEXT NOT NULL,
                raw_text TEXT NOT NULL,
                is_default INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                profile_json TEXT NOT NULL,
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS qa_memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                question_normalized TEXT NOT NULL,
                question_raw TEXT NOT NULL,
                answer TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'general',
                is_job_specific INTEGER NOT NULL DEFAULT 0,
                job_url TEXT NOT NULL DEFAULT '',
                evidence_json TEXT NOT NULL DEFAULT '[]',
                source TEXT NOT NULL DEFAULT 'user',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS knowledge_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS knowledge_graph (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                subject TEXT NOT NULL,
                relation TEXT NOT NULL,
                object TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'profile',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_title TEXT NOT NULL,
                company TEXT NOT NULL,
                job_url TEXT NOT NULL,
                ats_platform TEXT DEFAULT '',
                match_score INTEGER DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            """
        )
        # Lightweight column migration for existing local DBs
        cursor = await conn.execute("PRAGMA table_info(qa_memory)")
        cols = {row["name"] for row in await cursor.fetchall()}
        if "category" not in cols:
            await conn.execute("ALTER TABLE qa_memory ADD COLUMN category TEXT NOT NULL DEFAULT 'general'")
        if "is_job_specific" not in cols:
            await conn.execute("ALTER TABLE qa_memory ADD COLUMN is_job_specific INTEGER NOT NULL DEFAULT 0")
        if "job_url" not in cols:
            await conn.execute("ALTER TABLE qa_memory ADD COLUMN job_url TEXT NOT NULL DEFAULT ''")
        if "evidence_json" not in cols:
            await conn.execute("ALTER TABLE qa_memory ADD COLUMN evidence_json TEXT NOT NULL DEFAULT '[]'")
        await conn.commit()
    finally:
        await conn.close()
