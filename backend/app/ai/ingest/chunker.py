def chunk_text(text: str, max_tokens: int = 500, overlap_tokens: int = 50) -> list[str]:
    """Split on paragraph and heading boundaries, then pack to about max_tokens."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not cleaned:
        return []
    max_chars = max(1, max_tokens * 4)
    overlap_chars = min(max(0, overlap_tokens * 4), max(0, max_chars - 1))
    heading = ""
    current: list[str] = []
    current_len = 0
    chunks: list[str] = []

    def emit() -> None:
        nonlocal current, current_len
        body = "\n\n".join(part for part in current if part).strip()
        current = []
        current_len = 0
        if not body:
            return
        prefix = f"{heading}\n\n" if heading else ""
        piece = f"{prefix}{body}".strip()
        budget = max(1, max_chars - len(prefix))
        parts = _windows(body, budget, min(overlap_chars, max(0, budget - 1))) if len(piece) > max_chars else [body]
        for part in parts:
            chunks.append(f"{prefix}{part}".strip())

    for block in _blocks(cleaned):
        if block.startswith("#"):
            emit()
            heading = block.lstrip("#").strip()
            continue
        extra = len(block) + 2
        if current and current_len + extra > max_chars:
            emit()
            if overlap_chars and chunks:
                tail = _body_tail(chunks[-1], heading, overlap_chars)
                if tail:
                    current = [tail]
                    current_len = len(tail)
        current.append(block)
        current_len += extra
    emit()
    return [chunk for chunk in chunks if chunk]


def _blocks(text: str) -> list[str]:
    blocks: list[str] = []
    buffer: list[str] = []

    def flush() -> None:
        if buffer:
            blocks.append(" ".join(part.strip() for part in buffer if part.strip()))
            buffer.clear()

    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if stripped.startswith("#"):
            flush()
            blocks.append(stripped)
            continue
        buffer.append(stripped)
    flush()
    return blocks


def _windows(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    if len(text) <= max_chars:
        return [text]
    overlap_chars = min(overlap_chars, max_chars - 1)
    windows: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + max_chars)
        windows.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap_chars
    return windows


def _body_tail(chunk: str, heading: str, overlap_chars: int) -> str:
    body = chunk
    prefix = f"{heading}\n\n" if heading else ""
    if prefix and body.startswith(prefix):
        body = body[len(prefix) :]
    return body[-overlap_chars:]
