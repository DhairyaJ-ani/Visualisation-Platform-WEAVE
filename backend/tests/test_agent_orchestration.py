"""Tests for the AI Agent Orchestration System, Research Memory, and Experiment Engine integration."""

from fastapi.testclient import TestClient

from app.ai.orchestration.experiment_bridge import set_experiment_gateway
from app.ai.orchestration.migrate import ensure_agent_tables, reset_agent_migration_cache
from app.ai.providers.registry import reset_singletons
from app.database import init_db
from app.main import app


def _client(tmp_path, monkeypatch, *, ai=True):
    url = f"sqlite:///{(tmp_path / 'orch.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("AI_ENABLED", "true" if ai else "false")
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("EMBED_PROVIDER", "hash")
    monkeypatch.setenv("VECTOR_BACKEND", "memory")
    monkeypatch.setenv("AUTO_ORGANIZE", "false")
    monkeypatch.setenv("AUTO_BACKGROUNDS", "false")
    monkeypatch.setenv("AI_RATE_LIMIT", "10000")
    reset_singletons()
    reset_agent_migration_cache()
    init_db(url)
    ensure_agent_tables()
    client = TestClient(app)
    client.__enter__()
    return client


def _seed_workspace(client: TestClient) -> str:
    ws = client.post("/workspaces", json={"name": "ML Research", "description": "Scaling laws"}).json()["id"]
    res = client.post(
        f"/workspaces/{ws}/nodes/bulk",
        json={
            "pages": [
                {
                    "title": "Linear Scaling Paper",
                    "url": "https://arxiv.org/abs/2401.00001",
                    "category": "paper",
                    "content_text": "We study linear scaling laws using a tabular CSV benchmark dataset.",
                    "notes": "Compare iterations and scale factor on sample.csv",
                },
                {
                    "title": "Benchmark Dataset",
                    "url": "https://example.org/data/sample.csv",
                    "category": "reference",
                    "content_text": "CSV dataset with numeric columns for scaling experiments.",
                    "tags": ["dataset", "csv"],
                },
            ]
        },
    )
    assert res.status_code == 201
    return ws


class MockExperimentGateway:
    def __init__(self, *, succeed: bool = True):
        self.succeed = succeed
        self.created_payloads = []
        self.run_calls = []
        self.cancelled = []

    def create_experiment(self, db, payload):
        self.created_payloads.append(payload)
        return {"id": "exp_mock_1", **payload}

    def get_experiment(self, db, experiment_id):
        return {"id": experiment_id, "status": "succeeded" if self.succeed else "failed"}

    async def run_experiment(self, db, experiment_id, *, approved=False, approved_by="agent_orchestrator", params_override=None, sync=False):
        self.run_calls.append({"experiment_id": experiment_id, "approved": approved, "approved_by": approved_by, "params_override": params_override})
        if self.succeed:
            return {
                "id": "run_mock_1",
                "experiment_id": experiment_id,
                "status": "succeeded",
                "command": "python main.py",
                "params": params_override or {"iterations": 5},
            }
        return {
            "id": "run_mock_fail",
            "experiment_id": experiment_id,
            "status": "failed",
            "command": "python main.py",
            "params": {},
            "error_report": {"category": "invalid_parameters", "summary": "Missing required param 'epochs'"},
            "fixes": [{"description": "Add epochs=10 to params", "proposed_patch": {"params": {"epochs": 10}}}],
        }

    async def cancel_experiment(self, db, experiment_id, run_id=None):
        self.cancelled.append(experiment_id)
        return {"status": "cancelled"}

    def get_logs(self, db, experiment_id, *, run_id=None):
        return {"stdout": "ok\n", "stderr": ""}

    def get_debug_context(self, db, experiment_id, *, run_id=None):
        return {"error_report": None if self.succeed else {"category": "invalid_parameters", "summary": "Missing required param 'epochs'"}}

    def get_results(self, db, experiment_id, *, run_id=None):
        return {"result": {"metrics": {"mean_value": 3.0, "iterations": 5}}} if self.succeed else {"result": {}}


def test_list_agents_and_task_creation_and_restart_persistence(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = _seed_workspace(client)

    agents_res = client.get("/api/agents")
    assert agents_res.status_code == 200
    names = {a["name"] for a in agents_res.json()["agents"]}
    assert {"page_understanding", "graph_organization", "research_assistant", "report", "dataset_analysis", "experiment_planning", "results_analysis"} <= names

    created = client.post(
        "/api/agents/tasks",
        json={"workspace_id": ws, "request": "What does the paper say about scaling?", "auto_start": True},
    )
    assert created.status_code == 201
    task = created.json()
    assert task["status"] == "completed"
    assert "research_assistant" in task["assigned_agents"]
    assert task["result"]["answer"]

    # Simulate application restart by re-initializing DB & TestClient against the same SQLite file
    url = f"sqlite:///{(tmp_path / 'orch.db').as_posix()}"
    reset_agent_migration_cache()
    init_db(url)
    ensure_agent_tables()
    client2 = TestClient(app)
    client2.__enter__()
    fetched = client2.get(f"/api/agents/tasks/{task['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == task["id"]
    assert fetched.json()["status"] == "completed"


def test_pause_resume_cancel_and_redirect_lifecycle(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = _seed_workspace(client)

    # Create without auto_start so we can test pause -> resume -> redirect
    created = client.post(
        "/api/agents/tasks",
        json={"workspace_id": ws, "request": "Analyze the dataset and run an experiment", "auto_start": False},
    ).json()
    tid = created["id"]
    assert created["status"] == "assigned"

    paused = client.post(f"/api/agents/tasks/{tid}/pause")
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"

    resumed = client.post(f"/api/agents/tasks/{tid}/resume", json={"instructions": "Focus on sample.csv"})
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "awaiting_approval"
    assert resumed.json()["instructions"] == "Focus on sample.csv"

    # Redirect with new instructions
    redirected = client.post(
        f"/api/agents/tasks/{tid}/redirect",
        json={"instructions": "Answer questions about the dataset instead", "resume": False},
    )
    assert redirected.status_code == 200
    assert redirected.json()["status"] == "assigned"
    assert redirected.json()["instructions"] == "Answer questions about the dataset instead"

    # Cancel task
    cancelled = client.post(f"/api/agents/tasks/{tid}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"

    activity = client.get("/api/agents/activity", params={"task_id": tid}).json()
    event_types = {e["event_type"] for e in activity}
    assert {"task_created", "task_paused", "task_resumed", "approval_requested", "task_redirected", "task_cancelled"} <= event_types


def test_approval_with_mocked_experiment_engine_and_memory_verification(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = _seed_workspace(client)
    mock_gw = MockExperimentGateway(succeed=True)
    set_experiment_gateway(mock_gw)
    try:
        task = client.post(
            "/api/agents/tasks",
            json={"workspace_id": ws, "request": "Reproduce the scaling experiment from the paper"},
        ).json()
        assert task["status"] == "awaiting_approval"
        assert task["pending_approval"]["action"] == "run_experiment"
        assert mock_gw.run_calls == []  # Never runs silently before approval!

        approved = client.post(
            f"/api/agents/tasks/{task['id']}/approve",
            json={"approved_by": "dr_ada", "notes": "Looks good, run with 5 iterations", "params_override": {"iterations": 5}},
        )
        assert approved.status_code == 200
        done = approved.json()
        assert done["status"] == "completed"
        assert done["experiment_id"] == "exp_mock_1"
        assert len(mock_gw.run_calls) == 1
        assert mock_gw.run_calls[0]["approved"] is True
        assert mock_gw.run_calls[0]["approved_by"] == "dr_ada"

        # Check verified memory was stored and is searchable
        mem = client.get("/api/research-memory", params={"workspace_id": ws, "q": "experiment"}).json()
        assert any(m["verification_status"] == "verified" and m["memory_type"] == "task_outcome" for m in mem)
        assert any(m["verification_status"] == "verified" and m["memory_type"] == "experiment_config" for m in mem)
        all_mem = client.get("/api/research-memory", params={"workspace_id": ws}).json()
        assert any(m["memory_type"] == "researcher_feedback" and "5 iterations" in m["content"] for m in all_mem)

        # Check performance metrics updated
        agents = {a["name"]: a["performance"] for a in client.get("/api/agents").json()["agents"]}
        assert agents["experiment_planning"]["approvals_count"] >= 1
        assert agents["results_analysis"]["tasks_completed"] >= 1
        assert agents["results_analysis"]["successful_outcomes"] >= 1
    finally:
        set_experiment_gateway(None)


def test_rejection_and_failed_experiment_memory(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = _seed_workspace(client)

    # 1. Test rejection
    t1 = client.post(
        "/api/agents/tasks",
        json={"workspace_id": ws, "request": "Run an experiment on scaling"},
    ).json()
    assert t1["status"] == "awaiting_approval"
    rej = client.post(f"/api/agents/tasks/{t1['id']}/reject", json={"rejected_by": "dr_ada", "reason": "Wrong dataset"})
    assert rej.status_code == 200
    assert rej.json()["status"] == "cancelled"

    agents = {a["name"]: a["performance"] for a in client.get("/api/agents").json()["agents"]}
    assert agents["experiment_planning"]["rejections_count"] >= 1

    # 2. Test failed experiment records verified error + ai_suggestion fix (never marked verified!)
    set_experiment_gateway(MockExperimentGateway(succeed=False))
    try:
        t2 = client.post(
            "/api/agents/tasks",
            json={"workspace_id": ws, "request": "Run another scaling experiment"},
        ).json()
        app_res = client.post(f"/api/agents/tasks/{t2['id']}/approve", json={"approved_by": "dr_ada"})
        assert app_res.status_code == 200
        assert app_res.json()["status"] == "failed"

        fixes = client.get("/api/research-memory", params={"workspace_id": ws, "memory_type": "fix"}).json()
        assert fixes
        assert all(f["verification_status"] == "ai_suggestion" for f in fixes)
        assert all(f["verified"] is False for f in fixes)

        errors = client.get("/api/research-memory", params={"workspace_id": ws, "memory_type": "error"}).json()
        assert errors and errors[0]["verification_status"] == "verified"
    finally:
        set_experiment_gateway(None)


def test_langgraph_report_rag_and_acceptance_reasoning(tmp_path, monkeypatch):
    monkeypatch.setenv("WEAVE_WEB_CRAWL", "false")
    client = _client(tmp_path, monkeypatch)
    ws = _seed_workspace(client)

    res = client.post(
        "/api/agents/tasks",
        json={"workspace_id": ws, "goal": "Make a report on scaling laws"},
    )
    assert res.status_code == 201
    task = res.json()
    assert task["status"] == "completed"
    assert task["assigned_agents"] == ["page_understanding", "research_assistant", "report"]
    assert "## Executive Summary" in task["result"]["report"]
    assert len(task["result"]["rag_queries"]) >= 2
    assert task["result"]["acceptance"]["passed"] is True
    assert task["result"]["acceptance"]["confidence"] >= 0.6

    events = client.get("/api/agents/activity", params={"task_id": task["id"]}).json()
    event_types = {e["event_type"] for e in events}
    assert {"rag_and_crawl", "acceptance_tested", "task_completed"} <= event_types

    # Verify OllamaEmbeddingClient gracefully falls back when Ollama server is unreachable
    import asyncio
    from app.ai.providers.ollama_llm import OllamaEmbeddingClient
    from app.settings import Settings

    emb_client = OllamaEmbeddingClient(Settings(embed_provider="ollama", embed_model="bge-m3:latest", llm_base_url="http://127.0.0.1:59999"))
    vecs = asyncio.run(emb_client.embed(["scaling laws"]))
    assert len(vecs) == 1 and len(vecs[0]) > 0
