"""Embedding provider abstraction supporting Mistral/OpenAI embeddings."""

from __future__ import annotations

import logging
import os
from abc import ABC, abstractmethod
from typing import Iterable, List, Sequence

from gsr_worker import settings

logger = logging.getLogger(__name__)

try:  # pragma: no cover - optional dependency
    from mistralai import Mistral
except ImportError:  # pragma: no cover - handled via availability
    Mistral = None

try:  # pragma: no cover - optional dependency
    from openai import OpenAI as OpenAIClientLib
except ImportError:
    OpenAIClientLib = None


class BaseEmbeddingClient(ABC):
    """Interface for embedding providers."""

    @abstractmethod
    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        raise NotImplementedError

    @abstractmethod
    def is_available(self) -> bool:
        raise NotImplementedError


class MistralEmbeddingClient(BaseEmbeddingClient):
    def __init__(self):
        self.api_key = os.getenv("MISTRAL_API_KEY")
        self.model = settings.MISTRAL_EMBED_MODEL
        self._client = None
        if self.api_key and Mistral:
            try:
                self._client = Mistral(api_key=self.api_key)
                logger.info("Using Mistral embeddings (%s)", self.model)
            except Exception as exc:  # pragma: no cover - network/auth issues
                logger.error("Failed to init Mistral embeddings: %s", exc)

    def is_available(self) -> bool:
        return self._client is not None

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        if not self.is_available():
            raise ValueError("Mistral embedding client unavailable")
        embeddings: List[List[float]] = []
        for chunk in _batched(texts, settings.EMBED_BATCH_SIZE):
            response = self._client.embeddings.create(
                model=self.model,
                inputs=list(chunk),
            )
            embeddings.extend([item.embedding for item in response.data])
        return embeddings


class OpenAIEmbeddingClient(BaseEmbeddingClient):
    def __init__(self):
        self.api_key = os.getenv("OPENAI_API_KEY")
        self.model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
        self._client = None
        if self.api_key and OpenAIClientLib:
            try:
                self._client = OpenAIClientLib(api_key=self.api_key)
                logger.info("Using OpenAI embeddings (%s)", self.model)
            except Exception as exc:  # pragma: no cover
                logger.error("Failed to init OpenAI embeddings: %s", exc)

    def is_available(self) -> bool:
        return self._client is not None

    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        if not self.is_available():
            raise ValueError("OpenAI embedding client unavailable")
        embeddings: List[List[float]] = []
        for chunk in _batched(texts, settings.EMBED_BATCH_SIZE):
            response = self._client.embeddings.create(
                model=self.model,
                input=list(chunk),
            )
            embeddings.extend([item.embedding for item in response.data])
        return embeddings


def get_embedding_client() -> BaseEmbeddingClient:
    """
    Get an embedding client with fallback chain:
    1. Try configured provider (mistral/openai)
    2. Try the other API provider as fallback
    Raises ValueError if no API key is configured.
    """
    provider = settings.EMBEDDING_PROVIDER.lower()

    # Try configured provider first
    if provider == "mistral":
        client = MistralEmbeddingClient()
        if client.is_available():
            logger.info("Using Mistral embeddings")
            return client
        logger.warning("Mistral embeddings unavailable, trying fallbacks")

    if provider == "openai":
        client = OpenAIEmbeddingClient()
        if client.is_available():
            logger.info("Using OpenAI embeddings")
            return client
        logger.warning("OpenAI embeddings unavailable, trying fallbacks")

    if provider not in {"mistral", "openai"}:
        logger.warning("Unknown embedding provider %s, defaulting to Mistral", provider)
        provider = "mistral"

    fallback_chain = (
        [MistralEmbeddingClient, OpenAIEmbeddingClient]
        if provider == "mistral"
        else [OpenAIEmbeddingClient, MistralEmbeddingClient]
    )

    for factory in fallback_chain:
        client = factory()
        if client.is_available():
            return client

    raise ValueError(
        "No embedding provider available. "
        "Please configure MISTRAL_API_KEY or OPENAI_API_KEY."
    )


def _batched(iterable: Sequence[str], batch_size: int) -> Iterable[Sequence[str]]:
    for idx in range(0, len(iterable), batch_size):
        yield iterable[idx : idx + batch_size]

