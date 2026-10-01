"""Report Agent: builds the final research report from sources, graph, notes, topics and prior conversation."""

from app.ai.agents.tools import ToolContext, call_tool


async def run(ctx: ToolContext) -> dict:
    markdown = await call_tool(ctx, "generate_report")
    sources = markdown.count("\n[") if "## References" in markdown else 0
    return {"summary": "Research report generated. Open the Report tab to read, copy or download it.", "report": markdown, "sources": sources}
