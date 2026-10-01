"""Comparison data for reports: find the figure each entity has for a metric, with its source and quote.

Order of evidence: the workspace's own pages first, then a public web lookup (Wikipedia) for entities that have
no figure. Numbers are extracted from text (by the LLM when one is configured, otherwise by pattern matching), so
every value carries the sentence it came from and may not be for the same period; the report says so.
"""

import re
from dataclasses import dataclass

import httpx
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.ai.guard import complete_json
from app.ai.organize.relevance import tokens
from app.ai.providers.registry import get_llm, resolve_provider
from app.models import Node
from app.settings import get_settings

METRICS = {
    "profit": r"profit(?:s|ability|able)?|net income|earnings|income",
    "revenue": r"revenue|sales|turnover",
    "valuation": r"valuation|market cap(?:italization)?|worth",
    "funding": r"funding|raised|investment",
    "users": r"users|customers|subscribers|downloads|players|mau|dau",
    "employees": r"employees|headcount|staff",
    "stars": r"stars",
    "price": r"price|cost",
}
_SCALE = {"trillion": 1e12, "t": 1e12, "billion": 1e9, "bn": 1e9, "b": 1e9, "million": 1e6, "mn": 1e6, "m": 1e6, "thousand": 1e3, "k": 1e3}
_NUM = re.compile(r"(?P<cur>[$€£₹]|US\$|USD|INR|EUR|GBP)?\s?(?P<n>\d[\d,]*(?:\.\d+)?)\s?(?P<s>trillion|billion|million|thousand|bn|mn|[TBMK])?\b", re.I)
_HEADERS = {"User-Agent": "WeaveResearch/2.1 (https://github.com/DhairyaJ-ani; local research tool)"}


class MetricItem(BaseModel):
    entity: str
    value: float | None = None
    unit: str = ""
    period: str = ""
    quote: str = ""


class MetricExtraction(BaseModel):
    items: list[MetricItem] = []


@dataclass
class Snippet:
    text: str
    title: str
    url: str
    node_id: str | None
    origin: str


def parse_request(question: str) -> tuple[str | None, list[str]]:
    """(metric, entities) from a request like 'compare WinRAR and OpenAI by profit'."""
    q = question.lower()
    metric = next((name for name, pat in METRICS.items() if re.search(rf"\b(?:{pat})\b", q)), None)
    caps = re.findall(r"\b[A-Z][A-Za-z0-9]+(?:\s[A-Z][A-Za-z0-9]+)*\b", question)
    skip = {"compare", "comparison", "report", "generate", "profit", "revenue", "between", "versus", "the", "and", "make", "show", "which", "what", "how"}
    entities: list[str] = []
    for c in caps:
        c = " ".join(w for i, w in enumerate(c.split()) if not (i == 0 and w.lower() in skip)) or c
        if c.lower() not in skip and c.lower() not in {e.lower() for e in entities}:
            entities.append(c)
    # "x vs y" written in lower case
    m = re.search(r"([\w .]+?)\s+(?:vs\.?|versus|and|against)\s+([\w .]+?)(?:\s+(?:in|on|by|for|profit|revenue)\b|[?.]|$)", question, re.I)
    if m and len(entities) < 2:
        for part in m.groups():
            part = re.sub(r"^(?:compare|comparison|between|of|the)\s+", "", part.strip(), flags=re.I).strip()
            if part and part.lower() not in {e.lower() for e in entities} and len(part.split()) <= 3:
                entities.append(part)
    return metric, entities[:4]


def _to_number(match: re.Match) -> tuple[float, str, str]:
    raw = float(match.group("n").replace(",", ""))
    text, i = match.string, match.start()
    prev = text[i - 1] if i > 0 else ""
    # "-$5.0 billion" or "($5.0 billion)" is a loss; "WinRAR - $4.8 M" is just a separator
    if (prev == "-" and (i < 2 or text[i - 2] in " (:")) or prev == "(":
        raw = -raw
    scale = _SCALE.get((match.group("s") or "").lower(), 1.0)
    cur = (match.group("cur") or "").replace("US$", "$").replace("USD", "$")
    return raw * scale, cur, match.group(0).strip()


def _closest_is(sentence: str, match: re.Match, metric: str) -> bool:
    """True if the requested metric's word is the nearest metric word to this number (and reasonably close)."""
    def nearest(pattern: str) -> int:
        spans = [abs((w.start() + w.end()) // 2 - (match.start() + match.end()) // 2) for w in re.finditer(rf"\b(?:{pattern})\b", sentence, re.I)]
        return min(spans) if spans else 10**6

    mine = nearest(METRICS[metric])
    other = min((nearest(p) for k, p in METRICS.items() if k != metric), default=10**6)
    return mine <= 80 and mine <= other


def regex_extract(entity: str, metric: str, snippets: list[Snippet]) -> MetricItem | None:
    pat = METRICS[metric]
    best: tuple[int, MetricItem, Snippet] | None = None
    for sn in snippets:
        for sent in re.split(r"(?<=[.!?\n])\s+", sn.text):
            if not re.search(re.escape(entity), sent + " " + sn.title, re.I) or not re.search(rf"\b(?:{pat})\b", sent, re.I):
                continue
            for m in _NUM.finditer(sent):
                if not (m.group("cur") or m.group("s")):
                    continue  # bare numbers (years, counts) are not money/size figures
                if not _closest_is(sent, m, metric):
                    continue  # the figure belongs to a different metric (e.g. revenue, when profit was asked)
                value, cur, shown = _to_number(m)
                score = (2 if m.group("cur") else 0) + (1 if re.search(re.escape(entity), sent, re.I) else 0)
                if best is None or score > best[0]:
                    best = (score, MetricItem(entity=entity, value=value, unit=cur or "", quote=sent.strip()[:240]), sn)
    return best[1] if best else None


async def _wikipedia(client: httpx.AsyncClient, entity: str, metric: str) -> list[Snippet]:
    try:
        res = await client.get("https://en.wikipedia.org/w/api.php", params={"action": "query", "list": "search", "srsearch": f"{entity} {metric}", "srlimit": 2, "format": "json"})
        titles = [h["title"] for h in res.json()["query"]["search"]]
        out = []
        for t in titles:
            page = await client.get("https://en.wikipedia.org/w/api.php", params={"action": "query", "prop": "extracts", "explaintext": 1, "titles": t, "format": "json"})
            extract = next(iter(page.json()["query"]["pages"].values())).get("extract", "")[:12000]
            out.append(Snippet(extract, f"{t} - Wikipedia", f"https://en.wikipedia.org/wiki/{t.replace(' ', '_')}", None, "web"))
        return out
    except (httpx.HTTPError, KeyError, ValueError):
        return []


def _workspace_snippets(db: Session, workspace_id: str) -> list[Snippet]:
    out = []
    for n in db.query(Node).filter(Node.workspace_id == workspace_id).all():
        text = " ".join(p for p in [n.title, n.preview or "", (n.content_text or "")[:8000], n.notes or ""] if p)
        out.append(Snippet(text, n.title, n.url, n.id, "workspace"))
    return out


async def gather(db: Session, workspace_id: str, question: str, allow_web: bool = True) -> dict:
    metric, entities = parse_request(question)
    if not metric or len(entities) < 1:
        return {"metric": metric, "entities": entities, "series": [], "missing": entities, "note": "Name the entities and a metric (for example: compare WinRAR and OpenAI by profit)."}
    own = _workspace_snippets(db, workspace_id)
    series, missing = [], []
    hosted = resolve_provider(get_settings()) in {"openai", "anthropic", "ollama", "gemini"}
    async with httpx.AsyncClient(timeout=15, headers=_HEADERS, follow_redirects=True) as client:
        for entity in entities:
            origin_pool = [("workspace", own)]
            if allow_web:
                origin_pool.append(("web", None))
            found = None
            for origin, pool in origin_pool:
                pool = pool if pool is not None else await _wikipedia(client, entity, metric)
                relevant = [s for s in pool if re.search(re.escape(entity), s.text, re.I)]
                item = None
                if hosted and relevant:
                    try:
                        blob = "\n\n".join(f"SOURCE {i}: {s.title}\n{_window(s.text, entity, metric)}" for i, s in enumerate(relevant[:5]))
                        res = await complete_json(
                            get_llm(),
                            f'Extract the {metric} figure for "{entity}" from the sources. Return JSON {{"items": [{{"entity": "...", "value": <number in base units, no scaling>, "unit": "$ or other currency symbol", "period": "e.g. FY2023", "quote": "exact sentence"}}]}}. Only use numbers stated in the sources; return an empty list if none.',
                            [{"role": "user", "content": blob}],
                            MetricExtraction,
                        )
                        item = next((i for i in res.items if i.value is not None and i.quote), None)
                    except Exception:
                        item = None
                if item is None:
                    item = regex_extract(entity, metric, relevant)
                if item:
                    src = next((s for s in relevant if item.quote and item.quote[:60] in s.text), relevant[0])
                    found = {"entity": entity, "value": item.value, "unit": item.unit, "period": item.period, "quote": item.quote, "source": {"title": src.title, "url": src.url, "node_id": src.node_id}, "origin": origin}
                    break
            (series.append(found) if found else missing.append(entity))
    return {"metric": metric, "entities": entities, "series": series, "missing": missing, "note": "Figures are extracted from the quoted sentences; periods and definitions may differ between sources."}


def _window(text: str, entity: str, metric: str, size: int = 1500) -> str:
    m = re.search(re.escape(entity), text, re.I)
    start = max(0, (m.start() if m else 0) - 300)
    return text[start : start + size]


def table_markdown(data: dict) -> str:
    if not data.get("series"):
        return ""
    lines = [f"## Data Comparison: {data['metric'].title()}", "", "| Entity | Value | Source |", "| --- | --- | --- |"]
    for s in data["series"]:
        v = s["value"]
        shown = f"{s['unit']}{v / 1e9:.2f}B" if v >= 1e9 else f"{s['unit']}{v / 1e6:.2f}M" if v >= 1e6 else f"{s['unit']}{v:,.0f}"
        lines.append(f"| {s['entity']} | {shown} | [{s['source']['title']}]({s['source']['url']}) ({s['origin']}) |")
    if data["missing"]:
        lines += ["", "No figure found for: " + ", ".join(data["missing"]) + "."]
    lines += ["", f"_{data['note']}_", ""]
    return "\n".join(lines)
