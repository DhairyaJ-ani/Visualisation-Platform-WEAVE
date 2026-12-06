"""LangGraph-powered stateful multi-agent workflow for Weave Research.

Implements a StateGraph with:
- Multi-query RAG + Vector Graph retrieval + Contextual Web Crawling
- Sequential & conditional specialist agent execution
- Human-in-the-loop approval gate for sensitive operations (Experiment Engine)
- Acceptance reasoning & testing before finalizing outputs
"""

import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from app.ai.agents import (
    dataset_analysis,
    experiment_planning,
    graph_organization,
    report_agent,
    research_assistant,
)
from app.ai.agents.acceptance import run_acceptance_checks
from app.ai.agents.tools import ToolContext, call_tool, ensure_indexed
from app.ai.agents.web_crawl import crawl_context
from app.ai.errors import AIUnavailable
from app.ai.jsonutil import dump_json, load_json
from app.ai.orchestration.models import AgentTask, AgentTaskStep
from app.ai.orchestration.tracking import log_activity, record_agent_performance
from app.ai.rag.production_rag import multi_query_vector_graph_retrieve
from app.models import Node, utcnow


class AgentGraphState(TypedDict, total=False):
    task_id: str
    workspace_id: str
    request: str
    instructions: str
    node_ids: list[str] | None
    conversation_id: str | None
    rag_queries: list[str]
    rag_chunk_count: int
    graph_expanded_count: int
    crawled_urls: list[str]
    crawled_chunks: list[dict[str, Any]]
    acceptance: dict[str, Any]
    halted: bool


async def _run_specialist(
    db: Session,
    task: AgentTask,
    step: AgentTaskStep,
    ctx: ToolContext,
    context_data: dict[str, Any],
    accumulated: dict[str, Any],
    state: AgentGraphState,
) -> dict[str, Any]:
    agent = step.agent_name
    node_ids = context_data.get("node_ids")
    conversation_id = context_data.get("conversation_id")

    if agent == "page_understanding":
        await ensure_indexed(ctx)
        nodes = db.query(Node).filter(Node.workspace_id == task.workspace_id)
        if node_ids:
            nodes = nodes.filter(Node.id.in_(node_ids))
        pending = nodes.order_by(Node.created_at).all()[:15]
        analyses = []
        for node in pending:
            analyses.append({"node_id": node.id, "title": node.title, **await call_tool(ctx, "analyze_page", node_id=node.id)})
        topics = sorted({a["main_topic"] for a in analyses})
        summary = f"Analysed {len(analyses)} page(s)" + (f": {', '.join(topics[:6])}." if topics else ".")
        return {"summary": summary, "analyses": analyses}

    if agent == "graph_organization":
        return await graph_organization.run(ctx)

    if agent == "research_assistant":
        res = await research_assistant.run(ctx, task.request, conversation_id=conversation_id, node_ids=node_ids)
        crawled_chunks = state.get("crawled_chunks") or []
        if crawled_chunks:
            web_context = "\n".join(
                f"- [{c.get('title', 'Web')}] ({c.get('url', '')}): {c.get('text', '')[:350]}"
                for c in crawled_chunks[:5]
            )
            answer_text = res.get("answer") or ""
            # Synthesize or enrich answer with crawled web context
            try:
                from app.ai.providers.registry import get_llm, resolve_provider
                from app.settings import get_settings

                if resolve_provider(get_settings()) in {"openai", "anthropic", "ollama", "gemini"}:
                    synth = await get_llm().complete(
                        "You are a research assistant. Combine the workspace findings and external web-crawled sources to answer clearly, citing URLs.",
                        [
                            {
                                "role": "user",
                                "content": f"Question: {task.request}\n\nWorkspace answer:\n{answer_text}\n\nWeb-crawled context:\n{web_context}",
                            }
                        ],
                        max_tokens=700,
                    )
                    if synth and synth.strip():
                        res["answer"] = synth.strip()
                        res["summary"] = res["answer"][:220]
                        return res
            except Exception:
                pass
            # Offline/fallback enrichment with crawled snippets
            res["answer"] = (answer_text + "\n\n**External Web Findings:**\n" + web_context).strip()
            res["summary"] = res["answer"][:220]
        return res

    if agent == "report":
        res = await report_agent.run(ctx, task.request)
        return res

    if agent == "dataset_analysis":
        res = await dataset_analysis.run(ctx, task.request, node_ids=node_ids)
        res["crawled_sources"] = state.get("crawled_urls", [])
        accumulated["dataset_analysis"] = res
        return res

    if agent == "experiment_planning":
        res = await experiment_planning.run(
            ctx,
            task.request,
            node_ids=node_ids,
            dataset_analysis=accumulated.get("dataset_analysis"),
            instructions=task.instructions,
        )
        accumulated["experiment_plan"] = res
        return res

    raise ValueError(f"Unknown agent '{agent}'")


def build_agent_workflow(db: Session):
    """Compile a LangGraph StateGraph bound to the current SQLAlchemy session."""

    async def rag_and_crawl_node(state: AgentGraphState) -> AgentGraphState:
        task = db.get(AgentTask, state["task_id"])
        if task is None or task.status in {"paused", "cancelled", "completed", "awaiting_approval"}:
            return {"halted": True}

        ctx = ToolContext(db=db, workspace_id=state["workspace_id"])
        await ensure_indexed(ctx)

        rag_res = await multi_query_vector_graph_retrieve(
            db,
            state["workspace_id"],
            state["request"],
            k=10,
            node_ids=state.get("node_ids"),
        )
        crawl_res = await crawl_context(db, state["workspace_id"], state["request"], max_urls=4, task_id=task.id)

        log_activity(
            db,
            state["workspace_id"],
            "rag_and_crawl",
            (
                f"Multi-query RAG expanded into {len(rag_res['queries'])} queries "
                f"({rag_res['vector_hits']} vector hits, {rag_res['graph_expanded_count']} graph-expanded) "
                f"and crawled {len(crawl_res['crawled'])} source(s)."
            ),
            task_id=task.id,
            agent_name="orchestrator",
            status="info",
            metadata={
                "queries": rag_res["queries"],
                "crawled_urls": [c["url"] for c in crawl_res["crawled"]],
            },
        )
        return {
            "rag_queries": rag_res["queries"],
            "rag_chunk_count": len(rag_res["chunks"]),
            "graph_expanded_count": rag_res["graph_expanded_count"],
            "crawled_urls": [c["url"] for c in crawl_res["crawled"]],
            "crawled_chunks": crawl_res["chunks"],
            "halted": False,
        }

    async def execute_next_step_node(state: AgentGraphState) -> AgentGraphState:
        task = db.get(AgentTask, state["task_id"])
        if task is None:
            return {"halted": True}
        db.refresh(task)
        if task.status in {"paused", "cancelled", "completed", "awaiting_approval"}:
            return {"halted": True}

        next_step = next(
            (s for s in task.steps if s.step_index >= task.current_step_index and s.status not in {"completed", "skipped"}),
            None,
        )
        if next_step is None:
            return {"halted": False}

        task.status = "running"
        task.current_step_index = next_step.step_index
        task.updated_at = utcnow()
        next_step.status = "running"
        next_step.started_at = utcnow()
        db.commit()

        log_activity(
            db,
            task.workspace_id,
            "agent_started",
            f"Agent '{next_step.agent_name}' started: {next_step.reason or 'executing assigned step.'}",
            task_id=task.id,
            agent_name=next_step.agent_name,
            status="running",
        )

        ctx = ToolContext(db=db, workspace_id=task.workspace_id)
        context_data = load_json(task.context_json, {})
        accumulated = load_json(task.result_json, None) or {"steps": [], "answer": "", "citations": []}

        started = time.perf_counter()
        try:
            output = await _run_specialist(db, task, next_step, ctx, context_data, accumulated, state)
            duration_ms = int((time.perf_counter() - started) * 1000)
            next_step.status = "completed"
            next_step.output_json = dump_json(output)
            next_step.summary = output.get("summary", "")
            next_step.duration_ms = duration_ms
            next_step.finished_at = utcnow()

            for key in ("answer", "citations", "analyses", "suggestions", "report", "report_data"):
                if output.get(key):
                    accumulated[key] = output[key]

            record_agent_performance(db, next_step.agent_name, completed=True, success=True, duration_ms=duration_ms)
            log_activity(
                db,
                task.workspace_id,
                "agent_completed",
                f"Agent '{next_step.agent_name}' completed: {next_step.summary}",
                task_id=task.id,
                agent_name=next_step.agent_name,
                status="ok",
                metadata={"duration_ms": duration_ms},
            )

            if next_step.requires_approval or output.get("requires_approval"):
                task.status = "awaiting_approval"
                task.current_step_index = next_step.step_index + 1
                task.pending_approval_json = dump_json(
                    {
                        "action": "run_experiment",
                        "agent": next_step.agent_name,
                        "summary": output.get("summary", ""),
                        "experiment_spec": output.get("experiment_spec"),
                    }
                )
                task.result_json = dump_json(accumulated)
                task.updated_at = utcnow()
                db.commit()
                log_activity(
                    db,
                    task.workspace_id,
                    "approval_requested",
                    "Experiment plan proposed. Awaiting researcher approval before calling the Experiment Engine.",
                    task_id=task.id,
                    agent_name=next_step.agent_name,
                    status="awaiting_approval",
                )
                return {"halted": True}

            task.current_step_index = next_step.step_index + 1
            task.result_json = dump_json(accumulated)
            task.updated_at = utcnow()
            db.commit()
            return {"halted": False}

        except AIUnavailable as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            next_step.status = "failed"
            next_step.error_message = "AI service unavailable."
            next_step.duration_ms = duration_ms
            next_step.finished_at = utcnow()
            task.status = "failed"
            task.error_message = str(exc) or "AI service unavailable."
            task.updated_at = utcnow()
            db.commit()
            record_agent_performance(db, next_step.agent_name, failed=True, duration_ms=duration_ms)
            log_activity(
                db,
                task.workspace_id,
                "agent_error",
                f"Agent '{next_step.agent_name}' failed: AI service unavailable.",
                task_id=task.id,
                agent_name=next_step.agent_name,
                status="error",
            )
            return {"halted": True}
        except Exception as exc:
            duration_ms = int((time.perf_counter() - started) * 1000)
            msg = str(exc)[:300] or "Step failed."
            next_step.status = "failed"
            next_step.error_message = msg
            next_step.duration_ms = duration_ms
            next_step.finished_at = utcnow()
            task.status = "failed"
            task.error_message = msg
            task.updated_at = utcnow()
            db.commit()
            record_agent_performance(db, next_step.agent_name, failed=True, duration_ms=duration_ms)
            log_activity(
                db,
                task.workspace_id,
                "agent_error",
                f"Agent '{next_step.agent_name}' encountered an error: {msg}",
                task_id=task.id,
                agent_name=next_step.agent_name,
                status="error",
            )
            return {"halted": True}

    async def acceptance_check_node(state: AgentGraphState) -> AgentGraphState:
        task = db.get(AgentTask, state["task_id"])
        if task is None or task.status in {"paused", "cancelled", "failed", "awaiting_approval"}:
            return {"halted": True}

        accumulated = load_json(task.result_json, None) or {}
        if not accumulated.get("answer"):
            accumulated["answer"] = accumulated.get("report") or "\n".join(s.summary for s in task.steps if s.summary)

        rag_res = await multi_query_vector_graph_retrieve(
            db,
            task.workspace_id,
            task.request,
            k=8,
            node_ids=state.get("node_ids"),
        )
        has_sources = db.query(Node).filter(Node.workspace_id == task.workspace_id).count() > 0
        acceptance = run_acceptance_checks(
            accumulated.get("answer", ""),
            chunks=rag_res["chunks"],
            crawled_chunks=state.get("crawled_chunks", []),
            citations=accumulated.get("citations", []),
            has_sources=has_sources,
        )
        accumulated["acceptance"] = acceptance
        accumulated["rag_queries"] = state.get("rag_queries", rag_res["queries"])
        accumulated["crawled_urls"] = state.get("crawled_urls", [])

        task.status = "completed"
        task.completed_at = utcnow()
        task.updated_at = utcnow()
        task.result_json = dump_json(accumulated)
        db.commit()

        log_activity(
            db,
            task.workspace_id,
            "acceptance_tested",
            f"Acceptance reasoning completed (passed={acceptance['passed']}, confidence={acceptance['confidence']}).",
            task_id=task.id,
            agent_name="orchestrator",
            status="ok" if acceptance["passed"] else "warning",
            metadata=acceptance,
        )
        log_activity(
            db,
            task.workspace_id,
            "task_completed",
            "Research task completed all LangGraph workflow steps.",
            task_id=task.id,
            agent_name="orchestrator",
            status="ok",
        )
        return {"acceptance": acceptance, "halted": False}

    def route_after_step(state: AgentGraphState) -> str:
        if state.get("halted"):
            return END
        task = db.get(AgentTask, state["task_id"])
        if task is None or task.status in {"paused", "cancelled", "failed", "awaiting_approval"}:
            return END
        has_pending = any(
            s.step_index >= task.current_step_index and s.status not in {"completed", "skipped"}
            for s in task.steps
        )
        return "execute_next_step" if has_pending else "acceptance_check"

    graph = StateGraph(AgentGraphState)
    graph.add_node("rag_and_crawl", rag_and_crawl_node)
    graph.add_node("execute_next_step", execute_next_step_node)
    graph.add_node("acceptance_check", acceptance_check_node)

    graph.set_entry_point("rag_and_crawl")
    graph.add_conditional_edges("rag_and_crawl", route_after_step, {"execute_next_step": "execute_next_step", "acceptance_check": "acceptance_check", END: END})
    graph.add_conditional_edges("execute_next_step", route_after_step, {"execute_next_step": "execute_next_step", "acceptance_check": "acceptance_check", END: END})
    graph.add_edge("acceptance_check", END)

    return graph.compile()


async def run_langgraph_task(db: Session, task: AgentTask) -> None:
    """Execute a task through the compiled LangGraph StateGraph."""
    context_data = load_json(task.context_json, {})
    app_graph = build_agent_workflow(db)
    await app_graph.ainvoke(
        {
            "task_id": task.id,
            "workspace_id": task.workspace_id,
            "request": task.request,
            "instructions": task.instructions,
            "node_ids": context_data.get("node_ids"),
            "conversation_id": context_data.get("conversation_id"),
            "halted": False,
        }
    )
