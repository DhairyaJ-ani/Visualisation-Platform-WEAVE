from datetime import datetime, timezone

from app.models import Edge, Group, Node, SessionEvent, Workspace
from app.services import RELATION_LABELS, parse_tags


def markdown_export(
    workspace: Workspace,
    nodes: list[Node],
    edges: list[Edge],
    groups: list[Group],
    events: list[SessionEvent],
    tracking_enabled: bool,
) -> str:
    by_group: dict[str | None, list[Node]] = {}
    for node in nodes:
        by_group.setdefault(node.group_id, []).append(node)
    titles = {node.id: node.title for node in nodes}

    lines = [f"# {workspace.name}", ""]
    if workspace.description:
        lines += [workspace.description, ""]
    if workspace.notes:
        lines += ["## Workspace notes", "", workspace.notes, ""]

    lines += ["## Sources", ""]
    ordered_groups = list(groups) + [None]
    written = False
    for group in ordered_groups:
        bucket = by_group.get(None if group is None else group.id, [])
        if group is None and not bucket:
            continue
        if group is None:
            lines += ["### Ungrouped", ""]
        else:
            lines += [f"### {group.name}", ""]
            if group.notes:
                lines += [group.notes, ""]
        if not bucket and group is not None:
            lines += ["_No pages in this group._", ""]
        for node in bucket:
            written = True
            tags = parse_tags(node.tags_json)
            lines.append(f"- **[{node.title}]({node.url})** · {node.domain}")
            lines.append(f"  - Category: {node.category}")
            if tags:
                lines.append("  - Tags: " + ", ".join(f"#{tag}" for tag in tags))
            if node.preview:
                lines.append(f"  - Preview: {node.preview}")
            if node.notes:
                lines.append(f"  - Notes: {node.notes}")
        lines.append("")
    if not written and not groups:
        lines += ["_No pages yet._", ""]

    lines += ["## Relationships", ""]
    if not edges:
        lines += ["_No connections yet._", ""]
    for edge in edges:
        label = edge.label.strip() or RELATION_LABELS.get(edge.relation, edge.relation)
        source = titles.get(edge.source_id, "Unknown")
        target = titles.get(edge.target_id, "Unknown")
        lines.append(f"- {source} —{label}→ {target}")
    lines.append("")

    lines += ["## Session", ""]
    lines.append(f"- Tracking: {'on' if tracking_enabled else 'paused'}")
    if events:
        for event in events:
            stamp = event.created_at.isoformat() if event.created_at else ""
            lines.append(f"- {stamp} · {event.type}")
    else:
        lines.append("- No recorded activity yet.")
    lines.append("")
    lines.append(
        f"_Exported {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')} from Poyon._"
    )
    lines.append("")
    return "\n".join(lines)
