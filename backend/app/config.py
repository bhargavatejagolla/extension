import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parent.parent
IS_VERCEL = os.environ.get("VERCEL") == "1"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    openrouter_api_key: str = ""
    openrouter_primary_model: str = "nvidia/nemotron-3.5-super-vl:free"
    openrouter_fallback_model: str = "z-ai/glm-5.3:free"

    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    supabase_url: str = ""
    supabase_secret_key: str = ""
    supabase_publishable_key: str = ""

    app_host: str = "127.0.0.1"
    app_port: int = 8000
    database_path: str = "./data/applypilot.db"
    upload_dir: str = "./data/resumes"

    @property
    def resolved_db_path(self) -> Path:
        if IS_VERCEL:
            return Path("/tmp/applypilot/applypilot.db")
        p = Path(self.database_path)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def resolved_upload_dir(self) -> Path:
        if IS_VERCEL:
            return Path("/tmp/applypilot/resumes")
        p = Path(self.upload_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()


settings = Settings()
