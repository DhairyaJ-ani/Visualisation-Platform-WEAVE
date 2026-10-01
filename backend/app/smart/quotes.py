"""Anchored highlights: a quote keeps a text-fragment link (#:~:text=) that reopens the page at that passage."""

import json
import re
import uuid
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit, urlunsplit


def _enc(text: str) -> str:
    # text-fragment syntax reserves - , & so they must be percent-encoded as well
    return quote(text, safe="").replace("-", "%2D")


def text_fragment_url(url: str, text: str) -> str:
    """Link that opens `url` and scrolls to / highlights `text` (Chrome, Edge, Safari, Firefox 131+)."""
    clean = " ".join(text.split())
    words = clean.split(" ")
    target = _enc(clean) if len(clean) <= 120 or len(words) < 8 else f"{_enc(' '.join(words[:4]))},{_enc(' '.join(words[-4:]))}"
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, f":~:text={target}"))


def _load(raw: str | None) -> list:
    try:
        data = json.loads(raw) if raw else []
    except json.JSONDecodeError:
        return []
    return data if isinstance(data, list) else []


def add_quote(node, text: str) -> dict | None:
    text = " ".join((text or "").split())[:1500]
    if len(text) < 3:
        return None
    items = _load(node.quotes)
    if any(q.get("text") == text for q in items):
        return None
    item = {"id": uuid.uuid4().hex[:10], "kind": "quote", "text": text, "link": text_fragment_url(node.url, text), "at": datetime.now(timezone.utc).isoformat()}
    node.quotes = json.dumps(items + [item])
    return item


def add_moment(node, seconds: float, label: str = "") -> dict | None:
    """A saved moment of a YouTube video, linking to that exact time."""
    from app.smart.detect import detect

    ref = detect(node.url)
    if ref.kind != "youtube" or seconds < 0:
        return None
    sec = int(seconds)
    items = _load(node.quotes)
    if any(q.get("kind") == "moment" and abs(q.get("t", -99) - sec) < 2 for q in items):
        return None
    mm, ss = divmod(sec, 60)
    item = {"id": uuid.uuid4().hex[:10], "kind": "moment", "t": sec, "text": label or f"Moment at {mm}:{ss:02d}", "link": f"https://www.youtube.com/watch?v={ref.ref['video_id']}&t={sec}s", "at": datetime.now(timezone.utc).isoformat()}
    node.quotes = json.dumps(items + [item])
    return item


def remove(node, quote_id: str) -> None:
    node.quotes = json.dumps([q for q in _load(node.quotes) if q.get("id") != quote_id])
