"""Report Agent: builds the final research report from sources, graph, notes, topics and prior conversation.

For comparison requests ("compare WinRAR and OpenAI by profit") it also gathers the figures, from the workspace
first and then a public web lookup, and adds a sourced data table (the UI draws the bar chart from `data`).
"""

from app.ai.agents.tools import ToolContext, call_tool
from app.ai.report.metrics import gather, parse_request, table_markdown


async def run(ctx: ToolContext, request: str = "") -> dict:
    markdown = await call_tool(ctx, "generate_report")
    data = None
    metric, entities = parse_request(request)
    if metric and entities:
        data = await gather(ctx.db, ctx.workspace_id, request)
        table = table_markdown(data)
        if table:
            marker = "## Open Questions"
            markdown = markdown.replace(marker, table + "\n" + marker, 1) if marker in markdown else markdown + "\n" + table
    return {"summary": "Research report generated. Open the Report tab to read, copy or download it.", "report": markdown, "data": data}
