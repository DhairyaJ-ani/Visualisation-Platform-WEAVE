import html
import re


def clean_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def html_to_text(raw_html: str) -> str:
    try:
        import trafilatura

        extracted = trafilatura.extract(raw_html)
        if extracted:
            return clean_text(extracted)
    except Exception:
        pass
    stripped = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw_html)
    stripped = re.sub(r"(?s)<[^>]+>", " ", stripped)
    return clean_text(html.unescape(stripped))
