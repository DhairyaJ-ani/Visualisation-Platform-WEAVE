"""Citations (BibTeX, APA 7) and an Obsidian vault, built only from data the app actually holds."""

import io
import json
import re
import zipfile
from datetime import datetime

from app.models import Edge, Group, Node, Workspace
from app.services import RELATION_LABELS, parse_tags


def _meta(node: Node) -> dict:
    try:
        return json.loads(node.meta) if node.meta else {}
    except json.JSONDecodeError:
        return {}


def _date(node: Node) -> datetime | None:
    meta = _meta(node)
    raw = (meta.get("credibility") or {}).get("published") or (meta.get("published") or "")[:10]
    for source in (raw, node.created_at.isoformat() if node.created_at else ""):
        try:
            return datetime.fromisoformat(str(source)[:10])
        except ValueError:
            continue
    return None


def _authors(node: Node) -> list[str]:
    meta = _meta(node)
    if meta.get("authors"):
        return list(meta["authors"])
    if node.kind == "github" and meta.get("owner"):
        return [meta["owner"]]
    if node.kind == "youtube" and meta.get("channel"):
        return [meta["channel"]]
    return []


def _title(node: Node) -> str:
    meta = _meta(node)
    return (meta.get("title") or meta.get("pdf_title") or node.title or node.url).strip()


def _key(node: Node, used: set[str]) -> str:
    authors = _authors(node)
    base = re.sub(r"[^a-z0-9]", "", (authors[0].split()[-1] if authors else node.domain.split(".")[0]).lower()) or "src"
    year = (_date(node) or datetime.now()).year
    key, i = f"{base}{year}", 0
    while key in used:
        i += 1
        key = f"{base}{year}{chr(96 + i)}"
    used.add(key)
    return key


def bibtex(nodes: list[Node]) -> str:
    esc = lambda t: t.replace("{", "\\{").replace("}", "\\}").replace("&", "\\&").replace("%", "\\%")  # noqa: E731
    used: set[str] = set()
    out = []
    for n in nodes:
        meta, date = _meta(n), _date(n)
        fields = [("title", f"{{{esc(_title(n))}}}"), ("url", f"{{{n.url}}}"), ("urldate", f"{{{datetime.now().date().isoformat()}}}")]
        if _authors(n):
            fields.insert(1, ("author", "{" + " and ".join(esc(a) for a in _authors(n)) + "}"))
        if date:
            fields.insert(2, ("year", f"{{{date.year}}}"))
        if meta.get("arxiv_id"):
            fields += [("eprint", f"{{{meta['arxiv_id']}}}"), ("archiveprefix", "{arXiv}")]
        fields.append(("note", "{Retrieved with Weave}"))
        out.append(f"@misc{{{_key(n, used)},\n" + ",\n".join(f"  {k} = {v}" for k, v in fields) + "\n}")
    return "\n\n".join(out) + "\n"


def _apa_name(name: str) -> str:
    parts = name.split()
    return f"{parts[-1]}, {' '.join(p[0] + '.' for p in parts[:-1])}".strip(", ") if len(parts) > 1 else name


def apa(nodes: list[Node]) -> str:
    lines = []
    for n in sorted(nodes, key=lambda x: (_authors(x) or [x.domain])[0].lower()):
        date = _date(n)
        authors = _authors(n)
        who = ", ".join(_apa_name(a) for a in authors[:20]) if authors and n.kind in {"arxiv", "pdf"} else (authors[0] if authors else n.domain)
        when = f"({date.strftime('%Y, %B %-d')})" if date and (_meta(n).get("credibility") or {}).get("published") else "(n.d.)"
        site = "" if n.kind in {"arxiv", "pdf"} else f" {n.domain}."
        lines.append(f"{who}. {when}. *{_title(n)}*.{site} {n.url}")
    return "\n\n".join(lines) + "\n"


def _safe(name: str, used: set[str]) -> str:
    base = re.sub(r'[\\/:*?"<>|#^\[\]]', " ", name).strip()[:80] or "Untitled"
    out, i = base, 1
    while out.lower() in used:
        i += 1
        out = f"{base} ({i})"
    used.add(out.lower())
    return out


def obsidian_vault(workspace: Workspace, nodes: list[Node], edges: list[Edge], groups: list[Group], report: str | None = None) -> bytes:
    used: set[str] = set()
    names = {n.id: _safe(n.title, used) for n in nodes}
    gnames = {g.id: _safe(g.name, used) for g in groups if (g.status or "active") == "active"}
    links: dict[str, list[tuple[str, str]]] = {}
    for e in edges:
        if (e.status or "active") != "active" or e.source_id not in names or e.target_id not in names:
            continue
        label = e.label or RELATION_LABELS.get(e.relation, e.relation)
        links.setdefault(e.source_id, []).append((names[e.target_id], label))
        links.setdefault(e.target_id, []).append((names[e.source_id], label))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for n in nodes:
            meta = _meta(n)
            cred = meta.get("credibility") or {}
            fm = ["---", f"title: {json.dumps(n.title)}", f"type: {n.kind or 'webpage'}", f"url: {n.url}", f"domain: {n.domain}", f"category: {n.category}"]
            tags = parse_tags(n.tags_json)
            if tags:
                fm.append("tags: [" + ", ".join(re.sub(r"\s+", "-", t) for t in tags) + "]")
            if n.group_id in gnames:
                fm.append(f'group: "[[{gnames[n.group_id]}]]"')
            if cred:
                fm.append(f"source_type_heuristic: {cred.get('domain_type')}")
                if cred.get("published"):
                    fm.append(f"published: {cred['published']}")
            if _authors(n):
                fm.append("authors: [" + ", ".join(json.dumps(a) for a in _authors(n)) + "]")
            fm.append("---")
            body = [f"# {n.title}", "", f"[Open source]({n.url})", ""]
            summary = (json.loads(n.analysis).get("summary") if n.analysis else "") or n.preview
            if summary:
                body += [summary, ""]
            if meta.get("abstract"):
                body += ["## Abstract", meta["abstract"], ""]
            if n.notes.strip():
                body += ["## Notes", n.notes.strip(), ""]
            quotes = json.loads(n.quotes) if n.quotes else []
            if quotes:
                body += ["## Highlights"] + [f"- > {q['text']} ([open]({q['link']}))" for q in quotes] + [""]
            if links.get(n.id):
                body += ["## Connections"] + [f"- [[{t}]] — {lbl}" for t, lbl in links[n.id]] + [""]
            z.writestr(f"Sources/{names[n.id]}.md", "\n".join(fm + [""] + body))
        for g in groups:
            if g.id in gnames:
                members = [names[n.id] for n in nodes if n.group_id == g.id]
                z.writestr(f"Groups/{gnames[g.id]}.md", f"# {g.name}\n\n" + (g.notes + "\n\n" if g.notes else "") + "\n".join(f"- [[{m}]]" for m in members) + "\n")
        index = [f"# {workspace.name}", "", workspace.description or "", "", "## Groups"] + [f"- [[{v}]]" for v in gnames.values()] + ["", "## Sources"] + [f"- [[{v}]]" for v in names.values()]
        if workspace.notes:
            index += ["", "## Workspace notes", workspace.notes]
        z.writestr("Workspace.md", "\n".join(index) + "\n")
        if report:
            z.writestr("Report.md", report)
        z.writestr("references.bib", bibtex(nodes))
    return buf.getvalue()
