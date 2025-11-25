import numpy as np

from gsr_worker.cluster import clusterer as clusterer_module
from gsr_worker.cluster.clusterer import ConceptClusterer
from gsr_worker.cluster.embedding_clients import BaseEmbeddingClient


class DummyEmbeddingClient(BaseEmbeddingClient):
    def __init__(self):
        self.calls = 0

    def embed_texts(self, texts):
        self.calls += 1
        return [[float(idx), float(idx) + 1] for idx, _ in enumerate(texts)]

    def is_available(self) -> bool:  # pragma: no cover - interface requirement
        return True


def test_clusterer_uses_embedding_client(monkeypatch):
    dummy_client = DummyEmbeddingClient()
    monkeypatch.setattr(clusterer_module, "get_embedding_client", lambda: dummy_client)

    c = ConceptClusterer()
    vectors = c._embed_texts(["foo", "bar"])

    assert dummy_client.calls == 1
    assert vectors.shape == (2, 2)
    np.testing.assert_allclose(vectors[1], [1.0, 2.0])


def test_clusterer_handles_missing_embeddings(monkeypatch):
    monkeypatch.setattr(clusterer_module, "get_embedding_client", lambda: (_ for _ in ()).throw(ValueError("no provider")))
    c = ConceptClusterer()
    vectors = c._embed_texts(["foo"])
    assert vectors.size == 0


