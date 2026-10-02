from fastapi.testclient import TestClient

from app.ai.providers.registry import reset_singletons, set_llm_override
from app.database import init_db
from app.main import app

RAG = (
    "Retrieval augmented generation combines a retriever with a language model. "
    "A retriever fetches relevant passages from a knowledge base before the model answers. "
    "The retriever embeds the query, runs similarity search over stored embeddings, and passes retrieved passages to the language model."
)
VEC = (
    "Vector databases store embeddings and support similarity search. "
    "Embeddings let retrieval systems find passages similar to a query. "
    "A retriever embeds the query and the vector database runs similarity search over stored embeddings to return passages for the language model."
)
LANG = "LangGraph builds stateful agent workflows as graphs of nodes and edges for language models."


def _client(tmp_path, monkeypatch, *, ai=True):
    url = f"sqlite:///{(tmp_path / 'a.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("AI_ENABLED", "true" if ai else "false")
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("EMBED_PROVIDER", "hash")
    monkeypatch.setenv("VECTOR_BACKEND", "memory")
    monkeypatch.setenv("AI_RETRY_BASE_S", "0")
    monkeypatch.setenv("AUTO_ORGANIZE", "false")
    monkeypatch.setenv("AUTO_BACKGROUNDS", "false")
    monkeypatch.setenv("AI_RATE_LIMIT", "10000")
    reset_singletons()
    init_db(url)
    client = TestClient(app)
    client.__enter__()
    return client


def _pages(client, ws):
    body = {
        "pages": [
            {"title": "Introduction to RAG", "url": "https://example.com/rag", "content_text": RAG, "tab_id": 11, "source": "extension"},
            {"title": "Vector Databases", "url": "https://www.example.com/vec/", "content_text": VEC, "description": "about vectors"},
            {"title": "LangGraph Documentation", "url": "https://docs.example.com/langgraph", "content_text": LANG},
        ]
    }
    res = client.post(f"/workspaces/{ws}/nodes/bulk", json=body)
    assert res.status_code == 201
    return res.json()


def test_collect_dedupes_by_url_and_keeps_user_edits(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = client.post("/workspaces", json={"name": "AI"}).json()["id"]
    first = _pages(client, ws)
    assert [n["existing"] for n in first] == [False, False, False]
    assert first[1]["preview"] == "about vectors"
    rag = first[0]["id"]
    client.patch(f"/nodes/{rag}", json={"notes": "mine", "tags": ["rag"], "x": 500, "y": 40})
    again = client.post(
        f"/workspaces/{ws}/nodes/bulk",
        json={"pages": [{"title": "Other title", "url": "https://example.com/rag#section", "selected_text": "a quote"}]},
    ).json()
    assert again[0]["existing"] is True and again[0]["id"] == rag
    detail = client.get(f"/workspaces/{ws}").json()
    assert len(detail["nodes"]) == 3
    node = next(n for n in detail["nodes"] if n["id"] == rag)
    assert node["notes"] == "mine" and node["quotes"][0]["text"] == "a quote"
    assert node["quotes"][0]["link"].endswith("#:~:text=a%20quote")
    assert node["tags"] == ["rag"] and node["x"] == 500
    types = [e["type"] for e in detail["events"]]
    assert "page_added" in types and "page_updated" in types
    added = next(e for e in detail["events"] if e["type"] == "page_added" and e["payload"].get("tab_id") == 11)
    assert added["payload"]["captured_at"]
    # manual duplicate through the graph UI still works
    assert client.post(f"/nodes/{rag}/duplicate").status_code == 201
    assert len(client.get(f"/workspaces/{ws}").json()["nodes"]) == 4


def test_workspaces_stay_separate_and_search_reads_content(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    a = client.post("/workspaces", json={"name": "A"}).json()["id"]
    b = client.post("/workspaces", json={"name": "B"}).json()["id"]
    _pages(client, a)
    _pages(client, b)
    assert len(client.get(f"/workspaces/{a}").json()["nodes"]) == 3
    hits = client.get("/search", params={"q": "similarity search"}).json()
    assert hits and all(h["kind"] == "node" for h in hits)
    assert {h["workspace_id"] for h in hits} == {a, b}
    assert "page content" in hits[0]["subtitle"]


def test_orchestrator_assistant_organize_notes_report(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = client.post("/workspaces", json={"name": "AI", "description": "Understand RAG"}).json()["id"]
    pages = _pages(client, ws)

    asked = client.post(f"/ai/workspaces/{ws}/agent", json={"message": "Which sources discuss vector databases?"})
    assert asked.status_code == 200
    data = asked.json()
    assert data["plan"]["steps"][0]["agent"] == "research_assistant"
    assert data["citations"] and "[1]" in data["answer"]
    assert {"get_nodes", "get_edges", "get_notes", "search_research"} <= set(data["tools"])

    before = client.get(f"/workspaces/{ws}").json()
    org = client.post(f"/ai/workspaces/{ws}/agent", json={"message": "Organize these pages and find related sources."}).json()
    assert [s["agent"] for s in org["plan"]["steps"]] == ["page_understanding", "graph_organization"]
    assert org["analyses"] and org["analyses"][0]["keywords"]
    after = client.get(f"/workspaces/{ws}").json()
    assert [e for e in after["edges"] if e["origin"] == "user"] == before["edges"]  # suggestions never replace the user graph
    sug = client.get(f"/ai/workspaces/{ws}/suggestions").json()
    assert sug["edges"], "expected suggested edges"
    first = sug["edges"][0]
    assert first["origin"] == "ai" and first["status"] == "suggested" and first["source_title"]
    assert client.post(f"/ai/suggestions/{first['id']}/accept").status_code == 200
    final = client.get(f"/workspaces/{ws}").json()
    assert any(e["id"] == first["id"] and e["status"] == "active" for e in final["edges"])

    analysis = client.post(f"/ai/nodes/{pages[0]['id']}/analyze").json()
    assert analysis["page_type"] and analysis["summary"]
    assert next(n for n in client.get(f"/workspaces/{ws}").json()["nodes"] if n["id"] == pages[0]["id"])["analysis"]["origin"] == "ai"

    note = client.post(f"/ai/nodes/{pages[0]['id']}/notes/generate").json()
    edited = client.patch(f"/ai/notes/{note['id']}", json={"content": "My edited note"}).json()
    assert edited["content"] == "My edited note"
    saved = client.post(f"/ai/notes/{note['id']}/accept").json()
    assert "My edited note" in saved["notes"]
    wnote = client.post(f"/ai/workspaces/{ws}/notes/generate", json={}).json()
    assert wnote["node_id"] is None and wnote["content"]

    summ = client.post(f"/ai/workspaces/{ws}/agent", json={"message": "Summarize everything I have researched."}).json()
    assert [s["agent"] for s in summ["plan"]["steps"]] == ["research_assistant", "report"]
    for heading in ("Research Objective", "Executive Summary", "Major Topics", "Key Findings", "Source Relationships", "Open Questions", "Conclusion", "References"):
        assert f"## {heading}" in summ["report"]
    assert "example.com" in summ["report"]


def test_ai_down_keeps_core_working(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = client.post("/workspaces", json={"name": "AI"}).json()["id"]
    _pages(client, ws)

    class Down:
        async def complete(self, *a, **k):
            raise TimeoutError

        def stream(self, *a, **k):
            raise TimeoutError

    set_llm_override(Down())
    monkeypatch.setenv("AI_FALLBACK", "false")
    try:
        res = client.post(f"/ai/workspaces/{ws}/agent", json={"message": "Summarize everything"})
        assert res.status_code == 503
        assert "still fully available" in res.json()["message"]
        assert len(client.get(f"/workspaces/{ws}").json()["nodes"]) == 3
        assert client.get("/search", params={"q": "vector"}).json()
        assert client.get(f"/workspaces/{ws}/export/json").status_code == 200
        assert client.get(f"/workspaces/{ws}/export/md").status_code == 200
        added = client.post(f"/workspaces/{ws}/nodes", json={"title": "New", "url": "https://new.example.org"})
        assert added.status_code == 201
    finally:
        set_llm_override(None)


def test_auto_organize_groups_disjoint_pages_without_touching_user_data(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    monkeypatch.setenv("AUTO_ORGANIZE", "true")
    ws = client.post("/workspaces", json={"name": "Auto"}).json()["id"]
    mine = client.post(f"/workspaces/{ws}/nodes", json={"title": "Mine", "url": "https://mine.example.net/a", "notes": "keep"}).json()
    g = client.post(f"/workspaces/{ws}/groups", json={"name": "Mine", "node_ids": [mine["id"]]}).json()
    pages = [
        {"title": f"Doc {i}", "url": f"https://docs.site{i}.org/guide", "content_text": f"Unrelated topic number {i} zebra{i} quartz{i} "} for i in range(3)
    ] + [{"title": "Paper A", "url": "https://arxiv.org/abs/1", "content_text": "arxiv paper abstract"}]
    assert client.post(f"/workspaces/{ws}/nodes/bulk", json={"pages": pages}).status_code == 201
    detail = client.get(f"/workspaces/{ws}").json()
    node = next(n for n in detail["nodes"] if n["id"] == mine["id"])
    assert node["group_id"] == g["id"] and node["notes"] == "keep"
    assert all(e["origin"] != "user" for e in detail["edges"])  # connections stay suggestions
    auto = [x for x in detail["groups"] if x["origin"] == "ai" and x["status"] == "active"]
    assert auto, "disjoint pages should be categorised into groups"
    for x in auto:
        assert len(x["member_ids"]) >= 2


def test_same_source_different_urls_is_one_node_and_enrich_never_blocks(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = client.post("/workspaces", json={"name": "Smart"}).json()["id"]
    urls = ["https://arxiv.org/abs/1706.03762", "https://arxiv.org/pdf/1706.03762v7.pdf", "https://youtu.be/dQw4w9WgXcQ?t=5",
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://github.com/pallets/flask", "https://github.com/pallets/flask/issues/1"]
    for u in urls:
        assert client.post(f"/workspaces/{ws}/nodes", json={"title": u, "url": u}).status_code in (200, 201)
    nodes = client.get(f"/workspaces/{ws}").json()["nodes"]
    assert sorted(n["kind"] for n in nodes) == ["arxiv", "github", "youtube"]


def test_off_topic_page_is_not_linked_and_can_be_kept_or_moved(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = client.post("/workspaces", json={"name": "Best gacha games"}).json()["id"]
    other = client.post("/workspaces", json={"name": "Music"}).json()["id"]
    wuwa = "Wuthering Waves gacha game. Hsin resonator banners pulls pity echoes weapons Wuthering Waves."
    pages = [
        {"title": "Wuthering Waves tier list", "url": "https://a.example/1", "content_text": wuwa},
        {"title": "Wuthering Waves banners", "url": "https://a.example/2", "content_text": wuwa + " banner guide"},
        {"title": "HSIN GUIDE Wuthering Waves", "url": "https://a.example/3", "content_text": wuwa + " Hsin build"},
        {"title": "Rick Astley - Never Gonna Give You Up", "url": "https://youtu.be/dQw4w9WgXcQ", "content_text": "Never gonna give you up. Watch subscribe added official video"},
    ]
    nodes = client.post(f"/workspaces/{ws}/nodes/bulk", json={"pages": pages}).json()
    client.post(f"/ai/workspaces/{ws}/analyze")
    detail = client.get(f"/workspaces/{ws}").json()
    rick = next(n for n in detail["nodes"] if "Rick" in n["title"])
    hsin = next(n for n in detail["nodes"] if "HSIN" in n["title"])
    assert rick["relevance"]["status"] == "off_topic" and hsin["relevance"]["status"] == "relevant"
    assert not any(rick["id"] in (e["source_id"], e["target_id"]) for e in detail["edges"])
    assert rick["group_id"] is None
    assert all(e["label"].startswith("Both about") and e["score"] for e in detail["edges"] if e["origin"] == "ai")
    kept = client.post(f"/nodes/{rick['id']}/keep").json()
    assert kept["relevance"]["status"] == "kept"
    client.post(f"/ai/workspaces/{ws}/analyze")
    assert next(n for n in client.get(f"/workspaces/{ws}").json()["nodes"] if n["id"] == rick["id"])["relevance"]["status"] == "kept"
    moved = client.post(f"/nodes/{rick['id']}/move", json={"workspace_id": other}).json()
    assert moved["workspace_id"] == other
    assert len(client.get(f"/workspaces/{ws}").json()["nodes"]) == 3


def test_group_background_search_and_toggle(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)

    async def fake_find(topic, hints=None):
        return {"url": "https://img.example/x.jpg", "file": "x.jpg", "title": "T", "creator": "C", "license": "CC BY 4.0", "page": "https://p", "source": "Openverse", "query": topic}

    monkeypatch.setattr("app.smart.wallpaper.find_wallpaper", fake_find)
    ws = client.post("/workspaces", json={"name": "W"}).json()["id"]
    n = client.post(f"/workspaces/{ws}/nodes", json={"title": "a", "url": "https://a.example/1"}).json()
    g = client.post(f"/workspaces/{ws}/groups", json={"name": "Wuthering Waves", "node_ids": [n["id"]]}).json()
    assert client.patch(f"/groups/{g['id']}", json={"bg_enabled": True}).status_code == 400  # no image yet
    found = client.post(f"/groups/{g['id']}/background", json={"topic": "wuwa"}).json()
    assert found["background"]["enabled"] and found["background"]["url"] == "/api/wallpapers/x.jpg" and found["background"]["credit"]["license"]
    off = client.patch(f"/groups/{g['id']}", json={"bg_enabled": False}).json()
    assert off["background"]["enabled"] is False and off["background"]["url"]



def test_failing_hosted_model_falls_back_to_offline_answers_and_notes(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = client.post("/workspaces", json={"name": "AI"}).json()["id"]
    pages = _pages(client, ws)

    class Down:
        async def complete(self, *a, **k):
            raise TimeoutError

        def stream(self, *a, **k):
            raise TimeoutError

    set_llm_override(Down())
    try:
        report = client.post(f"/ai/workspaces/{ws}/agent", json={"message": "Generate a report"})
        assert report.status_code == 200 and report.json()["fallback"] is True and "## Executive Summary" in report.json()["report"]
        ask = client.post(f"/ai/workspaces/{ws}/agent", json={"message": "Which sources discuss vector databases?"}).json()
        assert ask["citations"] and ask["fallback"] is True
        note = client.post(f"/ai/nodes/{pages[0]['id']}/notes/generate")
        assert note.status_code == 200 and "Key points" in note.json()["content"] and "retriever" in note.json()["content"].lower()
        empty = client.post(f"/workspaces/{ws}/nodes", json={"title": "Empty", "url": "https://empty.invalid/x"}).json()
        refused = client.post(f"/ai/nodes/{empty['id']}/notes/generate")
        assert refused.status_code == 422 and "No readable text" in refused.json()["detail"]
    finally:
        set_llm_override(None)


def test_find_related_uses_evidence_and_explains_empty_result(tmp_path, monkeypatch):
    client = _client(tmp_path, monkeypatch)
    ws = client.post("/workspaces", json={"name": "AI"}).json()["id"]
    pages = _pages(client, ws)
    found = client.post(f"/ai/nodes/{pages[0]['id']}/related").json()
    assert found["suggestions"]["edges"] and found["suggestions"]["edges"][0]["reason"].startswith("Both about")
    lone = client.post(f"/workspaces/{ws}/nodes", json={"title": "Sourdough baking", "url": "https://bread.example/a", "content_text": "Sourdough starter flour water fermentation crumb."}).json()
    none = client.post(f"/ai/nodes/{lone['id']}/related").json()
    assert not none["suggestions"]["edges"] and "No related pages found" in none["summary"]
