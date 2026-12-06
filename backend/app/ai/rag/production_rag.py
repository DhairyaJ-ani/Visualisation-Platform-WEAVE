"""Production-grade Multi-Query RAG with tokenization, chunking, Vector DB fusion, and Vector Graph expansion."""

import re
from typing import Any

from sqlalchemy.orm import Session

from app.ai.errors import AIUnavailable
from app.ai.guard import complete_json
from app.ai.providers.registry import get_llm, resolve_provider
from app.ai.rag.graph_expand import expand as graph_expand
from app.ai.rag.retriever import retrieve as vector_retrieve
from app.ai.store.vector_store import StoredChunk
from app.settings import get_settings
from pydantic import BaseModel, Field

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "in", "on", "at", "to", "for", "of", "with", "by", "from", "as",
    "and", "or", "but", "if", "what", "which", "who", "whom", "whose",
    "why", "how", "when", "where", "do", "does", "did", "can", "could",
    "should", "would", "make", "create", "build", "generate", "give",
    "me", "my", "our", "your", "this", "that", "these", "those", "it",
    "about", "into", "over", "under", "between", "all", "any",
}

_TOKEN_RE = re.compile(r"[a-zA-Z0-9_\-]{2,}")


class _QueryList(BaseModel):
    queries: list[str] = Field(default_factory=list)


def tokenize_terms(text: str) -> list[str]:
    """Tokenize text into normalized non-stopword terms."""
    seen: set[str] = set()
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(text or ""):
        low = raw.lower()
        if low in _STOPWORDS or low in seen:
            continue
        seen.add(low)
        tokens.append(low)
    return tokens


def chunk_text_tokens(text: str, *, max_tokens: int = 180, overlap: int = 30) -> list[str]:
    """Token-aware sliding-window chunker for crawled or raw documents."""
    words = (text or "").split()
    if not words:
        return []
    if len(words) <= max_tokens:
        return [" ".join(words)]
    step = max(1, max_tokens - overlap)
    chunks: list[str] = []
    for start in range(0, len(words), step):
        piece = " ".join(words[start : start + max_tokens])
        if piece:
            chunks.append(piece)
        if start + max_tokens >= len(words):
            break
    return chunks


def rule_restructure_queries(question: str, max_queries: int = 4) -> list[str]:
    """Deterministic multi-query decomposition for offline / fallback RAG."""
    clean = (question or "").strip()
    if not clean:
        return []
    terms = tokenize_terms(clean)
    queries = [clean]
    if terms:
        core = " ".join(terms[:8])
        if core.lower() != clean.lower():
            queries.append(core)
        if len(terms) >= 2:
            queries.append(f"methods findings evidence {' '.join(terms[:5])}")
            queries.append(f"dataset metrics results {' '.join(terms[:5])}")
    # Deduplicate preserving order
    out: list[str] = []
    seen: set[str] = set()
    for q in queries:
        k = q.lower().strip()
        if k and k not in seen:
            seen.add(k)
            out.append(q)
        if len(out) >= max_queries:
            break
    return out


async def restructure_queries(question: str, max_queries: int = 4) -> list[str]:
    """Restructure a user prompt into multiple retrieval sub-queries (LLM + deterministic fallback)."""
    base = rule_restructure_queries(question, max_queries=max_queries)
    if resolve_provider(get_settings()) in {"openai", "anthropic", "ollama", "gemini"}:
        try:
            parsed = await complete_json(
                get_llm(),
                "Decompose the research query into 2-4 distinct, concise search sub-queries for vector retrieval. Return JSON {\"queries\": [...]}.",
                [{"role": "user", "content": question}],
                _QueryList,
            )
            merged = [question.strip(), *[q.strip() for q in parsed.queries if q.strip()]]
            seen: set[str] = set()
            out: list[str] = []
            for q in merged:
                low = q.lower()
                if low not in seen:
                    seen.add(low)
                    out.append(q)
                if len(out) >= max_queries:
                    break
            if out:
                return out
        except AIUnavailable:
            pass
    return base


async def multi_query_vector_graph_retrieve(
    db: Session,
    workspace_id: str,
    question: str,
    *,
    k: int = 12,
    node_ids: list[str] | None = None,
) -> dict[str, Any]:
    """Run multi-query vector retrieval, Reciprocal Rank Fusion, and Vector Graph expansion."""
    sub_queries = await restructure_queries(question)
    if not sub_queries:
        return {"queries": [], "chunks": [], "vector_hits": 0, "graph_expanded_count": 0}

    rrf_scores: dict[str, float] = {}
    chunk_by_id: dict[str, StoredChunk] = {}

    per_query_k = max(4, min(k, 8))
    for q in sub_queries:
        hits = await vector_retrieve(workspace_id, q, k=per_query_k, node_ids=node_ids)
        for rank, chunk in enumerate(hits):
            chunk_by_id[chunk.id] = chunk
            rrf_scores[chunk.id] = rrf_scores.get(chunk.id, 0.0) + 1.0 / (60.0 + rank + 1.0)

    ranked_ids = sorted(rrf_scores.keys(), key=lambda cid: rrf_scores[cid], reverse=True)[:k]
    fused_hits = [chunk_by_id[cid] for cid in ranked_ids]
    expanded = await graph_expand(db, workspace_id, fused_hits, cap=4)

    return {
        "queries": sub_queries,
        "chunks": expanded,
        "vector_hits": len(fused_hits),
        "graph_expanded_count": max(0, len(expanded) - len(fused_hits)),
    }
