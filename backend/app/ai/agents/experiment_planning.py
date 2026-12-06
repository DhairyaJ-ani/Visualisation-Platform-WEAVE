"""Experiment Planning Agent: proposes a reproducible experiment specification for approval."""

from typing import Any

from app.ai.agents.tools import ToolContext, call_tool
from app.ai.orchestration.memory import search_memory


def _default_experiment_script(request: str, title: str, dataset_candidates: list[dict[str, Any]]) -> str:
    dataset_note = dataset_candidates[0]["title"] if dataset_candidates else "synthetic_sample"
    return (
        "import json\n"
        "import os\n"
        "\n"
        "params = {}\n"
        "params_path = os.environ.get('WEAVE_PARAMS_PATH')\n"
        "if params_path and os.path.exists(params_path):\n"
        "    with open(params_path, 'r', encoding='utf-8') as f:\n"
        "        params = json.load(f)\n"
        "\n"
        "iterations = int(params.get('iterations', 5))\n"
        "scale = float(params.get('scale', 1.0))\n"
        "values = [round((i + 1) * scale, 4) for i in range(iterations)]\n"
        "metrics = {\n"
        "    'iterations': iterations,\n"
        "    'mean_value': round(sum(values) / max(len(values), 1), 4),\n"
        "    'max_value': max(values) if values else 0.0,\n"
        f"    'dataset_source': {dataset_note!r},\n"
        "}\n"
        "with open('metrics.json', 'w', encoding='utf-8') as f:\n"
        "    json.dump(metrics, f, indent=2)\n"
        f"print('Completed experiment:', {title!r}, json.dumps(metrics))\n"
    )


async def run(
    ctx: ToolContext,
    request: str,
    *,
    node_ids: list[str] | None = None,
    dataset_analysis: dict[str, Any] | None = None,
    instructions: str = "",
) -> dict[str, Any]:
    nodes = await call_tool(ctx, "get_nodes", node_ids=node_ids)
    prior_configs = search_memory(
        ctx.db,
        query=request,
        workspace_id=ctx.workspace_id,
        memory_type="experiment_config",
        limit=3,
    )
    prior_fixes = search_memory(
        ctx.db,
        query=request,
        workspace_id=ctx.workspace_id,
        memory_type="fix",
        limit=3,
    )

    candidates = (dataset_analysis or {}).get("candidates", [])
    source_ids = [n["id"] for n in nodes[:5]]
    paper_titles = [n["title"] for n in nodes if n.get("category") == "paper"][:2]

    title_base = paper_titles[0] if paper_titles else (request.strip()[:72] or "Workspace Experiment")
    title = f"Experiment: {title_base}"[:180]
    description = f"Proposed experiment for request: {request.strip()}"
    if instructions.strip():
        description += f"\nResearcher instructions: {instructions.strip()}"

    source_type = "paper" if paper_titles else ("dataset" if candidates else "custom")
    dataset_refs = [
        {"title": c["title"], "url": c.get("url", ""), "node_id": c.get("node_id")}
        for c in candidates[:5]
    ]

    plan = {
        "workspace_id": ctx.workspace_id,
        "title": title,
        "description": description,
        "source_type": source_type,
        "source_node_ids": source_ids,
        "dataset_refs": dataset_refs,
        "files": {
            "main.py": _default_experiment_script(request, title, candidates),
        },
        "entry_command": "python main.py",
        "dependencies": [],
        "params": {"iterations": 5, "scale": 1.0},
        "env_config": {"allow_network": False},
    }

    summary = (
        f"Proposed experiment plan '{title}' using {len(source_ids)} source node(s) "
        f"and {len(dataset_refs)} dataset reference(s). Awaiting researcher approval before execution."
    )
    return {
        "summary": summary,
        "experiment_spec": plan,
        "prior_configs_used": [m["id"] for m in prior_configs],
        "prior_fixes_checked": [m["id"] for m in prior_fixes],
        "requires_approval": True,
    }
