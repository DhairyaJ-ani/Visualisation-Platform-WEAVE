"""Find a wallpaper-style image for a topic by searching openly licensed image sources at request time.

Nothing is bundled or hardcoded: the topic is turned into queries, canonicalised through Wikipedia search
(so "wuwa" can find "Wuthering Waves"), then searched on Openverse and Wikimedia Commons. Only wide, large images
are accepted, and attribution is returned so it can be shown to the user.
"""

import hashlib
import re
from pathlib import Path

import httpx

HEADERS = {"User-Agent": "PoyonResearch/2.1 (https://github.com/DhairyaJ-ani; local research tool, wallpaper lookup) httpx"}
MIN_W, MIN_RATIO = 1280, 1.4


class NoWallpaper(Exception):
    pass


def _ok(width, height) -> bool:
    return bool(width and height and width >= MIN_W and width / height >= MIN_RATIO)


async def _wiki_titles(client: httpx.AsyncClient, topic: str) -> list[str]:
    try:
        res = await client.get("https://en.wikipedia.org/w/api.php", params={"action": "opensearch", "search": topic, "limit": 3, "format": "json"})
        res.raise_for_status()
        return [t for t in res.json()[1] if t.lower() != topic.lower()]
    except (httpx.HTTPError, ValueError, IndexError):
        return []


async def _openverse(client: httpx.AsyncClient, query: str) -> list[dict]:
    try:
        res = await client.get(
            "https://api.openverse.org/v1/images/",
            params={"q": query, "aspect_ratio": "wide", "size": "large", "page_size": 20, "mature": "false"},
        )
        res.raise_for_status()
    except httpx.HTTPError:
        return []
    out = []
    for r in res.json().get("results", []):
        if _ok(r.get("width"), r.get("height")) and r.get("thumbnail"):
            out.append(
                {
                    "url": r.get("url") or r["thumbnail"],
                    "fallback": r["thumbnail"],
                    "title": r.get("title") or "",
                    "creator": r.get("creator") or "unknown",
                    "license": f"{(r.get('license') or '').upper()} {r.get('license_version') or ''}".strip(),
                    "page": r.get("foreign_landing_url") or r.get("url"),
                    "source": "Openverse",
                    "score": (r.get("width") or 0) / 1000,
                    "text": f"{r.get('title') or ''} {' '.join(t.get('name', '') for t in r.get('tags') or [])}".lower(),
                }
            )
    return out


async def _commons(client: httpx.AsyncClient, query: str) -> list[dict]:
    try:
        res = await client.get(
            "https://commons.wikimedia.org/w/api.php",
            params={
                "action": "query", "generator": "search", "gsrsearch": f"{query} filetype:bitmap", "gsrnamespace": 6, "gsrlimit": 20,
                "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": 1600, "format": "json",
            },
        )
        res.raise_for_status()
    except httpx.HTTPError:
        return []
    out = []
    for page in (res.json().get("query", {}).get("pages") or {}).values():
        info = (page.get("imageinfo") or [{}])[0]
        if _ok(info.get("width"), info.get("height")) and info.get("thumburl"):
            meta = info.get("extmetadata", {})
            strip = lambda k: re.sub(r"<[^>]+>", "", (meta.get(k) or {}).get("value", ""))  # noqa: E731
            out.append(
                {
                    "url": info["thumburl"], "title": page.get("title", "").removeprefix("File:"), "creator": strip("Artist")[:80] or "unknown",
                    "license": strip("LicenseShortName"), "page": info.get("descriptionurl"), "source": "Wikimedia Commons", "score": info["width"] / 1000,
                    "text": page.get("title", "").lower(),
                }
            )
    return out


WALLPAPER_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "wallpapers"


async def _download(client: httpx.AsyncClient, found: dict) -> str | None:
    """Fetch the image once and keep it locally, so the page never hotlinks and a dead URL can't break the group."""
    for url in [found["url"], found.get("fallback")]:
        if not url:
            continue
        try:
            res = await client.get(url, timeout=25)
            kind = res.headers.get("content-type", "")
            if res.status_code == 200 and kind.startswith("image/") and 20_000 < len(res.content) < 12_000_000:
                WALLPAPER_DIR.mkdir(parents=True, exist_ok=True)
                name = hashlib.sha1(res.content).hexdigest()[:16] + (".png" if "png" in kind else ".webp" if "webp" in kind else ".jpg")
                (WALLPAPER_DIR / name).write_bytes(res.content)
                return name
        except httpx.HTTPError:
            continue
    return None


async def find_wallpaper(topic: str, hints: list[str] | None = None) -> dict:
    topic = " ".join((topic or "").split())
    if not topic:
        raise NoWallpaper("No topic given")
    async with httpx.AsyncClient(timeout=12, headers=HEADERS, follow_redirects=True) as client:
        hint_words = [h.lower() for h in (hints or []) if h]
        queries = [f"{topic} {' '.join(hint_words[:2])}".strip()] if hint_words else []
        if hint_words:
            queries.append(" ".join(hint_words[:3]))
        queries.append(topic)
        for title in await _wiki_titles(client, topic):
            queries.append(title)
        words = topic.split()
        if len(words) > 2:
            queries.append(" ".join(words[:2]))
        for query in queries:
            found = await _openverse(client, query) + await _commons(client, query)
            if found:
                topic_words = {w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", f"{topic} {' '.join(hint_words)}")}
                relevance = lambda r: sum(w in r.get("text", "") for w in topic_words)  # noqa: E731
                # Commons search is fuzzy: keep its results only when the file name mentions the topic.
                found = [r for r in found if r["source"] != "Wikimedia Commons" or relevance(r) > 0]
                if not found:
                    continue
                ranked = sorted(found, key=lambda r: (relevance(r), r["score"]), reverse=True)
                if relevance(ranked[0]) == 0 and len(query.split()) < 2 and query != queries[-1]:
                    continue  # nothing on-topic for this query; try the next phrasing
                for best in ranked[:5]:
                    name = await _download(client, best)
                    if name:
                        return {k: v for k, v in best.items() if k not in {"text", "fallback"}} | {"query": query, "file": name}
    raise NoWallpaper(f"No suitable openly licensed wallpaper found for “{topic}”. Try a more specific topic.")


def group_hints(titles: list[str]) -> list[str]:
    """Words most of a group's page titles share: they steer the image search toward the real subject."""
    from collections import Counter

    from app.ai.organize import config as C

    counts = Counter(w for t in titles for w in set(re.findall(r"[a-z]{4,}", t.lower())) if w not in C.STOPWORDS and w not in C.BOILERPLATE and w not in C.GENERIC_TERMS)
    return [w for w, c in counts.most_common(3) if c >= max(1, len(titles) // 2)]


async def ensure_backgrounds(workspace_id: str, limit: int = 6) -> int:
    """Give every group without a backdrop one found online. Failures are skipped silently."""
    import json

    from app.database import session
    from app.models import Group, Node

    db = session()
    done = 0
    try:
        groups = db.query(Group).filter(Group.workspace_id == workspace_id, Group.status == "active", Group.bg_image.is_(None)).limit(limit).all()
        for group in groups:
            titles = [n.title for n in db.query(Node).filter(Node.group_id == group.id).all()]
            try:
                found = await find_wallpaper(group.name, group_hints(titles))
            except Exception:
                continue
            group.bg_topic, group.bg_image, group.bg_enabled = group.name[:200], f"/api/wallpapers/{found['file']}", True
            group.bg_credit = json.dumps({k: found.get(k) for k in ("title", "creator", "license", "page", "source", "query")})
            db.commit()
            done += 1
    finally:
        db.close()
    return done
