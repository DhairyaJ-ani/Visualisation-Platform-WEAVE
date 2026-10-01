"""Type-specific enrichment from public data only (no cookies, no tokens, no LLM).

Runs after the node already exists. Any failure leaves the node valid with meta["status"] = "partial"
and a short reason; nothing here can block collection.
"""

import hashlib
import json
import xml.etree.ElementTree as ET

import httpx

from app.database import session
from app.models import Node, utcnow
from app.smart.detect import detect

_ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
_HEADERS = {"User-Agent": "poyon-research/2.1 (local research tool)"}


async def _arxiv(ref: dict) -> dict:
    async with httpx.AsyncClient(timeout=12, headers=_HEADERS, follow_redirects=True) as client:
        res = await client.get("https://export.arxiv.org/api/query", params={"id_list": ref["arxiv_id"]})
        res.raise_for_status()
    entry = ET.fromstring(res.text).find("a:entry", _ATOM)
    if entry is None or entry.find("a:title", _ATOM) is None or not (entry.findtext("a:summary", "", _ATOM) or "").strip():
        raise LookupError("paper not found on arXiv")
    clean = lambda t: " ".join((t or "").split())  # noqa: E731
    return {
        "arxiv_id": ref["arxiv_id"],
        "title": clean(entry.findtext("a:title", "", _ATOM)),
        "authors": [clean(a.findtext("a:name", "", _ATOM)) for a in entry.findall("a:author", _ATOM)],
        "abstract": clean(entry.findtext("a:summary", "", _ATOM)),
        "categories": [c.get("term") for c in entry.findall("a:category", _ATOM) if c.get("term")],
        "published": entry.findtext("a:published", "", _ATOM),
        "updated": entry.findtext("a:updated", "", _ATOM),
        "pdf_url": f"https://arxiv.org/pdf/{ref['arxiv_id']}",
    }


async def _github(ref: dict) -> dict:
    base = f"https://api.github.com/repos/{ref['owner']}/{ref['repo']}"
    headers = {**_HEADERS, "Accept": "application/vnd.github+json"}
    async with httpx.AsyncClient(timeout=12, headers=headers, follow_redirects=True) as client:
        res = await client.get(base)
        if res.status_code in (403, 429):
            raise LookupError("GitHub rate limit reached")
        if res.status_code == 404:
            raise LookupError("repository not found or private")
        res.raise_for_status()
        data = res.json()
        readme = ""
        try:
            raw = await client.get(f"{base}/readme", headers={**headers, "Accept": "application/vnd.github.raw+json"})
            if raw.status_code == 200:
                readme = raw.text[:6000]
        except httpx.HTTPError:
            pass
    return {
        "owner": data["owner"]["login"],
        "repo": data["name"],
        "description": data.get("description") or "",
        "stars": data.get("stargazers_count"),
        "forks": data.get("forks_count"),
        "language": data.get("language"),
        "license": (data.get("license") or {}).get("spdx_id"),
        "topics": data.get("topics") or [],
        "readme": readme,
    }


async def _youtube(ref: dict, url: str) -> dict:
    async with httpx.AsyncClient(timeout=12, headers=_HEADERS) as client:
        res = await client.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={ref['video_id']}", "format": "json"})
        res.raise_for_status()
        data = res.json()
    return {
        "video_id": ref["video_id"],
        "title": data.get("title"),
        "channel": data.get("author_name"),
        "thumbnail": f"https://i.ytimg.com/vi/{ref['video_id']}/hqdefault.jpg",
        "transcript": {"status": "not_fetched"},
    }


def _summary_text(kind: str, meta: dict) -> str:
    if kind == "arxiv":
        return f"{meta['title']}\nAuthors: {', '.join(meta['authors'])}\nCategories: {', '.join(meta['categories'])}\nAbstract: {meta['abstract']}"
    if kind == "github":
        return f"{meta['owner']}/{meta['repo']} - {meta['description']}\nLanguage: {meta['language']}\nTopics: {', '.join(meta['topics'])}\n\n{meta['readme']}"
    return ""


async def enrich_node(node_id: str) -> None:
    db = session()
    try:
        node = db.get(Node, node_id)
        if node is None:
            return
        source = detect(node.url)
        if source.kind not in {"arxiv", "github", "youtube"}:
            return
        meta = {**source.ref, "status": "ok", "fetched_at": utcnow().isoformat()}
        try:
            fetched = await {"arxiv": lambda: _arxiv(source.ref), "github": lambda: _github(source.ref), "youtube": lambda: _youtube(source.ref, node.url)}[source.kind]()
            meta.update(fetched)
            text = _summary_text(source.kind, meta)
            if text and not (node.content_text or "").strip():
                node.content_text = text
                node.content_hash = hashlib.sha256(text.encode()).hexdigest()
                node.ai_status = "pending"
            if source.kind == "arxiv" and (node.title.startswith("arxiv") or node.title == node.domain or node.title.lower().startswith("[")):
                node.title = meta["title"][:300]
            if not node.preview:
                node.preview = (meta.get("abstract") or meta.get("description") or "")[:240]
        except Exception as exc:  # offline, rate limited, private, malformed: node stays valid
            meta["status"] = "partial"
            meta["error"] = str(exc)[:160] or exc.__class__.__name__
        node.meta = json.dumps({**(json.loads(node.meta) if node.meta else {}), **meta})
        node.updated_at = utcnow()
        db.commit()
    finally:
        db.close()
