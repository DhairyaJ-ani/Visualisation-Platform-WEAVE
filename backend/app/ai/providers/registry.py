from app.ai.providers.anthropic_llm import AnthropicLLM
from app.ai.providers.embeddings_api import OpenAIEmbeddingClient
from app.ai.providers.embeddings_local import HashEmbeddingClient, LocalModelEmbeddingClient
from app.ai.providers.fake_llm import FakeLLM
from app.ai.providers.ollama_llm import OllamaLLM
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


def build_llm(settings: Settings):
    provider = settings.llm_provider
    if provider == "fake":
        return FakeLLM()
    if provider == "openai":
        return OpenAILLM(settings)
    if provider == "anthropic":
        return AnthropicLLM(settings)
    if provider == "ollama":
        return OllamaLLM(settings)
    raise RuntimeError(f"unknown LLM_PROVIDER {provider}")


def build_embed(settings: Settings):
    if settings.embed_provider == "openai":
        return OpenAIEmbeddingClient(settings)
    if settings.embed_provider == "local":
        return LocalModelEmbeddingClient(settings.embed_model)
    return HashEmbeddingClient()


def llm_configured(settings: Settings) -> bool:
    if settings.llm_provider in {"fake", "ollama"}:
        return True
    return bool(settings.llm_api_key)


def embed_configured(settings: Settings) -> bool:
    if settings.embed_provider == "hash":
        return True
    if settings.embed_provider == "openai":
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
