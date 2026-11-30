import pytest

from app.embeddings import DeterministicEmbedding, SentenceTransformerEmbedding


def test_deterministic_embedding_generation() -> None:
    provider = DeterministicEmbedding(dimension=16)

    vectors = provider.embed_texts(["MLflow tracks experiments", "Toronto is cold"])

    assert len(vectors) == 2
    assert all(len(vector) == 16 for vector in vectors)


def test_embedding_dimensions_are_consistent() -> None:
    provider = DeterministicEmbedding(dimension=32)

    vectors = provider.embed_texts(["one", "two", "three"])

    dimensions = {len(vector) for vector in vectors}
    assert dimensions == {32}


def test_sentence_transformer_adapter_encodes_documents_and_queries(monkeypatch) -> None:
    import sys
    from types import SimpleNamespace
    import numpy as np

    calls = []

    class Model:
        def __init__(self, model_name):
            assert model_name == "sentence-transformers/all-MiniLM-L6-v2"

        def encode(self, texts, normalize_embeddings):
            calls.append((texts, normalize_embeddings))
            shape = (384,) if isinstance(texts, str) else (len(texts), 384)
            return np.ones(shape, dtype=np.float32)

    monkeypatch.setitem(sys.modules, "sentence_transformers", SimpleNamespace(SentenceTransformer=Model))
    provider = SentenceTransformerEmbedding()

    vectors = provider.embed_texts(["MLflow tracks experiments", "Toronto is cold"])

    assert len(vectors) == 2
    assert all(len(vector) == 384 for vector in vectors)
    query = provider.embed_query("MLflow?")
    assert len(query) == 384
    assert all(isinstance(value, float) for value in query)
    assert calls == [(["MLflow tracks experiments", "Toronto is cold"], True), ("MLflow?", True)]
    for texts in ([], [""], ["ok", "  "]):
        with pytest.raises(ValueError):
            provider.embed_texts(texts)
    with pytest.raises(ValueError):
        provider.embed_query(" ")


def test_empty_text_embedding_is_rejected() -> None:
    provider = DeterministicEmbedding()

    with pytest.raises(ValueError, match="empty"):
        provider.embed_texts([])

    with pytest.raises(ValueError, match="empty"):
        provider.embed_query("   ")
