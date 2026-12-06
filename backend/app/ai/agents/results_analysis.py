"""Results Analysis Agent: interprets Experiment Engine outcomes and separates verified metrics from AI commentary."""

from typing import Any

from app.ai.agents.tools import ToolContext
from app.ai.orchestration.memory import save_memory


async def run(
    ctx: ToolContext,
    *,
    task_id: str,
    experiment_id: str,
    run_outcome: dict[str, Any],
    results_payload: dict[str, Any] | None = None,
    debug_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    status = run_outcome.get("status", "unknown")
    result_data = (results_payload or {}).get("result") or {}
    metrics = result_data.get("metrics") or {}
    error_report = run_outcome.get("error_report") or (debug_payload or {}).get("error_report")
    fixes = run_outcome.get("fixes") or (debug_payload or {}).get("fixes") or []

    if status == "succeeded":
        # Store verified empirical outcome separately from AI interpretation.
        save_memory(
            ctx.db,
            workspace_id=ctx.workspace_id,
            task_id=task_id,
            experiment_id=experiment_id,
            memory_type="task_outcome",
            title=f"Verified experiment outcome ({experiment_id})",
            content=f"Experiment {experiment_id} succeeded. Metrics: {metrics}",
            tags=["experiment", "succeeded"],
            metadata={"metrics": metrics, "run_id": run_outcome.get("id")},
            verification_status="verified",
            source_agent="results_analysis",
        )
        save_memory(
            ctx.db,
            workspace_id=ctx.workspace_id,
            task_id=task_id,
            experiment_id=experiment_id,
            memory_type="experiment_config",
            title=f"Successful experiment config ({experiment_id})",
            content=f"Command '{run_outcome.get('command', 'python main.py')}' succeeded with params {run_outcome.get('params', {})}.",
            tags=["experiment_config", "verified"],
            metadata={"params": run_outcome.get("params", {}), "command": run_outcome.get("command", "")},
            verification_status="verified",
            source_agent="results_analysis",
        )
        ai_interpretation = (
            f"Experiment completed successfully with {len(metrics)} recorded metric(s). "
            "Results are verified from sandbox execution."
        )
        summary = f"Experiment succeeded. Verified metrics: {metrics or 'none recorded'}."
    else:
        err_msg = (error_report or {}).get("summary") or f"Run ended with status '{status}'."
        err_category = (error_report or {}).get("category") or "execution_error"
        save_memory(
            ctx.db,
            workspace_id=ctx.workspace_id,
            task_id=task_id,
            experiment_id=experiment_id,
            memory_type="error",
            title=f"Experiment error [{err_category}] ({experiment_id})",
            content=err_msg,
            tags=["error", err_category],
            metadata={"error_report": error_report, "run_id": run_outcome.get("id")},
            verification_status="verified",
            source_agent="results_analysis",
        )
        for fix in fixes[:3]:
            save_memory(
                ctx.db,
                workspace_id=ctx.workspace_id,
                task_id=task_id,
                experiment_id=experiment_id,
                memory_type="fix",
                title=f"Suggested fix for {err_category}",
                content=fix.get("description") or str(fix.get("proposed_patch") or ""),
                tags=["fix", err_category],
                metadata={"fix": fix},
                verification_status="ai_suggestion",
                source_agent="results_analysis",
            )
        ai_interpretation = f"Experiment did not succeed ({status}): {err_msg}"
        summary = f"Experiment ended with status '{status}': {err_msg}"

    return {
        "summary": summary,
        "status": status,
        "verified_metrics": metrics,
        "error_report": error_report,
        "suggested_fixes": fixes,
        "ai_interpretation": ai_interpretation,
    }
