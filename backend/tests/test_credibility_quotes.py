from types import SimpleNamespace

from app.smart.credibility import assess, domain_type
from app.smart.quotes import add_moment, add_quote, remove, text_fragment_url


def test_domain_types_are_heuristic_labels():
    assert domain_type("https://arxiv.org/abs/1") == "academic"
    assert domain_type("https://www.nasa.gov/x") == "government"
    assert domain_type("https://cs.stanford.edu/a") == "academic"
    assert domain_type("https://www.reddit.com/r/x") == "forum / social"
    assert domain_type("https://en.wikipedia.org/wiki/X") == "reference"
    assert domain_type("https://shop.example.com") == "commercial / other"
    assert assess("https://example.com", "short")["heuristic"] is True


def test_cites_sources_detection():
    body = "Intro. " * 300 + "\nReferences\n[1] Smith 2020. doi.org/10.1/x"
    assert assess("https://a.org/p", body)["cites_sources"] is True
    assert assess("https://a.org/p", "plain prose " * 300)["cites_sources"] is False
    assert assess("https://a.org/p", "")["cites_sources"] is None
    assert assess("https://a.org/p", "", ext_links=12)["cites_sources"] is True
    assert assess("https://a.org/p", "", published="2024-05-06T10:00:00Z")["published"] == "2024-05-06"


def test_text_fragment_links():
    assert text_fragment_url("https://x.com/a?b=1#old", "Hello, world-wide") == "https://x.com/a?b=1#:~:text=Hello%2C%20world%2Dwide"
    long = " ".join(f"w{i}" for i in range(40))
    link = text_fragment_url("https://x.com/a", long)
    assert link.endswith("text=w0%20w1%20w2%20w3,w36%20w37%20w38%20w39")


def test_quotes_and_moments_dedupe_and_remove():
    node = SimpleNamespace(url="https://youtu.be/dQw4w9WgXcQ", quotes=None)
    q = add_quote(node, "a passage")
    assert q and add_quote(node, "a passage") is None
    m = add_moment(node, 75.4)
    assert m["link"].endswith("watch?v=dQw4w9WgXcQ&t=75s") and add_moment(node, 76) is None
    remove(node, q["id"])
    assert '"quote"' not in node.quotes and "moment" in node.quotes
    assert add_moment(SimpleNamespace(url="https://example.com/x", quotes=None), 5) is None


def test_exports_obsidian_bibtex_apa(tmp_path, monkeypatch):
    import io
    import zipfile

    from fastapi.testclient import TestClient

    from app.database import init_db
    from app.main import app

    url = f"sqlite:///{(tmp_path / 'e.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("AI_ENABLED", "false")
    init_db(url)
    c = TestClient(app)
    c.__enter__()
    ws = c.post("/workspaces", json={"name": "Lit review"}).json()["id"]
    a = c.post(f"/workspaces/{ws}/nodes", json={"title": "Alpha page", "url": "https://example.org/a", "selected_text": "key passage", "notes": "n1"}).json()
    b = c.post(f"/workspaces/{ws}/nodes", json={"title": "Beta page", "url": "https://example.org/b"}).json()
    c.post(f"/workspaces/{ws}/edges", json={"source_id": a["id"], "target_id": b["id"], "relation": "supports", "label": "backs up"})
    z = zipfile.ZipFile(io.BytesIO(c.get(f"/workspaces/{ws}/export/obsidian").content))
    names = z.namelist()
    assert "Sources/Alpha page.md" in names and "Workspace.md" in names and "references.bib" in names
    note = z.read("Sources/Alpha page.md").decode()
    assert "[[Beta page]]" in note and "key passage" in note and "#:~:text=key%20passage" in note
    bib = c.get(f"/workspaces/{ws}/export/bibtex").text
    assert bib.count("@misc{") == 2 and "url = {https://example.org/a}" in bib
    assert "*Alpha page*" in c.get(f"/workspaces/{ws}/export/apa").text
    assert c.get(f"/workspaces/{ws}/export/json").json()["nodes"][0]["quotes"]


def test_import_preserves_types_meta_quotes(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.database import init_db
    from app.main import app

    url = f"sqlite:///{(tmp_path / 'i.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    monkeypatch.setenv("AI_ENABLED", "false")
    init_db(url)
    c = TestClient(app)
    c.__enter__()
    ws = c.post("/workspaces", json={"name": "A"}).json()["id"]
    c.post(f"/workspaces/{ws}/nodes", json={"title": "V", "url": "https://youtu.be/dQw4w9WgXcQ", "moment_seconds": 42})
    doc = c.get(f"/workspaces/{ws}/export/json").json()
    new = c.post("/import", json=doc).json()
    nid = new["workspace"]["id"] if "workspace" in new else new["id"]
    node = c.get(f"/workspaces/{nid}").json()["nodes"][0]
    assert node["kind"] == "youtube" and node["quotes"][0]["kind"] == "moment" and node["meta"]["credibility"]["heuristic"]


def test_comparison_metric_extraction_is_sourced():
    from app.ai.report.metrics import Snippet, parse_request, regex_extract

    assert parse_request("Compare WinRAR and OpenAI in terms of profit") == ("profit", ["WinRAR", "OpenAI"])
    sn = [Snippet("OpenAI net income was -$5.0 billion in 2024. Employees: 3000.", "OpenAI", "u", "n", "workspace")]
    item = regex_extract("OpenAI", "profit", sn)
    assert item.value == -5e9 and "net income" in item.quote
    assert regex_extract("OpenAI", "employees", sn) is None  # bare counts are not money figures


def test_metric_extraction_does_not_mix_revenue_into_profit():
    from app.ai.report.metrics import Snippet, regex_extract

    win = [Snippet("WinRAR - $4.8 M Revenue, Employees & Growth. WinRAR has an estimated annual revenue of $4.8 M and is profitable.", "WinRAR", "u", None, "workspace")]
    assert regex_extract("WinRAR", "profit", win) is None
    assert regex_extract("WinRAR", "revenue", win).value == 4.8e6  # a hyphen separator is not a minus sign
