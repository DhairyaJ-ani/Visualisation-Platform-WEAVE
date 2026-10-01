from app.ai.tokens import estimate_tokens
from app.models import Message


def history_text(messages: list[Message], max_tokens: int = 800) -> str:
    if not messages:
        return ""
    recent = messages[-6:]
    older = messages[:-6]
    summary = ""
    if older:
        summary = "Earlier: " + older[-1].content.replace("\n", " ")[:160]
    parts = [f"{item.role}: {item.content}" for item in recent]
    while parts and estimate_tokens(summary + "\n" + "\n".join(parts)) > max_tokens and len(parts) > 1:
        dropped = parts.pop(0)
        summary = f"{summary} {dropped[:80]}".strip()
    body = "\n".join(parts)
    return f"{summary}\n{body}".strip() if summary else body
