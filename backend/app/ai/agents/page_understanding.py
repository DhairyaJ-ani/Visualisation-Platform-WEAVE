"""Page Understanding Agent: turns captured page text into structured JSON the app can consume."""

import json

from sqlalchemy.orm import Session

from app.ai.guard import complete_json
from app.ai.providers.registry import get_llm
from app.ai.schemas import PageAnalysis
from app.ai.tokens import log_tokens
from app.models import Node, utcnow

SYSTEM = (
    "You analyse one webpage for a research tool. Use only the supplied title and text. "
    "Return JSON with main_topic (2-5 words), keywords (up to 8), page_type "
    "(article, paper, documentation, blog post, video, code repository, forum, product, other), "
    "summary (at most 2 sentences), concepts (up to 6 important concepts) and entities (people, orgs, products named in the text)."
)


def source_text(node: Node, limit: int = 4000) -> str:
    text = (node.content_text or "").strip()
    if not text:
        text = "\n".join(part for part in (node.preview, node.notes) if part and part.strip())
    return text[:limit]


async def analyze_node(db: Session, node: Node, *, force: bool = False) -> dict:
    """Analyse one node and store the result on it. Returns the stored analysis."""
    if node.analysis and not force:
        try:
            cached = json.loads(node.analysis)
            if cached.get("content_hash") == (node.content_hash or ""):
                return cached
        except json.JSONDecodeError:
            pass
    prompt = f"TITLE: {node.title}\nURL: {node.url}\nCONTENT:\n{source_text(node)}"
    log_tokens("page-analysis", prompt)
    parsed = await complete_json(get_llm(), SYSTEM, [{"role": "user", "content": prompt}], PageAnalysis)
    result = {
        "main_topic": parsed.main_topic[:80],
        "keywords": [item[:40] for item in parsed.keywords[:8]],
        "page_type": parsed.page_type[:40],
        "summary": parsed.summary[:500],
        "concepts": [item[:60] for item in parsed.concepts[:6]],
        "entities": [item[:60] for item in parsed.entities[:6]],
        "content_hash": node.content_hash or "",
        "analyzed_at": utcnow().isoformat(),
        "origin": "ai",
    }
    node.analysis = json.dumps(result)
    db.commit()
    return result
