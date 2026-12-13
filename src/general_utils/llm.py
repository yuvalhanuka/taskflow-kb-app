"""LLM and embedding factories."""

from langchain.chat_models import init_chat_model
from langchain.embeddings import init_embeddings
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from src.schemas.config import config


def build_chat_model(model_name: str) -> BaseChatModel:
    """Create a chat model for the configured provider."""
    return init_chat_model(
        model_name,
        model_provider=config.models.provider,
        use_responses_api=config.models.use_responses_api,
    )


def build_embeddings() -> Embeddings:
    """Create the configured embedding model."""
    return init_embeddings(config.models.embedding, provider=config.models.provider)
