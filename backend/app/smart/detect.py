"""Source type detection and canonical identity from a URL.

One source reached through different URLs must share one identity, so the same video, paper or repo never
becomes two nodes. Add a new type by adding a detector to DETECTORS (first match wins).
"""

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

KINDS = ("webpage", "youtube", "pdf", "github", "arxiv")

_YT_HOSTS = {"youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com"}
_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_ARXIV_HOSTS = {"arxiv.org", "export.arxiv.org", "www.arxiv.org"}
_ARXIV_NEW = re.compile(r"^(\d{4}\.\d{4,5})(v\d+)?$")
_ARXIV_OLD = re.compile(r"^([a-z\-]+(?:\.[A-Z]{2})?/\d{7})(v\d+)?$")
_GH_RESERVED = {
    "features", "settings", "topics", "marketplace", "pricing", "login", "signup", "explore", "notifications", "pulls",
    "issues", "sponsors", "orgs", "organizations", "about", "enterprise", "search", "collections", "trending", "apps", "new", "codespaces",
}


@dataclass(frozen=True)
class Source:
    kind: str
    key: str  # canonical identity inside a workspace
    ref: dict  # type specific ids: video_id, arxiv_id, owner/repo, ...


def _host(url) -> str:
    return (url.hostname or "").lower().removeprefix("www.")


def _youtube(url) -> Source | None:
    host = _host(url)
    parts = [p for p in url.path.split("/") if p]
    video = None
    if host == "youtu.be" and parts:
        video = parts[0]
    elif host in _YT_HOSTS:
        if url.path == "/watch":
            video = (parse_qs(url.query).get("v") or [None])[0]
        elif len(parts) >= 2 and parts[0] in {"shorts", "embed", "live", "v"}:
            video = parts[1]
    if video and _YT_ID.match(video):
        return Source("youtube", f"youtube:{video}", {"video_id": video})
    return None


def _arxiv(url) -> Source | None:
    if _host(url) not in {h.removeprefix("www.") for h in _ARXIV_HOSTS}:
        return None
    path = url.path
    for prefix in ("/abs/", "/pdf/", "/html/"):
        if path.startswith(prefix):
            ident = path[len(prefix):].strip("/")
            if ident.endswith(".pdf"):
                ident = ident[:-4]
            match = _ARXIV_NEW.match(ident) or _ARXIV_OLD.match(ident)
            if match:
                return Source("arxiv", f"arxiv:{match.group(1).lower()}", {"arxiv_id": match.group(1), "version": (match.group(2) or "")[1:] or None})
    return None


def _github(url) -> Source | None:
    if _host(url) != "github.com":
        return None
    parts = [p for p in url.path.split("/") if p]
    if len(parts) < 2 or parts[0].lower() in _GH_RESERVED:
        return None
    owner, repo = parts[0], parts[1].removesuffix(".git")
    if not repo:
        return None
    return Source("github", f"github:{owner.lower()}/{repo.lower()}", {"owner": owner, "repo": repo})


def _pdf(url) -> Source | None:
    if url.path.lower().endswith(".pdf"):
        return Source("pdf", f"pdf:{_host(url)}{url.path.rstrip('/')}{'?' + url.query if url.query else ''}", {})
    return None


DETECTORS = (_youtube, _arxiv, _github, _pdf)


def detect(raw: str) -> Source:
    url = urlparse((raw or "").strip() if "://" in (raw or "") else f"https://{(raw or '').strip()}")
    for detector in DETECTORS:
        found = detector(url)
        if found:
            return found
    path = url.path.rstrip("/")
    return Source("webpage", f"{_host(url)}{path}{'?' + url.query if url.query else ''}", {})
