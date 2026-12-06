from app.ai.providers.anthropic_llm import AnthropicLLM
from app.ai.providers.embeddings_api import OpenAIEmbeddingClient
from app.ai.providers.embeddings_local import HashEmbeddingClient, LocalModelEmbeddingClient
from app.ai.providers.gemini_llm import GeminiEmbeddingClient, GeminiLLM
from app.ai.providers.fake_llm import ExtractiveLLM, FakeLLM
from app.ai.providers.ollama_llm import OllamaEmbeddingClient, OllamaLLM
from app.ai.providers.openai_llm import OpenAILLM
from app.settings import Settings, get_settings

_llm = None
_embed = None
_store = None
_llm_override = None


def set_llm_override(client) -> None:
    global _llm_override, _llm
    _llm_override = client
    _llm = None


def get_llm():
    global _llm
    if _llm_override is not None:
        return _llm_override
    if _llm is None:
        _llm = build_llm(get_settings())
    return _llm


def get_embedding_client():
    global _embed
    if _embed is None:
        _embed = build_embed(get_settings())
    return _embed


def get_vector_store():
    global _store
    if _store is None:
        from app.ai.store.memory_store import MemoryVectorStore
        from app.ai.store.chroma_store import ChromaVectorStore

        settings = get_settings()
        if settings.vector_backend == "chroma":
            _store = ChromaVectorStore(settings.chroma_path)
        else:
            _store = MemoryVectorStore()
    return _store


DEFAULT_MODELS = {"gemini": "gemini-flash-latest", "openai": "gpt-4o-mini", "anthropic": "claude-sonnet-5-5", "ollama": "llama3.1"}


def resolve_provider(settings: Settings) -> str:
    """`auto` picks a hosted model when a key is set, otherwise the offline extractive model."""
    provider = settings.llm_provider
    if provider in {"gemini", "openai", "anthropic"} and not settings.llm_api_key:
        return "offline"  # no key yet: stay usable instead of failing every request
    if provider != "auto":
        return provider
    if settings.llm_api_key:
        # AIza = standard Gemini API key; AQ. = Google OAuth access token (also Gemini)
        if settings.llm_api_key.startswith("AIza") or settings.llm_api_key.startswith("AQ."):
            return "gemini"
        return "anthropic" if settings.llm_api_key.startswith("sk-ant") else "openai"
    return "offline"


def build_llm(settings: Settings):
    provider = resolve_provider(settings)
    if provider in DEFAULT_MODELS and not settings.llm_model:
        settings = settings.model_copy(update={"llm_model": DEFAULT_MODELS[provider]})
    if provider == "offline":
        return ExtractiveLLM()
    if provider == "fake":
        return FakeLLM()
    if provider == "openai":
        return OpenAILLM(settings)
    if provider == "anthropic":
        return AnthropicLLM(settings)
    if provider == "gemini":
        return GeminiLLM(settings)
    if provider == "ollama":
        return OllamaLLM(settings)
    raise RuntimeError(f"unknown LLM_PROVIDER {provider}")


def build_embed(settings: Settings):
    if settings.embed_provider == "openai":
        return OpenAIEmbeddingClient(settings)
    if settings.embed_provider == "gemini":
        return GeminiEmbeddingClient(settings)
    if settings.embed_provider == "ollama":
        return OllamaEmbeddingClient(settings)
    if settings.embed_provider == "local":
        return LocalModelEmbeddingClient(settings.embed_model)
    return HashEmbeddingClient()


def llm_configured(settings: Settings) -> bool:
    if resolve_provider(settings) in {"fake", "offline", "ollama"}:
        return True
    return bool(settings.llm_api_key)


def embed_configured(settings: Settings) -> bool:
    if settings.embed_provider == "hash":
        return True
    if settings.embed_provider in {"openai", "gemini"}:
        return bool(settings.embed_api_key or settings.llm_api_key)
    if settings.embed_provider == "local":
        try:
            import sentence_transformers  # noqa: F401

            return True
        except Exception:
            return False
    return False


def reset_singletons() -> None:
    global _llm, _embed, _store, _llm_override
    _llm = None
    _embed = None
    _store = None
    _llm_override = None


def effective_threshold(settings: Settings) -> float:
    """Similarity cut-off for suggestions. Lexical hash embeddings score lower than semantic ones."""
    if settings.sim_threshold >= 0:
        return settings.sim_threshold
    return 0.15 if settings.embed_provider == "hash" else 0.55
