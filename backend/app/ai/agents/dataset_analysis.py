"""Dataset Analysis Agent: inspects workspace sources and research memory for datasets."""

import re
from typing import Any

from app.ai.agents.tools import ToolContext, call_tool
from app.ai.orchestration.memory import search_memory

_DATASET_HINT = re.compile(r"\b(csv|json|parquet|tsv|dataset|tabular|benchmark|corpus|mnist|cifar|iris|data)\b", re.I)
_EXT_RE = re.compile(r"\b[\w\-./]+\.(csv|json|jsonl|parquet|tsv)\b", re.I)


async def run(ctx: ToolContext, request: str = "", node_ids: list[str] | None = None) -> dict[str, Any]:
    nodes = await call_tool(ctx, "get_nodes", node_ids=node_ids)
    memories = search_memory(
        ctx.db,
        query=request or "dataset",
        workspace_id=ctx.workspace_id,
        memory_type="dataset",
        limit=5,
    )

    candidates: list[dict[str, Any]] = []
    for node in nodes:
        blob = " ".join(
            [
                node.get("title") or "",
                node.get("url") or "",
                node.get("notes") or "",
                node.get("preview") or "",
                " ".join(node.get("tags") or []),
            ]
        )
        file_matches = _EXT_RE.findall(blob)
        if _DATASET_HINT.search(blob) or file_matches or node.get("category") == "dataset":
            candidates.append(
                {
                    "node_id": node["id"],
                    "title": node["title"],
                    "url": node["url"],
                    "formats": sorted({f.lower() for f in file_matches}) or ["inferred"],
                    "notes": (node.get("notes") or "")[:300],
                }
            )

    summary = (
        f"Identified {len(candidates)} dataset source{'s' if len(candidates) != 1 else ''} in workspace"
        + (f" and {len(memories)} prior dataset memory item{'s' if len(memories) != 1 else ''}." if memories else ".")
    )
    return {
        "summary": summary,
        "candidates": candidates,
        "memory_datasets": memories,
        "has_datasets": bool(candidates or memories),
    }
