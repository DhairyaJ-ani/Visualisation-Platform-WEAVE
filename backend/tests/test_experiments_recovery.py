import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.database import init_db, session
from app.experiments import ensure_experiment_tables, interface, reset_migration_cache, router as experiments_router
from app.main import app as core_app


def _make_client(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'rec.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("AI_ENABLED", "false")
    monkeypatch.setenv("WEAVE_EXPERIMENTS_DIR", str(tmp_path / "exp_data"))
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


def test_failed_run_diagnostics_and_recovery_flow(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    wid = client.post("/workspaces", json={"name": "Debug Desk"}).json()["id"]

    # 1) Missing input file -> auto-suggested path fix -> safe recovery -> graph links error -> fix
    exp = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Missing Dataset Path",
            "dataset_refs": [{"name": "iris.csv", "inline_content": "a,b\n1,2\n"}],
            "files": {
                "main.py": (
                    "import json, os\n"
                    "p = json.load(open(os.environ['WEAVE_PARAMS_PATH']))['dataset_path']\n"
                    "text = open(p).read()\n"
                    "open('metrics.json', 'w').write(json.dumps({'chars': len(text)}))\n"
                )
            },
            "params": {"dataset_path": "iris.csv"},  # wrong: staged at data/iris.csv
        },
    ).json()

    failed = client.post(f"/experiments/{exp['id']}/run", json={"sync": True}).json()
    assert failed["status"] == "failed"
    assert failed["error_report"]["category"] == "missing_input_file"

    debug = client.get(f"/experiments/{exp['id']}/debug").json()
    assert debug["error_report"]["missing_file"] == "iris.csv"
    assert len(debug["fixes"]) == 1
    assert debug["fixes"][0]["proposed_patch"]["params"]["dataset_path"] == "data/iris.csv"

    recovered = client.post(
        f"/experiments/{exp['id']}/recover",
        json={"fix_id": debug["fixes"][0]["id"], "sync": True},
    )
    assert recovered.status_code == 200
    assert recovered.json()["fix"]["applied"] is True
    assert recovered.json()["run"]["status"] == "succeeded"

    res = client.get(f"/experiments/{exp['id']}/results").json()
    assert res["result"]["metrics"]["chars"] > 0

    ws_detail = client.get(f"/workspaces/{wid}").json()
    kinds = {n["kind"] for n in ws_detail["nodes"]}
    assert {"experiment", "error", "fix", "result"}.issubset(kinds)


def test_missing_dependency_and_runtime_exception_classification(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    wid = client.post("/workspaces", json={"name": "Errors Desk"}).json()["id"]

    # Missing dependency proposes package addition AND requires explicit approval
    dep_exp = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Missing Dep",
            "files": {"main.py": "import totally_fake_pkg_12345\n"},
        },
    ).json()
    dep_run = client.post(f"/experiments/{dep_exp['id']}/run", json={"sync": True}).json()
    assert dep_run["status"] == "failed"
    assert dep_run["error_report"]["category"] == "missing_dependency"
    assert dep_run["error_report"]["missing_package"] == "totally_fake_pkg_12345"
    fix_id = dep_run["fixes"][0]["id"]
    assert dep_run["fixes"][0]["requires_approval"] is True

    # Cannot apply dependency fix silently without approved=True
    denied = client.post(f"/experiments/{dep_exp['id']}/recover", json={"fix_id": fix_id, "approved": False})
    assert denied.status_code == 409

    # Runtime exception (ZeroDivisionError) + explicit manual code patch recovery
    rt_exp = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Div Zero",
            "files": {"main.py": "import json\nx = 10 / 0\nopen('metrics.json', 'w').write(json.dumps({'x': x}))\n"},
        },
    ).json()
    rt_run = client.post(f"/experiments/{rt_exp['id']}/run", json={"sync": True}).json()
    assert rt_run["status"] == "failed"
    assert rt_run["error_report"]["category"] == "runtime_exception"
    assert rt_run["error_report"]["exception_type"] == "ZeroDivisionError"
    assert rt_run["error_report"]["line_number"] == 2

    # Recover with explicit approved code fix
    fixed = client.post(
        f"/experiments/{rt_exp['id']}/recover",
        json={
            "patch": {"files": {"main.py": "import json\nx = 10 / 2\nopen('metrics.json', 'w').write(json.dumps({'x': x}))\n"}},
            "approved": True,
            "sync": True,
        },
    )
    assert fixed.status_code == 200
    assert fixed.json()["run"]["status"] == "succeeded"


def test_wrong_entry_script_and_person2_service_interface(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    wid = client.post("/workspaces", json={"name": "Agent Interface Desk"}).json()["id"]

    # Wrong entry_command detected as incorrect_configuration with safe fix
    exp = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Wrong Entry",
            "files": {"train.py": "import json\nopen('metrics.json','w').write(json.dumps({'acc': 0.9}))\n"},
            "entry_command": "python typo.py",
        },
    ).json()
    run = client.post(f"/experiments/{exp['id']}/run", json={"sync": True}).json()
    assert run["status"] == "failed"
    assert run["error_report"]["category"] == "incorrect_configuration"
    assert run["fixes"][0]["proposed_patch"]["entry_command"] == "python train.py"

    # Exercise Person 2's Python service interface directly
    import asyncio

    db = session()
    try:
        created = interface.create_experiment(
            db,
            {
                "workspace_id": wid,
                "title": "Interface Exp",
                "files": {"main.py": "import json, os\np=json.load(open(os.environ['WEAVE_PARAMS_PATH']))\nopen('metrics.json','w').write(json.dumps({'score': p['k']*2}))\n"},
                "params": {"k": 3},
            },
        )
        r1 = asyncio.run(interface.run_experiment(db, created["id"], sync=True))
        assert r1["status"] == "succeeded"
        res1 = interface.get_results(db, created["id"])
        assert res1["result"]["metrics"]["score"] == 6

        what_if = asyncio.run(interface.rerun_what_if(db, created["id"], params={"k": 10}, auto_run=True, sync=True))
        cmp = interface.compare_experiment(db, what_if["id"])
        assert cmp is not None
        assert cmp["metric_diffs"][0]["delta"] == 14
    finally:
        db.close()


def test_syntax_invalid_params_repo_source_and_bwrap_network_isolation(tmp_path, monkeypatch):
    client = _make_client(tmp_path, monkeypatch)
    wid = client.post("/workspaces", json={"name": "Edge Cases"}).json()["id"]

    # SyntaxError classification
    syn = client.post(
        "/experiments",
        json={"workspace_id": wid, "title": "Bad Syntax", "files": {"main.py": "def broken(:\n    pass\n"}},
    ).json()
    syn_run = client.post(f"/experiments/{syn['id']}/run", json={"sync": True}).json()
    assert syn_run["status"] == "failed"
    assert syn_run["error_report"]["category"] == "syntax_error"

    # Invalid parameters (KeyError on .weave_params.json) -> proposes param fix
    kp = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Missing Param Key",
            "files": {
                "main.py": "import json, os\np = json.load(open(os.environ['WEAVE_PARAMS_PATH']))\nprint(p['epochs'])\n"
            },
            "params": {},
        },
    ).json()
    kp_run = client.post(f"/experiments/{kp['id']}/run", json={"sync": True}).json()
    assert kp_run["status"] == "failed"
    assert kp_run["error_report"]["category"] == "invalid_parameters"
    assert kp_run["fixes"][0]["proposed_patch"]["params"]["epochs"] == ""

    # Repository source auto-populates repo_url and requires approval before cloning
    gh_node = client.post(
        f"/workspaces/{wid}/nodes",
        json={"title": "Repo", "url": "https://github.com/example/sample-repo"},
    ).json()
    repo_exp = client.post(
        "/experiments",
        json={"workspace_id": wid, "source_type": "repository", "source_node_ids": [gh_node["id"]]},
    ).json()
    assert repo_exp["env_config"]["repo_url"] == "https://github.com/example/sample-repo"
    awaiting = client.post(f"/experiments/{repo_exp['id']}/run", json={"sync": False}).json()
    assert awaiting["status"] == "awaiting_approval"

    # Sandbox filesystem + network isolation check inside bwrap
    host_secret = tmp_path / "host_secret.txt"
    host_secret.write_text("top-secret", encoding="utf-8")
    iso_exp = client.post(
        "/experiments",
        json={
            "workspace_id": wid,
            "title": "Sandbox Probe",
            "files": {
                "main.py": (
                    "import json, os, socket\n"
                    f"can_read_host = os.path.exists({str(host_secret)!r})\n"
                    "net_blocked = False\n"
                    "try:\n"
                    "    s = socket.socket()\n"
                    "    s.settimeout(0.5)\n"
                    "    s.connect(('1.1.1.1', 80))\n"
                    "except OSError:\n"
                    "    net_blocked = True\n"
                    "open('metrics.json', 'w').write(json.dumps({'host_visible': can_read_host, 'net_blocked': net_blocked}))\n"
                )
            },
        },
    ).json()
    iso_run = client.post(f"/experiments/{iso_exp['id']}/run", json={"approved": True, "sync": True}).json()
    assert iso_run["status"] == "succeeded"
    res = client.get(f"/experiments/{iso_exp['id']}/results").json()
    assert res["result"]["metrics"]["host_visible"] is False
    assert res["result"]["metrics"]["net_blocked"] is True
