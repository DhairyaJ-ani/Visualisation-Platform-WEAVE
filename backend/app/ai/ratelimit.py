import time

from fastapi import HTTPException, Request

from app.settings import get_settings

_hits: dict[str, list[float]] = {}


def reset_rate_limit() -> None:
    _hits.clear()


async def limit_ai(request: Request) -> None:
    if request.url.path.endswith("/ai/health"):
        return
    settings = get_settings()
    key = request.client.host if request.client else "local"
    now = time.monotonic()
    recent = [stamp for stamp in _hits.get(key, []) if now - stamp < 60]
    if len(recent) >= settings.ai_rate_limit:
        raise HTTPException(status_code=429, detail="rate_limited")
    recent.append(now)
    _hits[key] = recent
