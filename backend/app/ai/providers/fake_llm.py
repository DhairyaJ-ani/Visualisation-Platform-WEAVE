import json
import re

from app.ai.providers.base import Msg


class FakeLLM:
    """Offline stand-in used by tests and the default demo configuration."""

    def __init__(self) -> None:
        self.calls = 0

    async def complete(
        self,
        system: str,
        messages: list[Msg],
        *,
        json_schema: dict | None = None,
        max_tokens: int = 1000,
    ) -> str:
        self.calls += 1
        last = messages[-1]["content"] if messages else ""
        title = (json_schema or {}).get("title", "")
        if "standalone question" in system.lower():
            return _last_line(last)
        if title == "PageAnalysis":
            return json.dumps(_heuristic_analysis(last))
        if title == "AgentPlan":
            return "not json"
        if title == "SuggestionReasons":
            items = [
                {"a": a, "b": b, "reason": "Both pages discuss a shared concept."}
                for a, b in re.findall(r"PAIR (\S+) (\S+)", last)
            ]
            return json.dumps({"items": items})
        if title == "ClusterLabel":
            label = _frequent_term(last) or "Shared Theme"
            return json.dumps({"label": label, "description": f"These pages discuss {label.lower()}."})
        if title == "GeneratedNotes":
            node_id = "unknown"
            match = re.search(r"NODE (\S+)", last)
            if match:
                node_id = match.group(1)
            quote = "quoted evidence from the source"
            return json.dumps(
                {
                    "summary": "A concise summary of the supplied source.",
                    "key_points": ["The source covers the main idea."],
                    "evidence": [{"quote": quote, "node_id": node_id}],
                    "related_topics": ["Shared Theme"],
                    "open_questions": ["What should be verified next?"],
                }
            )
        if title == "InsightsNarrative":
            return json.dumps(
                {
                    "key_clusters": ["main component"],
                    "hub_sources": ["hub"],
                    "isolated_sources": ["isolated"],
                    "potential_gaps": ["A suggested gap between the topic labels."],
                }
            )
        if title == "SectionBody":
            return json.dumps({"text": "This section is supported by the workspace sources [1]."})
        if title == "ReportSynthesis":
            return json.dumps(
                {
                    "executive_summary": "The workspace contains cited findings [1].",
                    "key_findings": "The strongest finding is in the collected sources [1].",
                    "open_questions": ["Which claim still needs a source?"],
                    "conclusion": "The current sources support a narrow conclusion [1].",
                }
            )
        if "numbered sources" in system:
            source_blob = last.lower().split("question:")[0]
            question = last.lower().split("question:")[-1]
            tokens = re.findall(r"[a-z0-9]{5,}", question)
            if "[1]" not in last or (tokens and not any(token in source_blob for token in tokens)):
                return "Not found in this workspace."
            return "The workspace sources cover this [1]."
        return "ok"

    async def stream(self, system: str, messages: list[Msg], max_tokens: int = 1000):
        text = await self.complete(system, messages, max_tokens=max_tokens)
        for word in text.split(" "):
            if word:
                yield word + " "


def _frequent_term(text: str) -> str:
    stop = {"these", "pages", "label", "cluster", "share", "title", "snippet", "both", "discuss"}
    counts: dict[str, int] = {}
    for token in re.findall(r"[a-z]{4,}", text.lower()):
        if token in stop:
            continue
        counts[token] = counts.get(token, 0) + 1
    if not counts:
        return ""
    word = max(counts, key=counts.get)
    return word.title()


def _last_line(text: str) -> str:
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    return lines[-1] if lines else text.strip()


_STOP = set(
    "the and for with that this from have are was were will your you not but can all any has had its they their about into than then there which "
    "what when where how why who also more most some such only other over very just like been being would could should these those them our out use used using".split()
)


def _keywords(text: str, limit: int = 8) -> list[str]:
    counts: dict[str, int] = {}
    for token in re.findall(r"[a-zA-Z][a-zA-Z\-]{3,}", text.lower()):
        if token in _STOP:
            continue
        counts[token] = counts.get(token, 0) + 1
    return [word for word, _n in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:limit]]


def _page_type(url: str, text: str) -> str:
    haystack = f"{url} {text[:300]}".lower()
    for needle, kind in (
        ("arxiv", "paper"),
        ("doi.org", "paper"),
        ("docs.", "documentation"),
        ("/docs", "documentation"),
        ("github.com", "code repository"),
        ("youtube.com", "video"),
        ("wikipedia", "encyclopedia"),
        ("/blog", "blog post"),
        ("medium.com", "blog post"),
    ):
        if needle in haystack:
            return kind
    return "article"


def _heuristic_analysis(prompt: str) -> dict:
    """Deterministic page analysis used offline. It reads only the supplied page text."""
    title = ""
    url = ""
    body = prompt
    match = re.search(r"TITLE: (.*)", prompt)
    if match:
        title = match.group(1).strip()
    match = re.search(r"URL: (.*)", prompt)
    if match:
        url = match.group(1).strip()
    if "CONTENT:" in prompt:
        body = prompt.split("CONTENT:", 1)[1]
    words = _keywords(f"{title} {title} {body}")
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", body.strip()) if len(part.strip()) > 30]
    summary = " ".join(sentences[:2])[:400] or title
    entities = []
    for name in re.findall(r"\b[A-Z][a-zA-Z0-9]+(?:\s[A-Z][a-zA-Z0-9]+)*\b", body[:4000]):
        if name not in entities and len(name) > 3 and name.lower() not in _STOP:
            entities.append(name)
        if len(entities) >= 6:
            break
    return {
        "main_topic": (words[0] if words else title or "Untitled").title(),
        "keywords": words,
        "page_type": _page_type(url, body),
        "summary": summary,
        "concepts": words[:5],
        "entities": entities,
    }


class ExtractiveLLM(FakeLLM):
    """No-key mode. Structured tasks use deterministic heuristics; answers quote the retrieved sources.

    It never invents content: every sentence it returns is copied from the sources it was given,
    and keywords are counted from them.
    """

    async def complete(self, system, messages, *, json_schema=None, max_tokens=1000):
        last = messages[-1]["content"] if messages else ""
        title = (json_schema or {}).get("title", "")
        if "numbered sources" in system:
            return _extractive_answer(last)
        handler = {
            "SuggestionReasons": _reasons_json,
            "GeneratedNotes": _notes_json,
            "InsightsNarrative": _insights_json,
            "SectionBody": _section_json,
            "ReportSynthesis": _synthesis_json,
        }.get(title)
        if handler:
            self.calls += 1
            return json.dumps(handler(last))
        return await super().complete(system, messages, json_schema=json_schema, max_tokens=max_tokens)


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text.strip()) if len(part.strip()) > 25]


def _top_sentences(text: str, count: int) -> list[str]:
    terms = _keywords(text, 8)
    ranked = sorted(_sentences(text), key=lambda sentence: -sum(term in sentence.lower() for term in terms))
    return ranked[:count]


def _reasons_json(prompt: str) -> dict:
    items = []
    for a, b, a_text, b_text in re.findall(r"PAIR (\S+) (\S+)\nA: (.*?)\nB: (.*?)(?=\nPAIR |\Z)", prompt, flags=re.S):
        shared = [w for w in _keywords(a_text, 12) if w in set(_keywords(b_text, 12))][:3]
        reason = f"Both pages discuss {', '.join(shared)}." if shared else "These pages use similar vocabulary."
        items.append({"a": a, "b": b, "reason": reason, "relation": "related"})
    return {"items": items}


def _notes_json(prompt: str) -> dict:
    node_ids = re.findall(r"NODE (\S+)", prompt)
    body = re.sub(r"NODE \S+( \([^)]*\))?", "", prompt)
    picks = _top_sentences(body, 4)
    keywords = _keywords(body, 5)
    return {
        "summary": " ".join(picks[:2]) or "No readable text was captured for this source.",
        "key_points": [s[:220] for s in picks[:3]],
        "evidence": [{"quote": " ".join(s.split()[:25]), "node_id": node_ids[0] if node_ids else "unknown"} for s in picks[:2]],
        "related_topics": [w.title() for w in keywords],
        "open_questions": [f"What does the source say about {keywords[0]} beyond this excerpt?"] if keywords else [],
    }


def _insights_json(prompt: str) -> dict:
    def line(label: str) -> list[str]:
        match = re.search(rf"^{label} (.*)$", prompt, flags=re.M)
        return [part.strip() for part in match.group(1).split(",") if part.strip()] if match else []

    topics = re.findall(r"^TOPIC (.*?): (.*)$", prompt, flags=re.M)
    isolated = line("ISOLATED")
    gaps = []
    if isolated:
        gaps.append(f"{len(isolated)} source(s) are not connected to anything yet: {', '.join(isolated[:3])}. They may relate to other pages.")
    if len(topics) > 1:
        gaps.append(f"Topics found: {', '.join(label for label, _m in topics[:4])}. Check whether links between them are missing.")
    return {
        "key_clusters": [f"{label}: {members}" for label, members in topics],
        "hub_sources": line("HUBS"),
        "isolated_sources": isolated,
        "potential_gaps": gaps,
    }


def _section_json(prompt: str) -> dict:
    bullets = []
    for number, title, body in re.findall(r"\[(\d+)\] (.*?)\n(.*?)(?=\n\[\d+\] |\Z)", prompt, flags=re.S):
        picks = _top_sentences(body, 1)
        bullets.append(f"- {title.strip()}: {picks[0] if picks else 'no readable text captured'} [{number}]")
    return {"text": "\n".join(bullets) or "No source text available."}


def _synthesis_json(prompt: str) -> dict:
    sections = re.findall(r"^## (.*)$", prompt, flags=re.M)
    cites = re.findall(r"\[\d+\]", prompt)
    first_line = next((l for l in prompt.splitlines() if l.startswith("- ")), "")
    return {
        "executive_summary": f"This workspace gathers sources on {', '.join(sections) or 'the collected pages'}. {first_line[2:]}".strip(),
        "key_findings": "\n".join(l for l in prompt.splitlines() if l.startswith("- ")) or "No findings could be extracted from the captured text.",
        "open_questions": [f"Which claims about {label} are backed by more than one source?" for label in sections[:3]],
        "conclusion": f"The workspace currently holds {len(set(cites))} cited source(s) across {len(sections)} topic area(s); read the sources directly before relying on these notes.",
    }


def _extractive_answer(prompt: str) -> str:
    head, _, question = prompt.rpartition("Question:")
    blocks = re.findall(r"\[(\d+)\] \((?:note|page)\) (.*?)\n(.*?)(?=\n\n\[\d+\] \(|\Z)", head, flags=re.S)
    if not blocks:
        return "Not found in this workspace."
    terms = set(_keywords(question, 6))
    lines = ["Offline mode (no LLM key set). The most relevant passages in your sources:"]
    for number, title, body in blocks[:5]:
        sentences = [
            part.strip()
            for part in re.split(r"(?<=[.!?])\s+", body.strip())
            if part.strip() and not part.startswith("Workspace card for")
        ]
        card = re.search(r"Topic: ([^.]*)\. Keywords: ([^.]*)\.", body)
        if card and re.search(r"topic|summar|overview|main|about", question, flags=re.I):
            lines.append(f"- {title.split(' — ')[0].strip()}: topic {card.group(1)}; keywords {card.group(2)} [{number}]")
            continue
        ranked = sorted(sentences, key=lambda sentence: -sum(term in sentence.lower() for term in terms))
        text = " ".join(ranked[:2])[:320] or body.strip()[:320]
        lines.append(f"- {title.split(' — ')[0].strip()}: {text} [{number}]")
    return "\n".join(lines)
