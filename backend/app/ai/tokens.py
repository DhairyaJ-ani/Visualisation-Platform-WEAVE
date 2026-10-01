import logging

logger = logging.getLogger("poyon.ai")


def estimate_tokens(text: str) -> int:
    if not text:
        return 0
    try:
        import tiktoken

        return len(tiktoken.get_encoding("cl100k_base").encode(text))
    except Exception:
        return max(1, len(text) // 4)


def log_tokens(route: str, text: str) -> None:
    logger.info("ai_token_estimate route=%s tokens=%s", route, estimate_tokens(text))


def clamp_words(text: str, limit: int) -> str:
    words = text.split()
    if len(words) <= limit:
        return text.strip()
    return " ".join(words[:limit])
