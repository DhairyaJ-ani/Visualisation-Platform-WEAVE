"""Source credibility signals. These are HEURISTICS from the URL and page, not judgements of truth."""

import re
from urllib.parse import urlparse

ACADEMIC = ("arxiv.org", "doi.org", "nature.com", "science.org", "sciencedirect.com", "springer.com", "ieee.org", "acm.org", "pubmed.ncbi.nlm.nih.gov", "nih.gov", "jstor.org", "biorxiv.org", "medrxiv.org", "semanticscholar.org", "openreview.net")
NEWS = ("reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "nytimes.com", "theguardian.com", "washingtonpost.com", "bloomberg.com", "ft.com", "wsj.com", "cnn.com", "forbes.com", "techcrunch.com", "wired.com", "theverge.com", "arstechnica.com", "cnbc.com", "economist.com")
REFERENCE = ("wikipedia.org", "britannica.com", "wikimedia.org", "investopedia.com")
CODE = ("github.com", "gitlab.com", "stackoverflow.com", "huggingface.co", "npmjs.com", "pypi.org", "readthedocs.io")
SOCIAL = ("reddit.com", "twitter.com", "x.com", "facebook.com", "quora.com", "medium.com", "substack.com", "tumblr.com", "news.ycombinator.com", "discord.com", "linkedin.com")
VIDEO = ("youtube.com", "youtu.be", "vimeo.com", "twitch.tv", "tiktok.com", "spotify.com")

_REFS = re.compile(r"\b(references|bibliography|sources|citations|further reading|works cited)\b", re.I)
_CITE = re.compile(r"\[\d{1,3}\]|doi\.org/|\(\w+ et al\.?,? \d{4}\)|arxiv:\d{4}\.\d{4,5}", re.I)


def _on(host: str, names: tuple) -> bool:
    return any(host == n or host.endswith("." + n) for n in names)


def domain_type(url: str) -> str:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.")
    if host.endswith((".gov", ".gov.uk", ".gov.in", ".mil")) or ".gov." in host:
        return "government"
    if host.endswith((".edu", ".ac.uk", ".ac.in", ".edu.au")) or ".edu." in host or ".ac." in host:
        return "academic"
    for label, names in (("academic", ACADEMIC), ("news", NEWS), ("reference", REFERENCE), ("code", CODE), ("forum / social", SOCIAL), ("video / media", VIDEO)):
        if _on(host, names):
            return label
    if host.endswith(".org"):
        return "organisation"
    return "commercial / other"


def assess(url: str, text: str = "", published: str | None = None, ext_links: int | None = None, has_references: bool | None = None) -> dict:
    cites: bool | None = None
    signals: list[str] = []
    if has_references or (text and _REFS.search(text[-6000:]) and _CITE.search(text)):
        cites, signals = True, ["has a references / citations section"]
    elif ext_links is not None and ext_links >= 8:
        cites, signals = True, [f"links out to {ext_links} other sites"]
    elif text and len(text) > 1500:
        cites, signals = False, ["no references section or citation markers found in the captured text"]
    return {
        "domain_type": domain_type(url),
        "published": (published or "")[:10] or None,
        "cites_sources": cites,
        "signals": signals,
        "heuristic": True,
    }
