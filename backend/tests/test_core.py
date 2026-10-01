import json

from fastapi.testclient import TestClient

from app.database import init_db
from app.main import app


def test_core_research_flow(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 't.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("AI_ENABLED", "false")
    init_db(url)
    client = TestClient(app)
    client.__enter__()

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["ai"] is False

    created = client.post("/workspaces", json={"name": "College Project", "description": "Systems reading"})
    assert created.status_code == 201
    workspace_id = created.json()["id"]

    first = client.post(
        f"/workspaces/{workspace_id}/nodes",
        json={
            "title": "Introduction to Machine Learning",
            "url": "example.com/ml",
            "notes": "Important source for the literature review",
            "tags": ["#AI", "paper"],
            "category": "paper",
        },
    )
    assert first.status_code == 201
    assert first.json()["url"].startswith("https://")
    assert first.json()["domain"] == "example.com"
    assert first.json()["tags"] == ["AI", "paper"]

    bulk = client.post(
        f"/workspaces/{workspace_id}/nodes/bulk",
        json={
            "pages": [
                {"title": "Documentation C", "url": "https://docs.example.org/guide", "category": "documentation"},
                {"title": "Article A", "url": "https://news.example.org/a", "tags": ["read-later"], "category": "to-read"},
            ]
        },
    )
    assert bulk.status_code == 201
    second_id = bulk.json()[0]["id"]
    first_id = first.json()["id"]

    edge = client.post(
        f"/workspaces/{workspace_id}/edges",
        json={"source_id": first_id, "target_id": second_id, "relation": "reference", "label": "cites"},
    )
    assert edge.status_code == 201
    edge_id = edge.json()["id"]

    edited = client.patch(f"/edges/{edge_id}", json={"relation": "supports", "label": "supports the claim"})
    assert edited.status_code == 200
    assert edited.json()["relation"] == "supports"

    group = client.post(
        f"/workspaces/{workspace_id}/groups",
        json={
            "name": "Machine Learning",
            "x": 20,
            "y": 20,
            "width": 640,
            "height": 420,
            "node_ids": [first_id, second_id],
            "notes": "Core cluster",
        },
    )
    assert group.status_code == 201

    noted = client.patch(f"/nodes/{first_id}", json={"notes": "Keep this for the related-work section"})
    assert noted.status_code == 200

    detail = client.get(f"/workspaces/{workspace_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert len(body["nodes"]) == 3
    assert len(body["edges"]) == 1
    assert len(body["groups"]) == 1
    assert body["nodes"][0]["group_id"] or any(node["group_id"] for node in body["nodes"])

    found = client.get("/search", params={"q": "related-work"})
    assert found.status_code == 200
    assert any(hit["id"] == first_id for hit in found.json())

    exported = client.get(f"/workspaces/{workspace_id}/export/json")
    assert exported.status_code == 200
    document = json.loads(exported.text)
    assert document["workspace"]["name"] == "College Project"
    assert any(node["title"] == "Introduction to Machine Learning" for node in document["nodes"])

    markdown = client.get(f"/workspaces/{workspace_id}/export/md")
    assert markdown.status_code == 200
    assert "Introduction to Machine Learning" in markdown.text
    assert "supports the claim" in markdown.text
    assert "Machine Learning" in markdown.text

    paused = client.patch(f"/workspaces/{workspace_id}/session", json={"tracking_enabled": False})
    assert paused.status_code == 200
    assert paused.json()["tracking_enabled"] is False

    copy = client.post(f"/nodes/{first_id}/duplicate")
    assert copy.status_code == 201

    sample = client.post("/sample-workspace")
    assert sample.status_code == 201
    sample_detail = client.get(f"/workspaces/{sample.json()['id']}")
    assert sample_detail.status_code == 200
    assert len(sample_detail.json()["nodes"]) >= 5
    assert len(sample_detail.json()["edges"]) >= 3

    exported_body = json.loads(exported.text)
    imported = client.post("/import", json=exported_body)
    assert imported.status_code == 201
    imported_detail = client.get(f"/workspaces/{imported.json()['id']}")
    assert imported_detail.status_code == 200
    assert len(imported_detail.json()["nodes"]) == len(exported_body["nodes"])
    assert len(imported_detail.json()["edges"]) == len(exported_body["edges"])
    assert len(imported_detail.json()["groups"]) == len(exported_body["groups"])

    removed = client.delete(f"/workspaces/{workspace_id}")
    assert removed.status_code == 204
    missing = client.get(f"/workspaces/{workspace_id}")
    assert missing.status_code == 404
