"""Workspace topic profile, page relevance, and evidence-based pairing.

Everything here is deterministic and runs offline. An LLM is only consulted for borderline pages.
"""

import json
import math
import re
from dataclasses import dataclass, field

import numpy as np

from app.ai.organize import config as C
from app.models import Edge, Node

_WORD = re.compile(r"[A-Za-z][A-Za-z0-9'\-]{2,}")
_ENTITY = re.compile(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-zA-Z0-9]{2,}(?:\s[A-Z][a-zA-Z0-9]{2,})*)\b")


def _stem(token: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if token.endswith(suffix) and len(token) - len(suffix) >= 4:
            return token[: -len(suffix)]
    return token


def tokens(text: str) -> list[str]:
    out = []
    for raw in _WORD.findall(text or ""):
        word = raw.lower().strip("'-")
        if word in C.STOPWORDS or word in C.BOILERPLATE or len(word) < 3:
            continue
        out.append(_stem(word))
    return out


def entities(text: str) -> set[str]:
    """Capitalised names (e.g. 'Hsin', 'Wuthering Waves'), minus platform boilerplate and stop-words, lower-cased."""
    found: set[str] = set()
    for match in _ENTITY.findall(text or ""):
        words = [w for w in match.split() if w.lower() not in C.STOPWORDS and w.lower() not in C.BOILERPLATE]
        if words:
            found.add(_stem(" ".join(words).lower()) if len(words) == 1 else " ".join(w.lower() for w in words))
    # Also treat title-cased words from ALL-CAPS-free titles; the title is passed separately by callers.
    return found


def page_text(node: Node) -> tuple[str, str]:
    """(title, body). Body is the description/preview, captured text and fetched metadata."""
    meta = {}
    try:
        meta = json.loads(node.meta) if node.meta else {}
    except json.JSONDecodeError:
        pass
    extra = " ".join(
        str(v) for k, v in meta.items() if k in {"channel", "description", "abstract", "language", "owner"} and v
    ) + " " + " ".join(meta.get("authors", []) + meta.get("topics", []) + meta.get("categories", []))
    body = " ".join(part for part in [node.preview or "", (node.content_text or "")[:4000], extra] if part)
    return node.title or "", body


@dataclass
class Doc:
    node_id: str
    terms: list[str]
    ents: set[str]
    title_terms: set[str]
    surface: dict = field(default_factory=dict)  # stem -> readable word, for labels


def make_doc(node: Node) -> Doc:
    title, body = page_text(node)
    title_terms = set(tokens(title))
    ents = entities(f"x {title}. {body[:2000]}")
    # Titles are often lower/upper case ("HSIN GUIDE"): treat distinctive title words as entities too.
    for word in title_terms:
        if word not in C.GENERIC_TERMS and len(word) > 3:
            ents.add(word)
    surface = {}
    for raw in _WORD.findall(f"{title} {body[:2000]}"):
        word = raw.lower().strip("'-")
        if word not in C.STOPWORDS and word not in C.BOILERPLATE:
            surface.setdefault(_stem(word), word)
    return Doc(node.id, tokens(title) * 3 + tokens(body), ents, title_terms, surface)


def _tfidf(rows: list[list[str]]) -> tuple[np.ndarray, list[str]]:
    vocab = sorted({t for row in rows for t in row})
    index = {t: i for i, t in enumerate(vocab)}
    tf = np.zeros((len(rows), len(vocab)))
    for r, row in enumerate(rows):
        for t in row:
            tf[r, index[t]] += 1
    df = (tf > 0).sum(axis=0)
    idf = np.log((1 + len(rows)) / (1 + df)) + 1
    mat = np.log1p(tf) * idf
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1
    return mat / norms, vocab


def _meaningful(shared: set[str]) -> set[str]:
    return {t for t in shared if t not in C.GENERIC_TERMS}


@dataclass
class Relevance:
    node_id: str
    status: str  # relevant | off_topic | unknown
    score: float
    shared_terms: list[str] = field(default_factory=list)
    shared_entities: list[str] = field(default_factory=list)
    reason: str = ""
    borderline: bool = False

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "score": round(self.score, 3),
            "shared_terms": self.shared_terms[:8],
            "shared_entities": self.shared_entities[:5],
            "reason": self.reason,
            "method": "tfidf",
        }


def _profile_rows(workspace_name: str, description: str, notes: str, docs: dict[str, Doc], weights: dict[str, float], skip: str | None):
    """Weighted bag of terms/entities: workspace text counts most, then pages by centrality."""
    terms: list[str] = []
    ents: set[str] = set()
    base = tokens(f"{workspace_name} {workspace_name} {description} {notes}")
    terms += base * 3
    ents |= set(base)
    pages = 0
    for node_id, doc in docs.items():
        if node_id == skip:
            continue
        pages += 1
        w = max(1, int(round(weights.get(node_id, 1))))
        terms += doc.terms * w
        ents |= doc.ents
    return terms, ents, pages


def score_relevance(
    nodes: list[Node],
    workspace_name: str,
    description: str = "",
    notes: str = "",
    edges: list[Edge] | None = None,
) -> dict[str, Relevance]:
    docs = {n.id: make_doc(n) for n in nodes}
    degree: dict[str, int] = {}
    for e in edges or []:
        if (e.status or "active") == "active":
            degree[e.source_id] = degree.get(e.source_id, 0) + 1
            degree[e.target_id] = degree.get(e.target_id, 0) + 1
    weights = {nid: 1 + degree.get(nid, 0) for nid in docs}
    out: dict[str, Relevance] = {}
    for node in nodes:
        doc = docs[node.id]
        prof_terms, prof_ents, others = _profile_rows(workspace_name, description, notes, docs, weights, node.id)
        if others < C.MIN_PROFILE_PAGES:
            out[node.id] = Relevance(node.id, "unknown", 1.0, reason="Too few pages to judge relevance yet.")
            continue
        mat, vocab = _tfidf([prof_terms, doc.terms])
        score = float(mat[0] @ mat[1])
        shared = _meaningful(set(doc.terms) & set(prof_terms))
        shared_ents = {e for e in doc.ents if e in prof_ents or e in set(prof_terms)}
        # "Meaningful" evidence: distinctive terms from the page that the workspace also talks about.
        evidence_ok = len(shared) >= C.MIN_PROFILE_TERMS and score >= C.RELEVANCE_MIN / 2 or len(shared_ents) >= C.MIN_PROFILE_ENTITIES and score >= C.RELEVANCE_MIN / 2
        if score >= C.RELEVANCE_MIN and (evidence_ok or len(shared_ents) >= 1):
            status, reason = "relevant", f"Matches the workspace topic ({', '.join(sorted(shared_ents or shared)[:3])})."
        else:
            status = "off_topic"
            reason = f"Little overlap with this workspace's topic (score {score:.2f}, {len(shared)} shared terms)."
        borderline = abs(score - C.RELEVANCE_MIN) <= C.BORDERLINE_BAND
        out[node.id] = Relevance(node.id, status, score, sorted(shared), sorted(shared_ents), reason, borderline)
    return out


@dataclass
class Pair:
    a: str
    b: str
    score: float
    shared_terms: list[str]
    shared_entities: list[str]
    surface: dict = field(default_factory=dict)

    def _show(self, word: str) -> str:
        return " ".join(self.surface.get(w, w) for w in word.split()).title()

    @property
    def topic(self) -> str:
        shown: list[str] = []
        for w in self.shared_entities + self.shared_terms:
            text = self._show(w)
            if not any(text.lower() in other.lower() for other in shown):  # "Waves" is already in "Wuthering Waves"
                shown.append(text)
            if len(shown) == 2:
                break
        return ", ".join(shown)

    @property
    def label(self) -> str:
        return f"Both about {self.topic}"

    @property
    def reason(self) -> str:
        shared = ", ".join(self._show(w).lower() for w in (self.shared_entities + [t for t in self.shared_terms if t not in self.shared_entities])[:6])
        return f"Both about {self.topic}. Shared: {shared}. Similarity {self.score:.2f}."


def candidate_pairs(nodes: list[Node], vectors: dict[str, list[float]] | None = None, only: str | None = None) -> list[Pair]:
    """Pairs with real evidence: similarity above the floor AND enough shared meaningful terms/entities."""
    docs = [make_doc(n) for n in nodes]
    if len(docs) < 2:
        return []
    mat, _ = _tfidf([d.terms for d in docs])
    sim = mat @ mat.T
    if vectors and all(d.node_id in vectors for d in docs):
        emb = np.asarray([vectors[d.node_id] for d in docs], dtype=float)
        norms = np.linalg.norm(emb, axis=1, keepdims=True)
        norms[norms == 0] = 1
        emb = emb / norms
        sim = emb @ emb.T  # semantic embeddings available: they decide similarity; terms still gate it
    pairs: list[Pair] = []
    for i in range(len(docs)):
        for j in range(i + 1, len(docs)):
            if only and only not in (docs[i].node_id, docs[j].node_id):
                continue
            score = float(sim[i, j])
            if score < C.PAIR_MIN_SIMILARITY:
                continue
            terms = _meaningful(set(docs[i].terms) & set(docs[j].terms))
            ents = {e for e in docs[i].ents & docs[j].ents if e not in C.GENERIC_TERMS}
            if len(ents) < C.PAIR_MIN_SHARED_ENTITIES and len(terms) < C.PAIR_MIN_SHARED_TERMS:
                continue
            if not ents and not terms:
                continue
            ordered_terms = sorted(terms, key=lambda t: -(docs[i].terms.count(t) + docs[j].terms.count(t)))
            surface = {**docs[i].surface, **docs[j].surface}
            ordered_ents = sorted(ents, key=lambda e: (-len(e.split()), -sum(docs[i].terms.count(w) + docs[j].terms.count(w) for w in e.split()), e))
            pairs.append(Pair(docs[i].node_id, docs[j].node_id, score, ordered_terms, ordered_ents, surface))
    # keep each page's strongest links only
    pairs.sort(key=lambda p: -p.score)
    taken: dict[str, int] = {}
    kept = []
    for p in pairs:
        if taken.get(p.a, 0) >= C.MAX_LINKS_PER_PAGE or taken.get(p.b, 0) >= C.MAX_LINKS_PER_PAGE:
            continue
        taken[p.a] = taken.get(p.a, 0) + 1
        taken[p.b] = taken.get(p.b, 0) + 1
        kept.append(p)
    return kept


def topic_clusters(nodes: list[Node], pairs: list[Pair]) -> list[tuple[str, list[str]]]:
    """Connected components of the evidence-based pair graph, labelled by their most shared entity/term."""
    sim: dict[frozenset, float] = {frozenset((p.a, p.b)): p.score for p in pairs}
    clusters: list[list[str]] = [[n.id] for n in nodes]

    def avg(x: list[str], y: list[str]) -> float:
        return sum(sim.get(frozenset((a, b)), 0.0) for a in x for b in y) / (len(x) * len(y))

    while len(clusters) > 1:
        best, bi, bj = 0.0, -1, -1
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                s_ = avg(clusters[i], clusters[j])
                if s_ > best:
                    best, bi, bj = s_, i, j
        if best < C.CLUSTER_MIN_SIMILARITY:
            break
        clusters[bi] += clusters.pop(bj)
    strong = pairs
    groups = {str(i): members for i, members in enumerate(clusters)}
    result = []
    for members in groups.values():
        if len(members) < C.CLUSTER_MIN_SIZE:
            continue
        counts: dict[str, int] = {}
        for p in strong:
            if p.a in members and p.b in members:
                for w in (p.shared_entities or p.shared_terms)[:3]:
                    counts[w] = counts.get(w, 0) + 1
        label = "Related pages"
        if counts:
            top = max(counts, key=counts.get)
            label = next(p for p in strong if top in (p.shared_entities + p.shared_terms))._show(top)
        result.append((label, members))
    return result
