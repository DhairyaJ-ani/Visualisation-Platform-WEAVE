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
