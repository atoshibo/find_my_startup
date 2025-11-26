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

# Lazy import to avoid crashing worker if dependencies are missing
SENTENCE_TRANSFORMERS_AVAILABLE = None
SentenceTransformer = None

def _check_sentence_transformers():
    """Lazy check for sentence-transformers availability"""
    global SENTENCE_TRANSFORMERS_AVAILABLE, SentenceTransformer
    if SENTENCE_TRANSFORMERS_AVAILABLE is None:
        try:
            from sentence_transformers import SentenceTransformer as ST
            SentenceTransformer = ST
            SENTENCE_TRANSFORMERS_AVAILABLE = True
        except ImportError:  # pragma: no cover
            SentenceTransformer = None
            SENTENCE_TRANSFORMERS_AVAILABLE = False
    return SENTENCE_TRANSFORMERS_AVAILABLE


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


class LocalEmbeddingClient(BaseEmbeddingClient):
    """Local embedding client using sentence-transformers (CPU-friendly)"""
    
    def __init__(self):
        self.model_name = settings.LOCAL_EMBED_MODEL
        self._model = None
        self._cache_dir = os.path.join(os.path.expanduser("~"), ".cache", "sentence-transformers")
        
        # Lazy import check
        if _check_sentence_transformers():
            try:
                logger.info("Loading local embedding model: %s", self.model_name)
                self._model = SentenceTransformer(
                    self.model_name,
                    cache_folder=self._cache_dir
                )
                logger.info("Local embedding model loaded successfully")
            except Exception as exc:
                logger.error("Failed to load local embedding model: %s", exc)
                self._model = None
        else:
            logger.warning("sentence-transformers not available. Install with: pip install sentence-transformers torch")
    
    def is_available(self) -> bool:
        return self._model is not None
    
    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        if not self.is_available():
            raise ValueError("Local embedding client unavailable")
        
        if not texts:
            return []
        
        try:
            # Convert to list if needed
            text_list = list(texts)
            # Generate embeddings (works on CPU, can use GPU if available)
            embeddings = self._model.encode(
                text_list,
                show_progress_bar=False,
                convert_to_numpy=True,
                batch_size=settings.EMBED_BATCH_SIZE
            )
            # Convert numpy array to list of lists
            return embeddings.tolist()
        except Exception as exc:
            logger.error("Error generating local embeddings: %s", exc)
            raise


def get_embedding_client() -> BaseEmbeddingClient:
    """
    Get an embedding client with fallback chain:
    In FREE_MODE:
        1. Try local embeddings (sentence-transformers)
        2. Try Mistral/OpenAI if available (but warn)
    In paid mode:
        1. Try configured provider (mistral/openai/local)
        2. Try local as fallback
        3. Try other API providers as fallback
    
    Raises ValueError only if all providers fail.
    """
    provider = settings.EMBEDDING_PROVIDER.lower()
    
    # In free mode, prioritize local embeddings
    if settings.FREE_MODE:
        logger.info("FREE_MODE: Prioritizing local embeddings")
        local_client = LocalEmbeddingClient()
        if local_client.is_available():
            logger.info("Using local embeddings (FREE_MODE)")
            return local_client
        logger.warning("Local embeddings unavailable in FREE_MODE, trying API fallbacks")
    
    # Try configured provider first
    if provider == "local":
        client = LocalEmbeddingClient()
        if client.is_available():
            logger.info("Using local embeddings")
            return client
        logger.warning("Local embeddings unavailable, trying fallbacks")
    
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

    # Fallback chain: try local, then API providers
    fallback_chain = [
        LocalEmbeddingClient,
        MistralEmbeddingClient,
        OpenAIEmbeddingClient,
    ]
    
    # Remove already-tried provider from fallback
    if provider == "local":
        fallback_chain.remove(LocalEmbeddingClient)
    elif provider == "mistral":
        fallback_chain.remove(MistralEmbeddingClient)
    elif provider == "openai":
        fallback_chain.remove(OpenAIEmbeddingClient)

    for factory in fallback_chain:
        client = factory()
        if client.is_available():
            logger.info("Using fallback embedding provider: %s", factory.__name__)
            return client

    # Last resort: if FREE_MODE and local failed, still try to return local with warning
    if settings.FREE_MODE:
        logger.error(
            "FREE_MODE: No embedding provider available. "
            "Please install sentence-transformers: pip install sentence-transformers torch"
        )
    
    raise ValueError(
        "No embedding provider available. "
        "Options: "
        "1. Install sentence-transformers for local embeddings: pip install sentence-transformers torch"
        "2. Configure MISTRAL_API_KEY or OPENAI_API_KEY for API embeddings"
    )


def _batched(iterable: Sequence[str], batch_size: int) -> Iterable[Sequence[str]]:
    for idx in range(0, len(iterable), batch_size):
        yield iterable[idx : idx + batch_size]

