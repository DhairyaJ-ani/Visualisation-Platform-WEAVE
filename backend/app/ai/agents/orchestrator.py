"""Research Orchestrator: decides which agents a request needs, runs them against the workspace tools,
and returns one structured result. Agents run in sequence so later ones can see earlier changes.
"""

import json
import re

from sqlalchemy.orm import Session

from app.ai.agents import graph_organization, report_agent, research_assistant
from app.ai.agents.page_understanding import analyze_node
from app.ai.agents.tools import TOOLS, ToolContext, call_tool, ensure_indexed
from app.ai.errors import AIUnavailable
from app.ai.guard import complete_json, fallback_used
from app.ai.providers.registry import get_llm, resolve_provider
from app.ai.schemas import AgentPlan
from app.models import Node
from app.settings import get_settings

AGENTS = {
    "page_understanding": "Extracts topic, keywords, page type, summary, concepts and entities from collected pages.",
    "graph_organization": "Suggests related pages, topics, clusters and relationship types as reviewable suggestions.",
    "research_assistant": "Answers questions grounded in the workspace's pages, notes, tags, groups and connections.",
    "report": "Writes the final research report from the whole workspace.",
}

PLAN_SYSTEM = (
    "You are the research orchestrator. Choose which agents to run, in order, for the user's request. "
    "Agents: " + "; ".join(f"{name}: {text}" for name, text in AGENTS.items()) + ". "
    'Return JSON {"steps": [{"agent": "<name>", "reason": "<why>"}]}. Use 1-3 steps; only listed agents.'
)

_WHOLE = re.compile(r"\b(everything|all (of )?(my|the)|entire|whole|overall)\b", re.I)


def plan_by_rules(request: str) -> list[dict]:
    text = request.lower()
    steps: list[dict] = []

    def add(agent: str, why: str) -> None:
        if all(step["agent"] != agent for step in steps):
            steps.append({"agent": agent, "reason": why})

    if re.search(r"\b(report|write.?up|final document)\b", text):
        add("report", "The request asks for a written report.")
    elif re.search(r"summari[sz]e", text) and _WHOLE.search(text):
        add("research_assistant", "Summarising needs grounded retrieval over the sources.")
        add("report", "A whole-workspace summary is best captured as a report.")
    elif re.search(r"organi[sz]e|tidy|structure", text):
        add("page_understanding", "Understand each page before organising.")
        add("graph_organization", "Suggest connections and groups.")
    elif re.search(r"relationship|related|connect|link|cluster|group|similar", text) and not re.search(r"\b(compare|which|what|why|how)\b", text):
        add("graph_organization", "The request is about how pages relate.")
    elif re.search(r"\b(analy[sz]e|extract|classify|keywords?|page type)\b", text):
        add("page_understanding", "The request asks for structured page analysis.")
    if not steps:
        add("research_assistant", "Answer from the workspace sources.")
    return steps


async def make_plan(request: str) -> tuple[str, list[dict]]:
    """LLM planning when a hosted model is configured; deterministic rules otherwise or on any failure."""
    if resolve_provider(get_settings()) in {"openai", "anthropic", "ollama", "gemini"}:
        try:
            parsed = await complete_json(get_llm(), PLAN_SYSTEM, [{"role": "user", "content": request}], AgentPlan)
            steps = [{"agent": s.agent, "reason": s.reason} for s in parsed.steps if s.agent in AGENTS][:3]
            if steps:
                return "llm", steps
        except AIUnavailable:
            pass
    return "rules", plan_by_rules(request)


async def _understand(ctx: ToolContext, node_ids: list[str] | None, cap: int = 15) -> dict:
    query = ctx.db.query(Node).filter(Node.workspace_id == ctx.workspace_id)
    if node_ids:
        query = query.filter(Node.id.in_(node_ids))
    nodes = query.order_by(Node.created_at).all()
    pending = nodes[:cap]
    results = []
    for node in pending:
        results.append({"node_id": node.id, "title": node.title, **await call_tool(ctx, "analyze_page", node_id=node.id)})
    topics = sorted({r["main_topic"] for r in results})
    summary = f"Analysed {len(results)} page{'s' if len(results) != 1 else ''}" + (f": {', '.join(topics[:6])}." if topics else ".")
    return {"summary": summary, "analyses": results}


async def run(db: Session, workspace_id: str, request: str, *, conversation_id: str | None = None, node_ids: list[str] | None = None) -> dict:
    fallback_used.set(False)
    ctx = ToolContext(db=db, workspace_id=workspace_id)
    planner, steps = await make_plan(request)
    out: dict = {
        "plan": {"planner": planner, "steps": steps},
        "steps": [],
        "answer": "",
        "citations": [],
        "suggestions": None,
        "report": None,
        "report_data": None,
        "analyses": [],
        "conversation_id": conversation_id,
    }
    failed_for_ai = False
    for step in steps:
        agent = step["agent"]
        record = {"agent": agent, "status": "ok", "summary": ""}
        try:
            if agent == "page_understanding":
                await ensure_indexed(ctx)
                result = await _understand(ctx, node_ids)
                out["analyses"] = result["analyses"]
            elif agent == "graph_organization":
                result = await graph_organization.run(ctx)
                out["suggestions"] = result["suggestions"]
            elif agent == "research_assistant":
                result = await research_assistant.run(ctx, request, conversation_id=conversation_id, node_ids=node_ids)
                out["answer"] = result["answer"]
                out["citations"] = result["citations"]
                out["conversation_id"] = result["conversation_id"]
            elif agent == "report":
                result = await report_agent.run(ctx, request)
                out["report"] = result["report"]
                out["report_data"] = result["data"]
                from app.models import Report

                row = db.query(Report).filter(Report.workspace_id == workspace_id).order_by(Report.created_at.desc()).first()
                out["report_sources"] = json.loads(row.sources) if row and row.sources else []
            else:
                continue
            record["summary"] = result["summary"]
        except AIUnavailable:
            failed_for_ai = True
            record.update(status="error", summary="AI service unavailable. Your research workspace is still fully available.")
        except Exception as exc:  # one failing agent must not discard the others
            record.update(status="error", summary=str(exc)[:200] or "This step failed.")
        out["steps"].append(record)
    if failed_for_ai and not any(r["status"] == "ok" for r in out["steps"]):
        raise AIUnavailable()
    if not out["answer"]:
        out["answer"] = "\n\n".join(r["summary"] for r in out["steps"] if r["summary"])
    out["trace"] = ctx.trace
    out["changed"] = ctx.changed
    out["fallback"] = fallback_used.get()
    out["tools"] = sorted({t["tool"] for t in ctx.trace})
    return out


def tool_catalog() -> dict:
    return {
        "agents": [{"name": name, "description": text} for name, text in AGENTS.items()],
        "tools": [{"name": t.name, "description": t.description} for t in TOOLS.values()],
    }
