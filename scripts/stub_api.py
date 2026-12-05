#!/usr/bin/env python3
"""Zero-dependency stateful stub API server for testing the Weave frontend.

Requires NO Python packages, NO database, NO AI models, and NO API keys.
Implements:
  - Core Workspaces, Nodes, Edges, Groups, Layout, Search, Import/Export
  - Offline/Stub AI Assistant, Suggestions, Insights, Notes, and Reports
  - Person 1 Experiment Engine (/experiments/* including SSE /logs/stream)
  - Person 2 Agent Orchestration & Research Memory (/agents/*, /research-memory)

Usage:
  python3 scripts/stub_api.py               # listens on http://127.0.0.1:8000
  python3 scripts/stub_api.py --port 8001   # custom port (use API_ORIGIN=http://127.0.0.1:8001)
"""

from __future__ import annotations

import argparse
import io
import json
import re
import threading
import time
import uuid
import zipfile
from datetime import datetime, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id() -> str:
    return uuid.uuid4().hex[:12]


def _domain(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").removeprefix("www.")
    except Exception:
        return ""


def _slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower() or "workspace"


class StubStore:
    """Thread-safe in-memory store seeded with realistic sample research data."""

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.workspaces: dict[str, dict] = {}
        self.nodes: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}
        self.groups: dict[str, dict] = {}
        self.sessions: dict[str, dict] = {}
        self.events: dict[str, list[dict]] = {}
        self.ai_notes: dict[str, dict] = {}
        self.experiments: dict[str, dict] = {}
        self.agent_tasks: dict[str, dict] = {}
        self.agent_activity: list[dict] = []
        self.research_memory: list[dict] = []
        self.seed_sample("Stub Demo Workspace")

    def _log(self, workspace_id: str, event_type: str, payload: dict) -> None:
        ev = {"id": _id(), "session_id": self.sessions[workspace_id]["id"], "type": event_type, "payload": payload, "created_at": _now()}
        self.events.setdefault(workspace_id, []).insert(0, ev)

    def seed_sample(self, name: str = "CPU ML Reproduction Lab") -> dict:
        with self.lock:
            wid = _id()
            ts = _now()
            ws = {
                "id": wid,
                "name": name,
                "description": "Stubbed research workspace for frontend testing without backend or LLM keys.",
                "notes": "Seeded by scripts/stub_api.py (no real AI model required).",
                "color": "#d6ff4a",
                "created_at": ts,
                "updated_at": ts,
            }
            self.workspaces[wid] = ws
            self.sessions[wid] = {"id": _id(), "workspace_id": wid, "tracking_enabled": True, "created_at": ts, "updated_at": ts}
            self.events[wid] = []

            g1 = {
                "id": _id(),
                "workspace_id": wid,
                "name": "Literature & Datasets",
                "color": "#e8f0fe",
                "notes": "Core paper, repo, and question",
                "x": 40,
                "y": 40,
                "width": 620,
                "height": 420,
                "origin": "user",
                "status": "active",
                "member_ids": [],
                "background": {"enabled": False, "topic": "", "url": None, "credit": None},
                "created_at": ts,
                "updated_at": ts,
            }
            self.groups[g1["id"]] = g1

            n_paper = self._make_node(
                wid,
                group_id=g1["id"],
                title="Attention Is All You Need",
                url="https://arxiv.org/abs/1706.03762",
                kind="arxiv",
                category="paper",
                tags=["transformers", "paper"],
                preview="Landmark sequence transduction paper.",
                notes="Baseline architecture reference.",
                meta={"arxiv_id": "1706.03762", "authors": ["Ashish Vaswani", "Noam Shazeer"], "abstract": "Stubbed abstract for UI preview.", "categories": ["cs.CL"], "published": "2017-06-12", "status": "ok"},
                x=70,
                y=100,
            )
            n_repo = self._make_node(
                wid,
                group_id=g1["id"],
                title="karpathy/nanoGPT",
                url="https://github.com/karpathy/nanoGPT",
                kind="github",
                category="documentation",
                tags=["pytorch", "repo"],
                preview="Simple, fast repository for training/finetuning medium-sized GPTs.",
                notes="Use small CPU toy config for reproduction.",
                meta={"owner": "karpathy", "repo": "nanoGPT", "stars": 38500, "forks": 6200, "language": "Python", "license": "MIT", "topics": ["gpt", "llm"], "status": "ok"},
                x=360,
                y=100,
            )
            n_q = self._make_node(
                wid,
                group_id=None,
                title="Does learning rate 0.01 converge faster than 0.001 on toy data?",
                url="https://weave.local/questions/q1",
                kind="webpage",
                category="question",
                tags=["hypothesis"],
                preview="Research question to test with a small CPU experiment.",
                notes="",
                x=720,
                y=100,
            )
            n_exp = self._make_node(
                wid,
                group_id=None,
                title="Toy Linear Scaling Experiment",
                url=f"https://weave.local/workspaces/{wid}/experiments/exp-stub-1",
                kind="experiment",
                category="documentation",
                tags=["experiment", "cpu"],
                preview="Stubbed CPU regression run comparing lr=0.001 vs 0.01",
                notes="Entry: python main.py",
                meta={"experiment_id": "exp-stub-1", "status": "succeeded", "source_type": "paper"},
                x=720,
                y=320,
            )
            n_res = self._make_node(
                wid,
                group_id=None,
                title="Result: Toy Linear Scaling Experiment (#1)",
                url=f"https://weave.local/workspaces/{wid}/experiments/exp-stub-1/results",
                kind="result",
                category="important",
                tags=["result", "experiment"],
                preview="Completed with metrics: accuracy=0.94, loss=0.112",
                notes='{\n  "accuracy": 0.94,\n  "loss": 0.112\n}',
                meta={"experiment_id": "exp-stub-1", "run_id": "run-stub-1", "metrics": {"accuracy": 0.94, "loss": 0.112}},
                x=1040,
                y=320,
            )

            self._make_edge(wid, n_paper["id"], n_repo["id"], "reference", "implements")
            self._make_edge(wid, n_paper["id"], n_exp["id"], "reference", "reproduces")
            self._make_edge(wid, n_exp["id"], n_res["id"], "supports", "produced result")
            self._make_edge(wid, n_q["id"], n_repo["id"], "related", "Suggested: both cover training setup", origin="ai", status="suggested", reason="Shared training terminology", score=0.84)

            self._seed_stub_experiment(wid, n_exp["id"], n_res["id"], [n_paper["id"], n_q["id"]])
            self._seed_stub_agents_and_memory(wid)
            self._log(wid, "page_added", {"title": n_paper["title"], "url": n_paper["url"]})
            return self.workspace_summary(wid)

    def _make_node(self, wid: str, **kwargs) -> dict:
        nid = _id()
        ts = _now()
        url = kwargs.get("url", "https://example.com")
        node = {
            "id": nid,
            "workspace_id": wid,
            "group_id": kwargs.get("group_id"),
            "title": kwargs.get("title", "Untitled"),
            "url": url,
            "domain": _domain(url),
            "favicon": "",
            "preview": kwargs.get("preview", ""),
            "category": kwargs.get("category", "reference"),
            "tags": kwargs.get("tags", []),
            "notes": kwargs.get("notes", ""),
            "ai_status": "indexed",
            "has_content": True,
            "kind": kwargs.get("kind", "webpage"),
            "meta": kwargs.get("meta"),
            "relevance": {"status": "relevant", "score": 0.88, "reason": "Stubbed relevance"},
            "quotes": [],
            "analysis": {"main_topic": "Machine Learning", "keywords": ["stub", "research"], "page_type": kwargs.get("kind", "webpage"), "summary": kwargs.get("preview", "Stub summary"), "concepts": [], "entities": []},
            "x": float(kwargs.get("x", 120)),
            "y": float(kwargs.get("y", 120)),
            "created_at": ts,
            "updated_at": ts,
        }
        self.nodes[nid] = node
        return node

    def _make_edge(self, wid: str, src: str, tgt: str, relation: str, label: str, *, origin: str = "user", status: str = "active", reason: str | None = None, score: float | None = None) -> dict:
        eid = _id()
        ts = _now()
        edge = {
            "id": eid,
            "workspace_id": wid,
            "source_id": src,
            "target_id": tgt,
            "relation": relation,
            "label": label,
            "origin": origin,
            "status": status,
            "reason": reason,
            "score": score,
            "created_at": ts,
            "updated_at": ts,
        }
        self.edges[eid] = edge
        return edge

    def _seed_stub_experiment(self, wid: str, graph_node_id: str, result_node_id: str, source_ids: list[str]) -> None:
        eid = "exp-stub-1" if "exp-stub-1" not in self.experiments else _id()
        rid = f"run-{_id()}"
        aid = f"art-{_id()}"
        ts = _now()
        logs = [
            {"ts": ts, "stream": "stdout", "line": "[sandbox] mode=stub isolated=false command=python main.py"},
            {"ts": ts, "stream": "stdout", "line": "[setup] Staged inline dataset 'points.csv' -> data/points.csv"},
            {"ts": ts, "stream": "stdout", "line": "Epoch 1/2: loss=0.312 accuracy=0.81"},
            {"ts": ts, "stream": "stdout", "line": "Epoch 2/2: loss=0.112 accuracy=0.94"},
            {"ts": ts, "stream": "stdout", "line": 'WEAVE_METRIC: {"accuracy": 0.94, "loss": 0.112}'},
        ]
        art = {
            "id": aid,
            "run_id": rid,
            "experiment_id": eid,
            "name": "metrics_summary.csv",
            "rel_path": "out/metrics_summary.csv",
            "kind": "table",
            "mime_type": "text/csv",
            "size_bytes": 48,
            "sha256": "stub-sha256",
            "download_url": f"/experiments/{eid}/artifacts/{aid}",
            "content": "epoch,loss,accuracy\n1,0.312,0.81\n2,0.112,0.94\n",
            "created_at": ts,
        }
        result = {
            "id": f"res-{_id()}",
            "run_id": rid,
            "experiment_id": eid,
            "summary": "Completed with metrics: accuracy=0.94, loss=0.112",
            "metrics": {"accuracy": 0.94, "loss": 0.112},
            "tables": [{"name": "out/metrics_summary.csv", "columns": ["epoch", "loss", "accuracy"], "rows": [["1", "0.312", "0.81"], ["2", "0.112", "0.94"]]}],
            "graph_node_id": result_node_id,
            "created_at": ts,
        }
        run = {
            "id": rid,
            "experiment_id": eid,
            "parent_run_id": None,
            "run_number": 1,
            "status": "succeeded",
            "sandbox_mode": "stub",
            "isolation_details": {"backend": "stub", "isolated": False, "note": "Stubbed run for frontend testing"},
            "command": "python main.py",
            "params": {"lr": 0.001, "epochs": 2},
            "env_snapshot": {"python": "3.12.0 (stub)", "packages": ["numpy==2.0.0"]},
            "safety_report": {"blocked": False, "requires_approval": False, "findings": []},
            "approval_required": False,
            "approval_reason": "",
            "approved_by": None,
            "approved_at": None,
            "exit_code": 0,
            "duration_ms": 420,
            "error_report": None,
            "error_graph_node_id": None,
            "result": result,
            "artifacts": [{k: v for k, v in art.items() if k != "content"}],
            "_artifact_blobs": {aid: art},
            "_logs": logs,
            "fixes": [],
            "started_at": ts,
            "finished_at": ts,
            "created_at": ts,
        }
        self.experiments[eid] = {
            "id": eid,
            "workspace_id": wid,
            "parent_experiment_id": None,
            "title": "Toy Linear Scaling Experiment",
            "description": "Stubbed CPU experiment for testing experiment & comparison panels.",
            "source_type": "paper",
            "source_node_ids": source_ids,
            "dataset_refs": [{"name": "points.csv", "format": "csv", "inline_content": "x,y\n1,2\n2,4\n"}],
            "files": {"main.py": "import json\nprint('Stub experiment script')\n"},
            "entry_command": "python main.py",
            "env_config": {"python_version": "3.12", "timeout_s": 60, "memory_mb": 1024, "allow_network": False},
            "dependencies": [],
            "params": {"lr": 0.001, "epochs": 2},
            "status": "succeeded",
            "graph_node_id": graph_node_id,
            "what_if_children": [],
            "runs": [run],
            "created_at": ts,
            "updated_at": ts,
            "completed_at": ts,
        }

    def _seed_stub_agents_and_memory(self, wid: str) -> None:
        ts = _now()
        tid = f"task-{_id()}"
        self.agent_tasks[tid] = {
            "id": tid,
            "workspace_id": wid,
            "title": "Plan and reproduce baseline experiment",
            "assigned_agent": "experiment_planning",
            "status": "awaiting_approval",
            "progress": 0.6,
            "requires_approval": True,
            "proposed_action": "Run what-if experiment with lr=0.01 (CPU, 60s limit)",
            "created_at": ts,
            "updated_at": ts,
        }
        self.agent_activity.insert(
            0,
            {"id": _id(), "workspace_id": wid, "task_id": tid, "agent": "paper_understanding", "status": "completed", "message": "Summarized Attention Is All You Need", "created_at": ts},
        )
        self.agent_activity.insert(
            0,
            {"id": _id(), "workspace_id": wid, "task_id": tid, "agent": "experiment_planning", "status": "awaiting_approval", "message": "Proposed lr=0.01 experiment plan; waiting for researcher approval", "created_at": ts},
        )
        self.research_memory.append(
            {
                "id": _id(),
                "workspace_id": wid,
                "kind": "verified_outcome",
                "verified": True,
                "title": "Baseline lr=0.001 reached accuracy 0.94",
                "detail": "Verified from Run #1 (exp-stub-1) with CPU sandbox.",
                "tags": ["lr=0.001", "verified"],
                "created_at": ts,
            }
        )
        self.research_memory.append(
            {
                "id": _id(),
                "workspace_id": wid,
                "kind": "ai_suggestion",
                "verified": False,
                "title": "Try cosine annealing schedule on toy dataset",
                "detail": "AI-suggested direction (unverified).",
                "tags": ["suggestion"],
                "created_at": ts,
            }
        )

    def workspace_summary(self, wid: str) -> dict:
        ws = self.workspaces[wid]
        return {
            **ws,
            "node_count": sum(1 for n in self.nodes.values() if n["workspace_id"] == wid),
            "edge_count": sum(1 for e in self.edges.values() if e["workspace_id"] == wid),
            "group_count": sum(1 for g in self.groups.values() if g["workspace_id"] == wid),
        }

    def workspace_detail(self, wid: str) -> dict:
        return {
            "workspace": self.workspace_summary(wid),
            "nodes": [n for n in self.nodes.values() if n["workspace_id"] == wid],
            "edges": [e for e in self.edges.values() if e["workspace_id"] == wid],
            "groups": [g for g in self.groups.values() if g["workspace_id"] == wid],
            "session": self.sessions[wid],
            "events": self.events.get(wid, [])[:40],
        }

    def experiment_out(self, eid: str, include_runs: bool = True) -> dict:
        exp = self.experiments[eid]
        runs_clean = []
        for r in exp["runs"]:
            runs_clean.append({k: v for k, v in r.items() if not k.startswith("_")})
        children = [
            {"id": c["id"], "title": c["title"], "status": c["status"]}
            for c in self.experiments.values()
            if c.get("parent_experiment_id") == eid
        ]
        out = {
            **{k: v for k, v in exp.items() if k != "runs"},
            "what_if_children": children,
            "latest_run": runs_clean[-1] if runs_clean else None,
        }
        if include_runs:
            out["runs"] = runs_clean
        return out


STORE = StubStore()


class StubHandler(BaseHTTPRequestHandler):
    server_version = "WeaveStub/1.0"

    def log_message(self, fmt: str, *args) -> None:
        print(f"[stub] {self.address_string()} - {fmt % args}")

    def _cors_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")
        self.send_header("Access-Control-Expose-Headers", "Content-Disposition")

    def _send_json(self, code: int, payload: object) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, code: int, body: bytes, content_type: str, filename: str | None = None) -> None:
        self.send_response(code)
        self._cors_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(body)

    def _send_empty(self, code: int = 204) -> None:
        self.send_response(code)
        self._cors_headers()
        self.end_headers()

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def do_OPTIONS(self) -> None:
        self._send_empty(204)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        with STORE.lock:
            if path == "/health":
                return self._send_json(200, {"ok": True, "ai": True, "storage": "stub", "version": "2.0.0-stub"})
            if path == "/meta":
                return self._send_json(200, {"categories": ["important", "reference", "background", "paper", "documentation", "question", "to-read"], "relations": ["related", "reference", "parent", "child", "supports", "custom"]})
            if path == "/ai/health":
                return self._send_json(200, {"enabled": True, "llm_ok": True, "llm_mode": "stub", "offline": False, "embed_ok": True, "store_ok": True})
            if path == "/workspaces":
                rows = [STORE.workspace_summary(wid) for wid in STORE.workspaces]
                return self._send_json(200, rows)
            if m := re.fullmatch(r"/workspaces/([^/]+)", path):
                wid = m.group(1)
                if wid not in STORE.workspaces:
                    return self._send_json(404, {"detail": "Workspace not found"})
                return self._send_json(200, STORE.workspace_detail(wid))
            if path == "/search":
                q = (qs.get("q", [""])[0]).strip().lower()
                if not q:
                    return self._send_json(200, [])
                hits = []
                for wid, ws in STORE.workspaces.items():
                    if q in ws["name"].lower() or q in ws["notes"].lower():
                        hits.append({"kind": "workspace", "id": wid, "workspace_id": wid, "title": ws["name"], "subtitle": "Workspace"})
                for nid, n in STORE.nodes.items():
                    if q in n["title"].lower() or q in n["notes"].lower() or q in n["preview"].lower() or q in n["domain"].lower():
                        hits.append({"kind": "node", "id": nid, "workspace_id": n["workspace_id"], "title": n["title"], "subtitle": n["domain"] or n["kind"]})
                for gid, g in STORE.groups.items():
                    if q in g["name"].lower():
                        hits.append({"kind": "group", "id": gid, "workspace_id": g["workspace_id"], "title": g["name"], "subtitle": "Group"})
                return self._send_json(200, hits[:30])
            if m := re.fullmatch(r"/workspaces/([^/]+)/export/([^/]+)", path):
                wid, fmt = m.group(1), m.group(2)
                if wid not in STORE.workspaces:
                    return self._send_json(404, {"detail": "Workspace not found"})
                detail = STORE.workspace_detail(wid)
                slug = _slug(detail["workspace"]["name"])
                if fmt == "json":
                    return self._send_bytes(200, json.dumps({"version": 1, **detail}, indent=2).encode(), "application/json", f"{slug}.json")
                if fmt == "md":
                    lines = [f"# {detail['workspace']['name']}", "", "## Sources"] + [f"- [{n['title']}]({n['url']})" for n in detail["nodes"]]
                    return self._send_bytes(200, "\n".join(lines).encode(), "text/markdown; charset=utf-8", f"{slug}.md")
                if fmt == "bibtex":
                    bib = "\n\n".join(f"@misc{{{n['id']},\n  title = {{{n['title']}}},\n  url = {{{n['url']}}}\n}}" for n in detail["nodes"])
                    return self._send_bytes(200, bib.encode(), "text/plain; charset=utf-8", f"{slug}.bib")
                if fmt == "apa":
                    apa = "\n\n".join(f"{n['domain'] or 'Weave'}. (n.d.). *{n['title']}*. {n['url']}" for n in detail["nodes"])
                    return self._send_bytes(200, apa.encode(), "text/plain; charset=utf-8", f"{slug}-apa.txt")
                if fmt == "obsidian":
                    buf = io.BytesIO()
                    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
                        for n in detail["nodes"]:
                            z.writestr(f"Sources/{_slug(n['title'])}.md", f"# {n['title']}\n\n{n['url']}\n\n{n['notes']}\n")
                    return self._send_bytes(200, buf.getvalue(), "application/zip", f"{slug}-obsidian.zip")
                return self._send_json(400, {"detail": "Unsupported export format"})
            if m := re.fullmatch(r"/ai/workspaces/([^/]+)/suggestions", path):
                wid = m.group(1)
                edges = [
                    {**e, "source_title": STORE.nodes.get(e["source_id"], {}).get("title", e["source_id"]), "target_title": STORE.nodes.get(e["target_id"], {}).get("title", e["target_id"])}
                    for e in STORE.edges.values()
                    if e["workspace_id"] == wid and e["origin"] == "ai" and e["status"] == "suggested"
                ]
                groups = [g for g in STORE.groups.values() if g["workspace_id"] == wid and g["origin"] == "ai" and g["status"] == "suggested"]
                return self._send_json(200, {"edges": edges, "groups": groups})
            if m := re.fullmatch(r"/ai/workspaces/([^/]+)/insights", path):
                wid = m.group(1)
                ns = [n["id"] for n in STORE.nodes.values() if n["workspace_id"] == wid]
                return self._send_json(200, {"metrics": {"components": [ns], "hubs": ns[:1], "isolated": ns[-1:], "bridge_nodes": []}, "narrative": {"key_clusters": ["Stubbed cluster summary"], "hub_sources": ns[:1], "isolated_sources": ns[-1:], "potential_gaps": ["Stubbed gap: try adding a negative control run."]}})
            if m := re.fullmatch(r"/ai/workspaces/([^/]+)/report/latest", path):
                wid = m.group(1)
                ws = STORE.workspaces.get(wid, {"name": "Workspace"})
                return self._send_json(200, {"id": "rep-stub", "markdown": f"# {ws['name']}\n\n## Executive Summary\n\nStubbed research report (no LLM key required).", "sources": []})
            if m := re.fullmatch(r"/ai/nodes/([^/]+)/notes", path):
                nid = m.group(1)
                return self._send_json(200, [n for n in STORE.ai_notes.values() if n.get("node_id") == nid])
            if m := re.fullmatch(r"/ai/workspaces/([^/]+)/notes", path):
                wid = m.group(1)
                return self._send_json(200, [n for n in STORE.ai_notes.values() if n.get("workspace_id") == wid and not n.get("node_id")])

            # Person 1 Experiment endpoints
            if path == "/experiments":
                wid = qs.get("workspace_id", [""])[0]
                rows = [STORE.experiment_out(e["id"], include_runs=False) for e in STORE.experiments.values() if not wid or e["workspace_id"] == wid]
                return self._send_json(200, rows)
            if m := re.fullmatch(r"/experiments/([^/]+)", path):
                eid = m.group(1)
                if eid not in STORE.experiments:
                    return self._send_json(404, {"detail": "Experiment not found"})
                return self._send_json(200, STORE.experiment_out(eid, include_runs=True))
            if m := re.fullmatch(r"/experiments/([^/]+)/logs", path):
                eid = m.group(1)
                if eid not in STORE.experiments:
                    return self._send_json(404, {"detail": "Experiment not found"})
                exp = STORE.experiments[eid]
                run = exp["runs"][-1] if exp["runs"] else None
                entries = run["_logs"] if run else []
                return self._send_json(200, {"experiment_id": eid, "run_id": run["id"] if run else None, "status": run["status"] if run else exp["status"], "entries": entries, "total": len(entries), "offset": 0, "has_more": False})
            if m := re.fullmatch(r"/experiments/([^/]+)/logs/stream", path):
                eid = m.group(1)
                if eid not in STORE.experiments:
                    return self._send_json(404, {"detail": "Experiment not found"})
                exp = STORE.experiments[eid]
                run = exp["runs"][-1] if exp["runs"] else None
                self.send_response(200)
                self._cors_headers()
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                for entry in (run["_logs"] if run else []):
                    self.wfile.write(f"event: log\ndata: {json.dumps(entry)}\n\n".encode())
                self.wfile.write(f"event: status\ndata: {json.dumps({'status': run['status'] if run else exp['status']})}\n\n".encode())
                self.wfile.write(f"event: done\ndata: {json.dumps({'run_id': run['id'] if run else None})}\n\n".encode())
                self.wfile.flush()
                return
            if m := re.fullmatch(r"/experiments/([^/]+)/results", path):
                eid = m.group(1)
                if eid not in STORE.experiments:
                    return self._send_json(404, {"detail": "Experiment not found"})
                exp = STORE.experiments[eid]
                run = exp["runs"][-1] if exp["runs"] else None
                comp = _compare_parent(eid)
                return self._send_json(200, {"experiment_id": eid, "run_id": run["id"] if run else None, "run_number": run["run_number"] if run else 0, "status": run["status"] if run else exp["status"], "duration_ms": run["duration_ms"] if run else None, "result": run["result"] if run else None, "artifacts": run["artifacts"] if run else [], "comparison": comp})
            if m := re.fullmatch(r"/experiments/([^/]+)/artifacts/([^/]+)", path):
                eid, aid = m.group(1), m.group(2)
                exp = STORE.experiments.get(eid)
                if not exp:
                    return self._send_json(404, {"detail": "Experiment not found"})
                for r in exp["runs"]:
                    blob = r.get("_artifact_blobs", {}).get(aid)
                    if blob:
                        return self._send_bytes(200, blob["content"].encode("utf-8"), blob["mime_type"], blob["name"])
                return self._send_json(404, {"detail": "Artifact not found"})
            if m := re.fullmatch(r"/experiments/([^/]+)/debug", path):
                eid = m.group(1)
                if eid not in STORE.experiments:
                    return self._send_json(404, {"detail": "Experiment not found"})
                exp = STORE.experiments[eid]
                run = exp["runs"][-1] if exp["runs"] else None
                return self._send_json(200, {"experiment_id": eid, "run_id": run["id"] if run else None, "status": run["status"] if run else exp["status"], "sandbox_mode": "stub", "exit_code": run["exit_code"] if run else None, "error_report": run["error_report"] if run else None, "fixes": run["fixes"] if run else [], "stderr_tail": []})
            if m := re.fullmatch(r"/experiments/([^/]+)/compare", path):
                comp = _compare_parent(m.group(1))
                if comp is None:
                    return self._send_json(404, {"detail": "No parent experiment to compare against"})
                return self._send_json(200, comp)

            # Person 2 Agent & Memory stub endpoints
            if path == "/agents":
                return self._send_json(200, {"agents": [{"name": "paper_understanding", "status": "idle"}, {"name": "experiment_planning", "status": "waiting_approval"}, {"name": "research_assistant", "status": "idle"}, {"name": "report", "status": "idle"}]})
            if path == "/agents/tasks":
                wid = qs.get("workspace_id", [""])[0]
                return self._send_json(200, [t for t in STORE.agent_tasks.values() if not wid or t["workspace_id"] == wid])
            if m := re.fullmatch(r"/agents/tasks/([^/]+)", path):
                task = STORE.agent_tasks.get(m.group(1))
                return self._send_json(200, task) if task else self._send_json(404, {"detail": "Task not found"})
            if path == "/agents/activity":
                wid = qs.get("workspace_id", [""])[0]
                return self._send_json(200, [a for a in STORE.agent_activity if not wid or a["workspace_id"] == wid])
            if path == "/research-memory":
                wid = qs.get("workspace_id", [""])[0]
                return self._send_json(200, [m for m in STORE.research_memory if not wid or m["workspace_id"] == wid])

        self._send_json(404, {"detail": f"Stub route not found: GET {path}"})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        body = self._read_json()
        with STORE.lock:
            if path == "/workspaces":
                wid = _id()
                ts = _now()
                STORE.workspaces[wid] = {"id": wid, "name": (body.get("name") or "Workspace").strip(), "description": body.get("description", ""), "notes": "", "color": body.get("color", "#d6ff4a"), "created_at": ts, "updated_at": ts}
                STORE.sessions[wid] = {"id": _id(), "workspace_id": wid, "tracking_enabled": True, "created_at": ts, "updated_at": ts}
                STORE.events[wid] = []
                return self._send_json(201, STORE.workspace_summary(wid))
            if path == "/sample-workspace":
                return self._send_json(201, STORE.seed_sample("Sample Research Map"))
            if path == "/import":
                return self._send_json(201, STORE.seed_sample((body.get("workspace") or {}).get("name") or "Imported Workspace"))
            if m := re.fullmatch(r"/workspaces/([^/]+)/nodes", path):
                wid = m.group(1)
                if wid not in STORE.workspaces:
                    return self._send_json(404, {"detail": "Workspace not found"})
                n = STORE._make_node(wid, title=body.get("title") or body.get("url") or "New Page", url=body.get("url") or "https://example.com", preview=body.get("preview", ""), category=body.get("category", "reference"), tags=body.get("tags", []), notes=body.get("notes", ""), x=body.get("x", 160), y=body.get("y", 160), group_id=body.get("group_id"))
                STORE._log(wid, "page_added", {"title": n["title"], "url": n["url"]})
                return self._send_json(201, {**n, "existing": False})
            if m := re.fullmatch(r"/workspaces/([^/]+)/nodes/bulk", path):
                wid = m.group(1)
                out = []
                for p in body.get("pages", []):
                    n = STORE._make_node(wid, title=p.get("title") or p.get("url") or "Page", url=p.get("url") or "https://example.com", notes=p.get("notes", ""), preview=p.get("description", ""))
                    out.append({**n, "existing": False})
                return self._send_json(201, out)
            if m := re.fullmatch(r"/nodes/([^/]+)/duplicate", path):
                orig = STORE.nodes.get(m.group(1))
                if not orig:
                    return self._send_json(404, {"detail": "Page not found"})
                dup = STORE._make_node(orig["workspace_id"], title=orig["title"], url=orig["url"], preview=orig["preview"], category=orig["category"], tags=list(orig["tags"]), notes=orig["notes"], x=orig["x"] + 36, y=orig["y"] + 36, group_id=orig["group_id"])
                return self._send_json(201, dup)
            if m := re.fullmatch(r"/nodes/([^/]+)/quotes", path):
                node = STORE.nodes.get(m.group(1))
                if not node:
                    return self._send_json(404, {"detail": "Page not found"})
                text = (body.get("text") or "").strip()
                node["quotes"].append({"id": _id(), "kind": "quote", "text": text, "link": node["url"]})
                return self._send_json(201, node)
            if m := re.fullmatch(r"/nodes/([^/]+)/(keep|refresh)", path):
                node = STORE.nodes.get(m.group(1))
                return self._send_json(200, node) if node else self._send_json(404, {"detail": "Page not found"})
            if m := re.fullmatch(r"/workspaces/([^/]+)/edges", path):
                wid = m.group(1)
                e = STORE._make_edge(wid, body["source_id"], body["target_id"], body.get("relation", "related"), body.get("label", ""))
                return self._send_json(201, e)
            if m := re.fullmatch(r"/workspaces/([^/]+)/groups", path):
                wid = m.group(1)
                gid = _id()
                ts = _now()
                g = {"id": gid, "workspace_id": wid, "name": body.get("name", "Group"), "color": body.get("color", "#e8f0fe"), "notes": body.get("notes", ""), "x": float(body.get("x", 40)), "y": float(body.get("y", 40)), "width": float(body.get("width", 480)), "height": float(body.get("height", 320)), "origin": "user", "status": "active", "member_ids": body.get("node_ids", []), "background": {"enabled": False, "topic": "", "url": None, "credit": None}, "created_at": ts, "updated_at": ts}
                STORE.groups[gid] = g
                for nid in g["member_ids"]:
                    if nid in STORE.nodes:
                        STORE.nodes[nid]["group_id"] = gid
                return self._send_json(201, g)
            if m := re.fullmatch(r"/workspaces/([^/]+)/layout", path):
                for n in body.get("nodes", []):
                    if n["id"] in STORE.nodes:
                        STORE.nodes[n["id"]]["x"] = n["x"]
                        STORE.nodes[n["id"]]["y"] = n["y"]
                        if n.get("update_group"):
                            STORE.nodes[n["id"]]["group_id"] = n.get("group_id")
                for g in body.get("groups", []):
                    if g["id"] in STORE.groups:
                        STORE.groups[g["id"]].update({"x": g["x"], "y": g["y"], "width": g["width"], "height": g["height"]})
                return self._send_json(200, {"ok": True})
            if m := re.fullmatch(r"/ai/workspaces/([^/]+)/agent", path):
                wid = m.group(1)
                msg = body.get("message", "")
                ns = [n for n in STORE.nodes.values() if n["workspace_id"] == wid]
                cites = [{"n": 1, "node_id": ns[0]["id"], "title": ns[0]["title"], "url": ns[0]["url"], "snippet": ns[0]["preview"]}] if ns else []
                is_report = "report" in msg.lower()
                report_md = f"# {STORE.workspaces.get(wid, {}).get('name', 'Research')}\n\n## Executive Summary\n\nStubbed synthesis generated for: `{msg}`.\n\n## Key Findings\n\n- Workspace contains {len(ns)} source(s) [1].\n" if is_report else None
                return self._send_json(200, {"plan": {"planner": "stub", "steps": [{"agent": "research_assistant", "reason": "Stubbed response"}]}, "steps": [{"agent": "research_assistant", "status": "ok", "summary": "Answered via stub."}], "answer": f"[Stub AI] Answer for: “{msg}”. Based on {len(ns)} source(s) in this workspace [1].", "citations": cites, "suggestions": None, "report": report_md, "report_data": None, "report_sources": cites if is_report else [], "analyses": [], "tools": ["stub_search"], "changed": False, "fallback": False, "conversation_id": body.get("conversation_id") or _id()})
            if m := re.fullmatch(r"/ai/suggestions/([^/]+)/(accept|dismiss)", path):
                sid, act = m.group(1), m.group(2)
                if sid in STORE.edges:
                    STORE.edges[sid]["status"] = "active" if act == "accept" else "dismissed"
                return self._send_json(200, {"id": sid, "status": "active" if act == "accept" else "dismissed"})
            if m := re.fullmatch(r"/ai/workspaces/([^/]+)/suggestions/(accept-all|dismiss-all)", path):
                wid, act = m.group(1), m.group(2)
                target = "active" if act == "accept-all" else "dismissed"
                cnt = 0
                for e in STORE.edges.values():
                    if e["workspace_id"] == wid and e["origin"] == "ai" and e["status"] == "suggested":
                        e["status"] = target
                        cnt += 1
                return self._send_json(200, {"accepted": cnt} if target == "active" else {"dismissed": cnt})
            if m := re.fullmatch(r"/ai/nodes/([^/]+)/notes/generate", path):
                nid = m.group(1)
                note_id = _id()
                n = {"id": note_id, "node_id": nid, "group_id": None, "workspace_id": STORE.nodes[nid]["workspace_id"], "content": "Stubbed AI note summary for this page.", "origin": "ai"}
                STORE.ai_notes[note_id] = n
                return self._send_json(200, n)
            if m := re.fullmatch(r"/ai/workspaces/([^/]+)/notes/generate", path):
                wid = m.group(1)
                note_id = _id()
                n = {"id": note_id, "node_id": None, "group_id": body.get("group_id"), "workspace_id": wid, "content": "Stubbed AI workspace/group synthesis note.", "origin": "ai"}
                STORE.ai_notes[note_id] = n
                return self._send_json(200, n)
            if m := re.fullmatch(r"/ai/notes/([^/]+)/accept", path):
                row = STORE.ai_notes.pop(m.group(1), None)
                if not row:
                    return self._send_json(404, {"detail": "Note not found"})
                return self._send_json(200, {"notes": row["content"]})

            # Person 1 Experiment POST endpoints
            if path == "/experiments":
                wid = body.get("workspace_id", "")
                if wid not in STORE.workspaces:
                    return self._send_json(404, {"detail": "Workspace not found"})
                eid = f"exp-{_id()}"
                ts = _now()
                gnode = STORE._make_node(wid, title=body.get("title") or "Stub Experiment", url=f"https://weave.local/workspaces/{wid}/experiments/{eid}", kind="experiment", category="documentation", tags=["experiment", body.get("source_type", "custom")], preview=body.get("description", "Stubbed experiment"))
                STORE.experiments[eid] = {
                    "id": eid,
                    "workspace_id": wid,
                    "parent_experiment_id": None,
                    "title": body.get("title") or "Stub Experiment",
                    "description": body.get("description", ""),
                    "source_type": body.get("source_type", "custom"),
                    "source_node_ids": body.get("source_node_ids", []),
                    "dataset_refs": body.get("dataset_refs", []),
                    "files": body.get("files", {"main.py": "print('hello stub')\n"}),
                    "entry_command": body.get("entry_command", "python main.py"),
                    "env_config": body.get("env_config", {"python_version": "3.12", "timeout_s": 60}),
                    "dependencies": body.get("dependencies", []),
                    "params": body.get("params", {}),
                    "status": "draft",
                    "graph_node_id": gnode["id"],
                    "what_if_children": [],
                    "runs": [],
                    "created_at": ts,
                    "updated_at": ts,
                    "completed_at": None,
                }
                return self._send_json(201, STORE.experiment_out(eid))
            if m := re.fullmatch(r"/experiments/([^/]+)/run", path):
                eid = m.group(1)
                exp = STORE.experiments.get(eid)
                if not exp:
                    return self._send_json(404, {"detail": "Experiment not found"})
                run = _run_stub_experiment(exp, params_override=body.get("params_override"))
                return self._send_json(200, {k: v for k, v in run.items() if not k.startswith("_")})
            if m := re.fullmatch(r"/experiments/([^/]+)/cancel", path):
                eid = m.group(1)
                exp = STORE.experiments.get(eid)
                if not exp or not exp["runs"]:
                    return self._send_json(404, {"detail": "No run to cancel"})
                run = exp["runs"][-1]
                run["status"] = "cancelled"
                exp["status"] = "cancelled"
                return self._send_json(200, {k: v for k, v in run.items() if not k.startswith("_")})
            if m := re.fullmatch(r"/experiments/([^/]+)/rerun", path):
                orig = STORE.experiments.get(m.group(1))
                if not orig:
                    return self._send_json(404, {"detail": "Experiment not found"})
                eid = f"exp-{_id()}"
                ts = _now()
                merged_params = {**orig["params"], **(body.get("params") or {})}
                clone = {**orig, "id": eid, "parent_experiment_id": orig["id"], "title": body.get("title") or f"{orig['title']} (what-if)", "params": merged_params, "status": "draft", "runs": [], "created_at": ts, "updated_at": ts}
                STORE.experiments[eid] = clone
                if body.get("auto_run"):
                    _run_stub_experiment(clone)
                return self._send_json(201, STORE.experiment_out(eid))
            if m := re.fullmatch(r"/experiments/([^/]+)/recover", path):
                exp = STORE.experiments.get(m.group(1))
                if not exp:
                    return self._send_json(404, {"detail": "Experiment not found"})
                run = _run_stub_experiment(exp)
                return self._send_json(200, {"fix": {"id": _id(), "applied": True}, "run": {k: v for k, v in run.items() if not k.startswith("_")}})

            # Person 2 Agent task POST endpoints
            if path == "/agents/tasks":
                tid = f"task-{_id()}"
                ts = _now()
                task = {"id": tid, "workspace_id": body.get("workspace_id", next(iter(STORE.workspaces))), "title": body.get("title") or body.get("message") or "Research task", "assigned_agent": "research_orchestrator", "status": "running", "progress": 0.4, "requires_approval": False, "created_at": ts, "updated_at": ts}
                STORE.agent_tasks[tid] = task
                STORE.agent_activity.insert(0, {"id": _id(), "workspace_id": task["workspace_id"], "task_id": tid, "agent": "research_orchestrator", "status": "started", "message": f"Started task: {task['title']}", "created_at": ts})
                return self._send_json(201, task)
            if m := re.fullmatch(r"/agents/tasks/([^/]+)/(pause|resume|cancel|approve|reject|redirect)", path):
                tid, act = m.group(1), m.group(2)
                task = STORE.agent_tasks.get(tid)
                if not task:
                    return self._send_json(404, {"detail": "Task not found"})
                status_map = {"pause": "paused", "resume": "running", "cancel": "cancelled", "approve": "completed", "reject": "rejected", "redirect": "running"}
                task["status"] = status_map[act]
                task["updated_at"] = _now()
                STORE.agent_activity.insert(0, {"id": _id(), "workspace_id": task["workspace_id"], "task_id": tid, "agent": task["assigned_agent"], "status": task["status"], "message": f"Researcher action: {act}", "created_at": _now()})
                return self._send_json(200, task)

        self._send_json(404, {"detail": f"Stub route not found: POST {path}"})

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path
        body = self._read_json()
        with STORE.lock:
            if m := re.fullmatch(r"/workspaces/([^/]+)", path):
                ws = STORE.workspaces.get(m.group(1))
                if not ws:
                    return self._send_json(404, {"detail": "Workspace not found"})
                ws.update({k: v for k, v in body.items() if k in {"name", "description", "notes", "color"}})
                ws["updated_at"] = _now()
                return self._send_json(200, STORE.workspace_summary(ws["id"]))
            if m := re.fullmatch(r"/workspaces/([^/]+)/session", path):
                sess = STORE.sessions.get(m.group(1))
                if not sess:
                    return self._send_json(404, {"detail": "Workspace not found"})
                sess["tracking_enabled"] = bool(body.get("tracking_enabled", True))
                return self._send_json(200, sess)
            if m := re.fullmatch(r"/nodes/([^/]+)", path):
                node = STORE.nodes.get(m.group(1))
                if not node:
                    return self._send_json(404, {"detail": "Page not found"})
                for k in ("title", "url", "preview", "category", "tags", "notes", "x", "y", "group_id"):
                    if k in body:
                        node[k] = body[k]
                if body.get("clear_group"):
                    node["group_id"] = None
                node["updated_at"] = _now()
                return self._send_json(200, node)
            if m := re.fullmatch(r"/edges/([^/]+)", path):
                edge = STORE.edges.get(m.group(1))
                if not edge:
                    return self._send_json(404, {"detail": "Edge not found"})
                for k in ("relation", "label", "source_id", "target_id"):
                    if k in body:
                        edge[k] = body[k]
                edge["updated_at"] = _now()
                return self._send_json(200, edge)
            if m := re.fullmatch(r"/groups/([^/]+)", path):
                group = STORE.groups.get(m.group(1))
                if not group:
                    return self._send_json(404, {"detail": "Group not found"})
                for k in ("name", "color", "notes", "x", "y", "width", "height"):
                    if k in body:
                        group[k] = body[k]
                group["updated_at"] = _now()
                return self._send_json(200, group)
            if m := re.fullmatch(r"/ai/notes/([^/]+)", path):
                note = STORE.ai_notes.get(m.group(1))
                if not note:
                    return self._send_json(404, {"detail": "Note not found"})
                note["content"] = body.get("content", note["content"])
                return self._send_json(200, note)
        self._send_json(404, {"detail": f"Stub route not found: PATCH {path}"})

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        with STORE.lock:
            if m := re.fullmatch(r"/workspaces/([^/]+)", path):
                STORE.workspaces.pop(m.group(1), None)
                return self._send_empty(204)
            if m := re.fullmatch(r"/nodes/([^/]+)", path):
                nid = m.group(1)
                STORE.nodes.pop(nid, None)
                for eid in [k for k, e in STORE.edges.items() if e["source_id"] == nid or e["target_id"] == nid]:
                    STORE.edges.pop(eid, None)
                return self._send_empty(204)
            if m := re.fullmatch(r"/edges/([^/]+)", path):
                STORE.edges.pop(m.group(1), None)
                return self._send_empty(204)
            if m := re.fullmatch(r"/groups/([^/]+)", path):
                gid = m.group(1)
                STORE.groups.pop(gid, None)
                for n in STORE.nodes.values():
                    if n["group_id"] == gid:
                        n["group_id"] = None
                return self._send_empty(204)
            if m := re.fullmatch(r"/ai/notes/([^/]+)", path):
                STORE.ai_notes.pop(m.group(1), None)
                return self._send_empty(204)
        self._send_empty(204)


def _run_stub_experiment(exp: dict, *, params_override: dict | None = None) -> dict:
    ts = _now()
    rid = f"run-{_id()}"
    params = {**exp["params"], **(params_override or {})}
    lr = float(params.get("lr", 0.001)) if isinstance(params.get("lr", 0.001), (int, float)) else 0.001
    acc = round(min(0.99, 0.88 + lr * 8.0), 4)
    loss = round(max(0.02, 0.2 - lr * 6.0), 4)
    metrics = {"accuracy": acc, "loss": loss}
    result = {
        "id": f"res-{_id()}",
        "run_id": rid,
        "experiment_id": exp["id"],
        "summary": f"Stubbed run finished: accuracy={acc}, loss={loss}",
        "metrics": metrics,
        "tables": [],
        "graph_node_id": None,
        "created_at": ts,
    }
    run = {
        "id": rid,
        "experiment_id": exp["id"],
        "parent_run_id": exp["runs"][-1]["id"] if exp["runs"] else None,
        "run_number": len(exp["runs"]) + 1,
        "status": "succeeded",
        "sandbox_mode": "stub",
        "isolation_details": {"backend": "stub", "isolated": False},
        "command": exp["entry_command"],
        "params": params,
        "env_snapshot": {"python": "3.12.0 (stub)"},
        "safety_report": {"blocked": False, "requires_approval": False, "findings": []},
        "approval_required": False,
        "approval_reason": "",
        "approved_by": None,
        "approved_at": None,
        "exit_code": 0,
        "duration_ms": 250,
        "error_report": None,
        "error_graph_node_id": None,
        "result": result,
        "artifacts": [],
        "_artifact_blobs": {},
        "_logs": [
            {"ts": ts, "stream": "stdout", "line": f"[stub] Executing {exp['entry_command']} with params={json.dumps(params)}"},
            {"ts": ts, "stream": "stdout", "line": f"WEAVE_METRIC: {json.dumps(metrics)}"},
        ],
        "fixes": [],
        "started_at": ts,
        "finished_at": ts,
        "created_at": ts,
    }
    exp["runs"].append(run)
    exp["status"] = "succeeded"
    exp["completed_at"] = ts
    exp["updated_at"] = ts
    return run


def _compare_parent(eid: str) -> dict | None:
    exp = STORE.experiments.get(eid)
    if not exp or not exp.get("parent_experiment_id"):
        return None
    parent = STORE.experiments.get(exp["parent_experiment_id"])
    if not parent:
        return None
    m1 = (parent["runs"][-1]["result"] or {}).get("metrics", {}) if parent["runs"] else {}
    m2 = (exp["runs"][-1]["result"] or {}).get("metrics", {}) if exp["runs"] else {}
    param_diffs = [{"param": k, "original": parent["params"].get(k), "rerun": exp["params"].get(k)} for k in sorted(set(parent["params"]) | set(exp["params"])) if parent["params"].get(k) != exp["params"].get(k)]
    metric_diffs = []
    for k in sorted(set(m1) | set(m2)):
        v1, v2 = m1.get(k), m2.get(k)
        delta = round(v2 - v1, 6) if isinstance(v1, (int, float)) and isinstance(v2, (int, float)) else None
        pct = round(((v2 - v1) / abs(v1)) * 100.0, 2) if delta is not None and v1 else None
        metric_diffs.append({"metric": k, "original": v1, "rerun": v2, "delta": delta, "pct_change": pct})
    return {
        "original": {"title": parent["title"], "status": parent["status"], "params": parent["params"], "metrics": m1},
        "rerun": {"title": exp["title"], "status": exp["status"], "params": exp["params"], "metrics": m2},
        "param_diffs": param_diffs,
        "metric_diffs": metric_diffs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Weave Research zero-dependency stub API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), StubHandler)
    print(f"Weave Stub API listening on http://{args.host}:{args.port} (no AI keys or backend DB needed)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down stub API.")
        server.server_close()


if __name__ == "__main__":
    main()

