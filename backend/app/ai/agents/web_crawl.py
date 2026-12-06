"""Contextual Web Crawler for the Analysis Agent: fetches relevant context from workspace URLs and public web search."""

import html
import os
import re
from typing import Any
from urllib.parse import quote_plus, urlparse

import httpx
from sqlalchemy.orm import Session

from app.ai.orchestration.memory import save_memory
from app.ai.rag.production_rag import chunk_text_tokens, tokenize_terms
from app.models import Node

_TAG_RE = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>|<[^>]+>", re.S | re.I)
_WS_RE = re.compile(r"\s+")
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.S | re.I)
_DDG_SNIPPET_RE = re.compile(r'class="result__snippet"[^>]*>(.*?)</a>', re.S | re.I)
_DDG_TITLE_RE = re.compile(r'class="result__a"[^>]*>(.*?)</a>', re.S | re.I)


def _is_safe_public_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").lower()
    if not host or host in {"localhost", "127.0.0.1", "0.0.0.0"} or host.endswith(".local"):
        return False
    return True


def _extract_text(raw_html: str) -> tuple[str, str]:
    title_match = _TITLE_RE.search(raw_html)
    title = html.unescape(_WS_RE.sub(" ", title_match.group(1))).strip()[:200] if title_match else ""
    text = _TAG_RE.sub(" ", raw_html)
    text = html.unescape(_WS_RE.sub(" ", text)).strip()
    return title, text[:12000]


def _build_search_queries(query: str, nodes: list[Node], max_queries: int = 3) -> list[str]:
    """Combine user query with key entity/context terms from workspace nodes."""
    queries: list[str] = []
    q_terms = tokenize_terms(query)
    if q_terms:
        queries.append(" ".join(q_terms[:5]))

    # Extract key context from workspace node titles & notes
    context_blob = " ".join(f"{n.title} {n.notes or ''}" for n in nodes[:8])
    ctx_terms = [t for t in tokenize_terms(context_blob) if t not in q_terms]
    if ctx_terms:
        queries.append(" ".join(ctx_terms[:5]))
    if q_terms and ctx_terms:
        queries.append(" ".join((q_terms[:2] + ctx_terms[:3])[:5]))

    seen: set[str] = set()
    out: list[str] = []
    for item in queries:
        low = item.lower().strip()
        if low and low not in seen:
            seen.add(low)
            out.append(item)
        if len(out) >= max_queries:
            break
    return out


async def crawl_context(
    db: Session,
    workspace_id: str,
    query: str,
    *,
    max_urls: int = 3,
    timeout_s: float = 2.5,
    task_id: str | None = None,
) -> dict[str, Any]:
    """Crawl workspace URLs, Wikipedia, and DuckDuckGo search results concurrently."""
    if os.getenv("WEAVE_WEB_CRAWL", "true").strip().lower() in {"0", "false", "no", "off"}:
        return {"enabled": False, "crawled": [], "chunks": [], "errors": []}

    import asyncio

    nodes = db.query(Node).filter(Node.workspace_id == workspace_id).order_by(Node.created_at.desc()).all()
    search_queries = _build_search_queries(query, nodes, max_queries=2)

    crawled: list[dict[str, Any]] = []
    all_chunks: list[dict[str, Any]] = []
    errors: list[str] = []

    async with httpx.AsyncClient(timeout=timeout_s, follow_redirects=True) as client:
        async def _fetch_node(n: Node) -> None:
            try:
                resp = await client.get(n.url, headers={"User-Agent": "WeaveResearchBot/1.0"})
                resp.raise_for_status()
                title, text = _extract_text(resp.text)
                if text:
                    chunks = chunk_text_tokens(text, max_tokens=160, overlap=25)
                    crawled.append({"url": n.url, "title": title or n.title, "snippet": text[:400], "chunk_count": len(chunks)})
                    for idx, chunk in enumerate(chunks[:3]):
                        all_chunks.append({"url": n.url, "title": title or n.title, "chunk_idx": idx, "text": chunk})
            except Exception as exc:
                errors.append(f"{n.url}: {type(exc).__name__}")

        async def _fetch_wiki(sq: str) -> None:
            try:
                wiki_url = (
                    "https://en.wikipedia.org/w/api.php"
                    f"?action=query&list=search&srsearch={quote_plus(sq)}&srlimit=1&format=json"
                )
                w_resp = await client.get(wiki_url, headers={"User-Agent": "WeaveResearchBot/1.0"})
                w_resp.raise_for_status()
                hits = (w_resp.json().get("query") or {}).get("search") or []
                for hit in hits[:1]:
                    page_title = hit.get("title", "")
                    if not page_title:
                        continue
                    sum_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{quote_plus(page_title.replace(' ', '_'))}"
                    s_resp = await client.get(sum_url, headers={"User-Agent": "WeaveResearchBot/1.0"})
                    if s_resp.status_code == 200:
                        extract = (s_resp.json().get("extract") or "").strip()
                        if extract:
                            chunks = chunk_text_tokens(extract, max_tokens=160, overlap=25)
                            page_url = (s_resp.json().get("content_urls") or {}).get("desktop", {}).get("page") or sum_url
                            crawled.append({"url": page_url, "title": page_title, "snippet": extract[:400], "chunk_count": len(chunks)})
                            for idx, chunk in enumerate(chunks[:3]):
                                all_chunks.append({"url": page_url, "title": page_title, "chunk_idx": idx, "text": chunk})
            except Exception as exc:
                errors.append(f"wikipedia({sq}): {type(exc).__name__}")

        async def _fetch_ddg(sq: str) -> None:
            try:
                ddg_url = f"https://html.duckduckgo.com/html/?q={quote_plus(sq)}"
                d_resp = await client.get(ddg_url, headers={"User-Agent": "Mozilla/5.0"})
                d_resp.raise_for_status()
                titles = [_TAG_RE.sub("", html.unescape(m)).strip() for m in _DDG_TITLE_RE.findall(d_resp.text)]
                snippets = [_TAG_RE.sub("", html.unescape(m)).strip() for m in _DDG_SNIPPET_RE.findall(d_resp.text)]
                combined_text = " ".join(
                    f"{titles[i] if i < len(titles) else ''}: {snippets[i]}"
                    for i in range(min(len(snippets), 4))
                ).strip()
                if combined_text:
                    chunks = chunk_text_tokens(combined_text, max_tokens=160, overlap=25)
                    crawled.append({"url": ddg_url, "title": f"Web search: {sq}", "snippet": combined_text[:400], "chunk_count": len(chunks)})
                    for idx, chunk in enumerate(chunks[:3]):
                        all_chunks.append({"url": ddg_url, "title": f"Web search: {sq}", "chunk_idx": idx, "text": chunk})
            except Exception as exc:
                errors.append(f"ddg({sq}): {type(exc).__name__}")

        coros = [
            _fetch_node(n)
            for n in nodes[:2]
            if n.url and _is_safe_public_url(n.url) and not (n.content_text or "").strip()
        ]
        for sq in search_queries[:2]:
            coros.append(_fetch_wiki(sq))
            coros.append(_fetch_ddg(sq))
        await asyncio.gather(*coros)

    crawled = crawled[:max_urls]

    # Persist crawled discoveries to ResearchMemory as ai_suggestion (unverified external web context)
    for item in crawled[:3]:
        try:
            save_memory(
                db,
                workspace_id=workspace_id,
                task_id=task_id,
                memory_type="research_direction",
                title=f"Web context: {item['title'][:180]}",
                content=f"{item['snippet']} (Source: {item['url']})",
                tags=["web_crawl", "external_context"],
                metadata={"url": item["url"]},
                verification_status="ai_suggestion",
                source_agent="web_crawl",
            )
        except Exception:
            pass

    return {
        "enabled": True,
        "search_queries": search_queries,
        "crawled": crawled,
        "chunks": all_chunks,
        "errors": errors,
    }
