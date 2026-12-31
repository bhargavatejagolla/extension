from typing import Any
import httpx
from app.config import settings


def supabase_enabled() -> bool:
    return bool(settings.supabase_url and settings.supabase_secret_key)


def _headers() -> dict[str, str]:
    return {
        "apikey": settings.supabase_secret_key,
        "Authorization": f"Bearer {settings.supabase_secret_key}",
        "Content-Type": "application/json",
        "Prefer": "resolution=merge-duplicates,return=minimal",
    }


async def sync_table_upsert(table: str, payload: dict[str, Any], on_conflict: str | None = None) -> bool:
    if not supabase_enabled():
        return False
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}"
    if on_conflict:
        url += f"?on_conflict={on_conflict}"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, headers=_headers(), json=payload)
            return resp.status_code < 400
    except Exception:
        return False


async def supabase_select(table: str, query: str = "select=*") -> list[dict[str, Any]]:
    if not supabase_enabled():
        return []
    url = f"{settings.supabase_url.rstrip('/')}/rest/v1/{table}?{query}"
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url, headers=_headers())
            if resp.status_code < 400:
                data = resp.json()
                return data if isinstance(data, list) else []
    except Exception:
        pass
    return []
