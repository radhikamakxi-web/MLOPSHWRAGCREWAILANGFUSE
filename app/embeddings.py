"""Embedding provider adapters.

The rest of the application depends on this small interface, not on a specific
Sentence Transformers or hosted provider implementation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from hashlib import sha256
from math import sqrt


class EmbeddingProvider(ABC):
    """Provider-neutral interface for generating text embeddings."""

    model_name: str

    @abstractmethod
    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Return one embedding vector per non-empty input text."""

    @abstractmethod
    def embed_query(self, text: str) -> list[float]:
        """Return one embedding vector for a non-empty query."""


class SentenceTransformerEmbedding(EmbeddingProvider):
    """Local Sentence Transformers implementation."""

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
    ) -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self._model = SentenceTransformer(model_name)

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            raise ValueError("Cannot embed an empty text list.")
        if any(not text or not text.strip() for text in texts):
            raise ValueError("Cannot embed empty or whitespace-only text.")

        vectors = self._model.encode(texts, normalize_embeddings=True)
        return [vector.astype(float).tolist() for vector in vectors]

    def embed_query(self, text: str) -> list[float]:
        if not text or not text.strip():
            raise ValueError("Cannot embed an empty or whitespace-only query.")

        vector = self._model.encode(text, normalize_embeddings=True)
        return vector.astype(float).tolist()


class DeterministicEmbedding(EmbeddingProvider):
    """Deterministic test embedding provider that requires no model download."""

    def __init__(
        self,
        dimension: int = 16,
        model_name: str = "deterministic-test-embedding",
    ) -> None:
        if dimension <= 0:
            raise ValueError("Embedding dimension must be greater than zero.")
        self.model_name = model_name
        self.dimension = dimension

    def _embed(self, text: str) -> list[float]:
        if not text or not text.strip():
            raise ValueError("Cannot embed empty or whitespace-only text.")

        digest = sha256(text.strip().encode("utf-8")).digest()
        values = [float((digest[index % len(digest)] / 255.0) - 0.5) for index in range(self.dimension)]

        norm = sqrt(sum(value * value for value in values))
        if norm == 0:
            return [0.0] * self.dimension
        return [value / norm for value in values]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            raise ValueError("Cannot embed an empty text list.")
        return [self._embed(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed(text)
