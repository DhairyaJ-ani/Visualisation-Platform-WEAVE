import json
import time

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import init_db
from app.experiments import ensure_experiment_tables, reset_migration_cache, router as experiments_router
from app.main import app as core_app


def _make_client(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'exp.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("AI_ENABLED", "false")
    monkeypatch.setenv("WEAVE_EXPERIMENTS_DIR", str(tmp_path / "exp_data"))
    monkeypatch.setenv("LLM_API_KEY", "super-secret-host-key-must-never-leak")
    reset_migration_cache()
    init_db(url)
    ensure_experiment_tables()

    test_app = FastAPI()
    for route in core_app.routes:
        test_app.router.routes.append(route)
    test_app.include_router(experiments_router)
    client = TestClient(test_app)
    client.__enter__()
    return client


def _workspace_with_sources(client):
    ws = client.post("/workspaces", json={"name": "CPU ML Desk", "description": "Reproduce small regression"})
    assert ws.status_code == 201
    wid = ws.json()["id"]

    paper = client.post(
        f"/workspaces/{wid}/nodes",
        json={"title": "Linear Scaling Paper", "url": "https://arxiv.org/abs/2401.00001", "category": "paper", "notes": "Tests linear scaling"},
    )
    question = client.post(
        f"/workspaces/{wid}/nodes",
        json={"title": "Does slope stay stable?", "url": "https://example.org/q1", "category": "question"},
    )
    note = client.post(
        f"/workspaces/{wid}/nodes",
        json={"title": "Dataset Note", "url": "https://example.org/note1", "category": "background", "notes": "Use small CSV"},
    )
    assert paper.status_code == 201 and question.status_code == 201 and note.status_code == 201
    return wid, paper.json()["id"], question.json()["id"], note.json()["id"]


def test_create_experiment_from_sources_and_validation(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    wid, paper_id, question_id, note_id = _workspace_with_sources(client)

    # Create from paper + question + note + inline dataset
    created = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "source_type": "paper",
            "source_node_ids": [paper_id, question_id, note_id],
            "dataset_refs": [{"name": "points.csv", "inline_content": "x,y\n1,2\n2,4\n3,6\n", "format": "csv"}],
            "files": {"main.py": "print('hello')\n"},
            "entry_command": "python main.py",
            "params": {"scale": 1},
        },
    )
    assert created.status_code == 201
    exp = created.json()
    assert exp["title"].startswith("Experiment: Linear Scaling Paper")
    assert exp["status"] == "draft"
    assert exp["graph_node_id"] is not None

    # Verify graph node and edges persisted through existing workspace API
    ws_detail = client.get(f"/workspaces/{wid}").json()
    node_ids = {n["id"] for n in ws_detail["nodes"]}
    assert exp["graph_node_id"] in node_ids
    reproduces_edges = [e for e in ws_detail["edges"] if e["target_id"] == exp["graph_node_id"] and e["label"] == "reproduces"]
    assert len(reproduces_edges) == 3

    # Invalid configuration checks
    bad_path = client.post(
        "/experiments",
        json={"workspace_id": wid, "files": {"../escape.py": "print(1)"}},
    )
    assert bad_path.status_code == 422

    bad_url = client.post(
        "/experiments",
        json={"workspace_id": wid, "dataset_refs": [{"name": "d", "url": "file:///etc/passwd"}]},
    )
    assert bad_url.status_code == 422

    bad_env = client.post(
        "/experiments",
        json={"workspace_id": wid, "env_config": {"env_vars": {"LD_PRELOAD": "/tmp/evil.so"}}},
    )
    assert bad_env.status_code == 422

    bad_source = client.post(
        "/experiments",
        json={"workspace_id": wid, "source_node_ids": ["missing-node"]},
    )
    assert bad_source.status_code == 400


def test_real_execution_logs_results_artifacts_and_sandbox_isolation(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    wid, paper_id, _, _ = _workspace_with_sources(client)

    script = """
import csv, json, os, sys

with open(os.environ["WEAVE_PARAMS_PATH"]) as f:
    params = json.load(f)
mult = params["multiplier"]

total = 0.0
rows = []
with open("data/points.csv") as f:
    for r in csv.DictReader(f):
        val = float(r["y"]) * mult
        total += val
        rows.append([r["x"], val])

os.makedirs("out", exist_ok=True)
with open("out/summary.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["x", "scaled_y"])
    w.writerows(rows)

secret_leaked = "LLM_API_KEY" in os.environ
with open("metrics.json", "w") as f:
    json.dump({"scaled_sum": total, "row_count": len(rows), "secret_leaked": secret_leaked}, f)

print("stdout line 1")
print(f"WEAVE_METRIC: {json.dumps({'multiplier_used': mult})}")
print("stderr line 1", file=sys.stderr)
"""

    created = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Scaled Sum Test",
            "source_type": "dataset",
            "source_node_ids": [paper_id],
            "dataset_refs": [{"name": "points.csv", "inline_content": "x,y\n1,2\n2,3\n", "format": "csv"}],
            "files": {"main.py": script},
            "params": {"multiplier": 2},
            "entry_command": "python main.py",
        },
    )
    assert created.status_code == 201
    exp_id = created.json()["id"]

    run = client.post(f"/experiments/{exp_id}/run", json={"sync": True})
    assert run.status_code == 200
    run_data = run.json()
    assert run_data["status"] == "succeeded"
    assert run_data["exit_code"] == 0
    assert run_data["duration_ms"] >= 0
    assert run_data["sandbox_mode"] in {"bwrap", "docker", "restricted_subprocess"}

    # Logs persisted and filterable
    all_logs = client.get(f"/experiments/{exp_id}/logs").json()
    assert any("stdout line 1" in e["line"] for e in all_logs["entries"])
    stderr_logs = client.get(f"/experiments/{exp_id}/logs", params={"stream": "stderr"}).json()
    assert any("stderr line 1" in e["line"] for e in stderr_logs["entries"])

    # SSE endpoint replays persisted logs cleanly
    sse = client.get(f"/experiments/{exp_id}/logs/stream")
    assert sse.status_code == 200
    assert "event: log" in sse.text
    assert "stdout line 1" in sse.text

    # Results & artifacts persisted
    res = client.get(f"/experiments/{exp_id}/results").json()
    assert res["result"]["metrics"]["scaled_sum"] == 10.0
    assert res["result"]["metrics"]["multiplier_used"] == 2
    assert res["result"]["metrics"]["secret_leaked"] is False
    assert len(res["result"]["tables"]) >= 1
    assert any(a["name"] == "summary.csv" for a in res["artifacts"])
    art = next(a for a in res["artifacts"] if a["name"] == "summary.csv")
    dl = client.get(art["download_url"])
    assert dl.status_code == 200
    assert "scaled_y" in dl.text

    # Result node linked on research graph
    ws_detail = client.get(f"/workspaces/{wid}").json()
    result_nodes = [n for n in ws_detail["nodes"] if n["kind"] == "result"]
    assert len(result_nodes) == 1
    assert result_nodes[0]["meta"]["metrics"]["scaled_sum"] == 10.0

    # What-if rerun keeps original untouched and records comparison delta
    rerun = client.post(
        f"/experiments/{exp_id}/rerun",
        json={"params": {"multiplier": 5}, "auto_run": True, "sync": True},
    )
    assert rerun.status_code == 201
    rerun_exp = rerun.json()
    assert rerun_exp["parent_experiment_id"] == exp_id
    assert rerun_exp["latest_run"]["status"] == "succeeded"

    orig_res = client.get(f"/experiments/{exp_id}/results").json()
    assert orig_res["result"]["metrics"]["scaled_sum"] == 10.0  # immutable!

    rerun_res = client.get(f"/experiments/{rerun_exp['id']}/results").json()
    assert rerun_res["result"]["metrics"]["scaled_sum"] == 25.0
    cmp = rerun_res["comparison"]
    assert cmp["param_diffs"] == [{"param": "multiplier", "original": 2, "rerun": 5}]
    delta_entry = next(m for m in cmp["metric_diffs"] if m["metric"] == "scaled_sum")
    assert delta_entry["delta"] == 15.0
    assert delta_entry["pct_change"] == 150.0


def test_cancellation_and_timeout(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    wid, _, _, _ = _workspace_with_sources(client)

    # 1) Live cancellation
    slow = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Long Sleep",
            "files": {"main.py": "import time\nprint('started', flush=True)\ntime.sleep(30)\n"},
        },
    ).json()
    started = client.post(f"/experiments/{slow['id']}/run", json={"sync": False})
    assert started.status_code == 200

    # Wait briefly until subprocess is running
    for _ in range(30):
        st = client.get(f"/experiments/{slow['id']}").json()["status"]
        if st == "running":
            break
        time.sleep(0.05)

    cancelled = client.post(f"/experiments/{slow['id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    # 2) Timeout enforcement
    timeout_exp = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Timeout Test",
            "files": {"main.py": "import time\ntime.sleep(10)\n"},
            "env_config": {"timeout_s": 0.6, "cpu_seconds": 5},
        },
    ).json()
    timed = client.post(f"/experiments/{timeout_exp['id']}/run", json={"sync": True})
    assert timed.status_code == 200
    assert timed.json()["status"] == "timed_out"
    assert timed.json()["error_report"]["category"] == "timeout"


def test_safety_approval_gate_and_shell_block(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    wid, _, _, _ = _workspace_with_sources(client)

    # Shell injection is blocked outright
    blocked = client.post(
        "/experiments",
        json={"workspace_id": wid, "title": "Bad Cmd", "entry_command": "python main.py && rm -rf /"},
    ).json()
    res_block = client.post(f"/experiments/{blocked['id']}/run", json={"sync": True})
    assert res_block.status_code == 400

    # Network import without approval pauses in awaiting_approval
    net_exp = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Needs Approval",
            "files": {"main.py": "import urllib.request\nprint('ok')\n"},
        },
    ).json()
    pending = client.post(f"/experiments/{net_exp['id']}/run", json={"sync": True})
    assert pending.status_code == 200
    assert pending.json()["status"] == "awaiting_approval"
    assert pending.json()["approval_required"] is True

    # Approving explicitly lets it run safely (still with network isolated unless allow_network=True)
    approved = client.post(f"/experiments/{net_exp['id']}/run", json={"approved": True, "sync": True})
    assert approved.status_code == 200
    assert approved.json()["status"] == "succeeded"
    assert approved.json()["approved_by"] == "researcher"

