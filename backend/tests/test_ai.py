from fastapi.testclient import TestClient

from app.ai.providers.registry import reset_singletons, set_llm_override
from app.database import init_db
from app.main import app


def _client(tmp_path, monkeypatch, *, ai: bool):
    url = f"sqlite:///{(tmp_path / 'ai.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("EMBED_PROVIDER", "hash")
    monkeypatch.setenv("VECTOR_BACKEND", "memory")
    monkeypatch.setenv("AI_RETRY_BASE_S", "0")
    monkeypatch.setenv("AUTO_ORGANIZE", "false")
    monkeypatch.setenv("AUTO_BACKGROUNDS", "false")
    monkeypatch.setenv("AI_RATE_LIMIT", "10000")
    monkeypatch.setenv("SIM_THRESHOLD", "0.55")
    if ai:
        monkeypatch.setenv("AI_ENABLED", "true")
    else:
        monkeypatch.setenv("AI_ENABLED", "false")
    reset_singletons()
    init_db(url)
    client = TestClient(app)
    client.__enter__()
    return client


def _page(client, workspace_id, title, text):
    created = client.post(
        f"/workspaces/{workspace_id}/nodes",
        json={"title": title, "url": f"https://example.com/{title}", "notes": "user note stays"},
    )
    assert created.status_code == 201
    node_id = created.json()["id"]
    posted = client.post(f"/nodes/{node_id}/content", json={"text": text, "title": title})
    assert posted.status_code == 200
    return node_id


def test_ai_off_leaves_core_alone(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, ai=False)
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["ai"] is False
    assert client.get("/ai/health").status_code == 404
    created = client.post("/workspaces", json={"name": "Desk"})
    assert created.status_code == 201


def test_ai_indexes_cites_and_does_not_overwrite(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, ai=True)
    assert client.get("/health").json()["ai"] is True
    assert client.get("/ai/health").status_code == 200

    first = client.post("/workspaces", json={"name": "Kelp"})
    second = client.post("/workspaces", json={"name": "Other"})
    assert first.status_code == 201 and second.status_code == 201
    kelp = first.json()["id"]
    other = second.json()["id"]

    shared = "zephyrkelp forest canopy urchin grazing kelp blades"
    left = _page(client, kelp, "Canopy", shared)
    right = _page(client, kelp, "Blades", shared)
    _page(client, other, "Other desk", shared)

    chat = client.post(f"/ai/workspaces/{kelp}/chat", json={"message": "what does zephyrkelp feed"})
    assert chat.status_code == 200
    assert "zephyrkelp" in chat.text
    assert "[1]" in chat.text

    leaked = client.post(f"/ai/workspaces/{other}/chat", json={"message": "quartz cathedral marble"})
    assert leaked.status_code == 200
    assert "Not " in leaked.text
    assert "workspace." in leaked.text

    solo = _page(client, kelp, "Solo", "quartz cathedral marble sculpture")
    user_edge = client.post(
        f"/workspaces/{kelp}/edges",
        json={"source_id": left, "target_id": solo, "relation": "supports", "label": "mine"},
    )
    assert user_edge.status_code == 201
    edge_id = user_edge.json()["id"]

    analyzed = client.post(f"/ai/workspaces/{kelp}/analyze")
    assert analyzed.status_code == 200
    kept = client.get(f"/workspaces/{kelp}").json()
    stored = next(edge for edge in kept["edges"] if edge["id"] == edge_id)
    assert stored["origin"] == "user"
    assert stored["status"] == "active"
    assert stored["relation"] == "supports"
    for node in kept["nodes"]:
        assert node["notes"] == "user note stays"
        assert node["group_id"] is None

    suggestions = client.get(f"/ai/workspaces/{kelp}/suggestions").json()
    assert suggestions["edges"]
    assert all(edge["origin"] == "ai" and edge["status"] == "suggested" for edge in suggestions["edges"])
    assert not any({edge["source_id"], edge["target_id"]} == {left, solo} for edge in suggestions["edges"])

    generated = client.post(f"/ai/nodes/{left}/notes/generate")
    assert generated.status_code == 200
    assert generated.json()["origin"] == "ai"
    again = client.get(f"/workspaces/{kelp}").json()
    page = next(node for node in again["nodes"] if node["id"] == left)
    assert page["notes"] == "user note stays"

    if suggestions["edges"]:
        dismissed = client.post(f"/ai/suggestions/{suggestions['edges'][0]['id']}/dismiss")
        assert dismissed.status_code == 200
        remaining = client.get(f"/ai/workspaces/{kelp}/suggestions").json()
        assert suggestions["edges"][0]["id"] not in {edge["id"] for edge in remaining["edges"]}
    if suggestions["groups"]:
        accepted = client.post(f"/ai/suggestions/{suggestions['groups'][0]['id']}/accept")
        assert accepted.status_code == 200
        detail = client.get(f"/workspaces/{kelp}").json()
        group = next(item for item in detail["groups"] if item["id"] == suggestions["groups"][0]["id"])
        assert group["status"] == "active"


def test_ai_timeout_returns_503_and_core_stays_up(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch, ai=True)
    monkeypatch.setenv("AI_FALLBACK", "false")

    class Down:
        async def complete(self, *_args, **_kwargs):
            raise TimeoutError("down")

        def stream(self, *_args, **_kwargs):
            raise TimeoutError("down")

    set_llm_override(Down())
    try:
        created = client.post("/workspaces", json={"name": "Still here"})
        assert created.status_code == 201
        workspace_id = created.json()["id"]
        chat = client.post(f"/ai/workspaces/{workspace_id}/chat", json={"message": "hello"})
        assert chat.status_code == 503
        assert chat.json()["error"] == "ai_unavailable"
        assert client.get("/workspaces").status_code == 200
        assert client.get(f"/workspaces/{workspace_id}/export/json").status_code == 200
    finally:
        set_llm_override(None)
