"""Acceptance Reasoning & Testing: validates agent outputs against retrieved evidence before answering."""

from typing import Any

from app.ai.rag.production_rag import tokenize_terms
from app.ai.store.vector_store import StoredChunk


def run_acceptance_checks(
    answer: str,
    *,
    chunks: list[StoredChunk] | None = None,
    crawled_chunks: list[dict[str, Any]] | None = None,
    citations: list[dict[str, Any]] | None = None,
    has_sources: bool = True,
) -> dict[str, Any]:
    """Verify grounding, citation coverage, and output quality before finalizing an agent answer."""
    clean_answer = (answer or "").strip()
    checks: list[dict[str, Any]] = []
    issues: list[str] = []

    # 1. Substantive output check
    non_empty = len(clean_answer) >= 15
    checks.append({"name": "non_empty_output", "passed": non_empty})
    if not non_empty:
        issues.append("Generated answer is empty or too short.")

    # 2. Evidence grounding check
    evidence_texts = [c.text for c in (chunks or [])] + [c.get("text", "") for c in (crawled_chunks or [])]
    evidence_terms = set(tokenize_terms(" ".join(evidence_texts)))
    answer_terms = tokenize_terms(clean_answer)

    if evidence_terms and answer_terms:
        overlap = sum(1 for t in answer_terms if t in evidence_terms)
        grounding_ratio = round(overlap / max(len(answer_terms), 1), 3)
        grounded = grounding_ratio >= 0.15 or overlap >= 2
    else:
        grounding_ratio = 0.0 if has_sources else 1.0
        grounded = not has_sources

    checks.append({"name": "evidence_grounding", "passed": grounded, "grounding_ratio": grounding_ratio})
    if not grounded:
        issues.append("Low term overlap between answer and retrieved workspace/crawled evidence.")

    # 3. Citation check when workspace sources exist
    cite_ok = (len(citations or []) > 0) or (len(crawled_chunks or []) > 0) or not has_sources
    checks.append({"name": "citation_coverage", "passed": cite_ok, "citation_count": len(citations or [])})
    if not cite_ok:
        issues.append("No source citations attached despite workspace sources being present.")

    passed_count = sum(1 for c in checks if c["passed"])
    confidence = round(passed_count / len(checks), 2)
    return {
        "passed": all(c["passed"] for c in checks),
        "confidence": confidence,
        "checks": checks,
        "issues": issues,
        "verified_evidence_count": len(evidence_texts),
    }
