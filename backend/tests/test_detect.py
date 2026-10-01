import pytest

from app.smart.detect import detect


@pytest.mark.parametrize(
    "urls,kind,key",
    [
        (["https://www.youtube.com/watch?v=dQw4w9WgXcQ", "https://youtu.be/dQw4w9WgXcQ?t=42", "https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=PL1&t=9s",
          "https://www.youtube.com/shorts/dQw4w9WgXcQ", "https://www.youtube.com/embed/dQw4w9WgXcQ"], "youtube", "youtube:dQw4w9WgXcQ"),
        (["https://arxiv.org/abs/1706.03762", "https://arxiv.org/abs/1706.03762v7", "https://arxiv.org/pdf/1706.03762", "https://arxiv.org/pdf/1706.03762v5.pdf",
          "https://export.arxiv.org/abs/1706.03762"], "arxiv", "arxiv:1706.03762"),
        (["https://arxiv.org/abs/hep-th/9901001v2", "https://arxiv.org/pdf/hep-th/9901001.pdf"], "arxiv", "arxiv:hep-th/9901001"),
        (["https://github.com/pallets/flask", "https://github.com/Pallets/Flask/", "https://github.com/pallets/flask/issues/12", "https://github.com/pallets/flask.git",
          "https://www.github.com/pallets/flask/blob/main/README.md#top"], "github", "github:pallets/flask"),
    ],
)
def test_same_source_same_identity(urls, kind, key):
    for url in urls:
        found = detect(url)
        assert (found.kind, found.key) == (kind, key), url


def test_not_smart_urls_stay_webpages():
    for url in ["https://github.com/features", "https://github.com/pallets", "https://github.com/settings/profile", "https://www.youtube.com/@channel",
                "https://www.youtube.com/watch?v=short", "https://arxiv.org/list/cs.AI/recent", "https://example.com/a/", "example.com/a"]:
        assert detect(url).kind == "webpage", url
    assert detect("https://example.com/a/#x").key == detect("http://www.example.com/a").key


def test_pdf_detection_and_ids():
    pdf = detect("https://example.org/files/report.PDF?download=1")
    assert pdf.kind == "pdf" and "report.PDF" in pdf.key
    assert detect("https://arxiv.org/abs/1706.03762v7").ref == {"arxiv_id": "1706.03762", "version": "7"}
    assert detect("https://github.com/Pallets/Flask/").ref == {"owner": "Pallets", "repo": "Flask"}
