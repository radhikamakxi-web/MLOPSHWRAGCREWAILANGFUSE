"""ChromaDB vector storage and top-k similarity retrieval."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Iterable
from uuid import uuid4

import chromadb

from app.embeddings import EmbeddingProvider
from app.ingestion import DocumentChunk, create_chunks


@dataclass(frozen=True)
class RetrievedChunk:
    text: str
    metadata: dict[str, str | int | float]
    distance: float


class RetrievalError(RuntimeError):
    """Controlled error raised when ChromaDB retrieval fails."""


class VectorStore:
    """Persistent or local ChromaDB collection used for chunk retrieval."""

    def __init__(
        self,
        embedding_provider: EmbeddingProvider,
        persist_directory: str | Path | None = None,
        collection_name: str = "rag_knowledge",
    ) -> None:
        self.embedding_provider = embedding_provider

        if persist_directory:
            directory = Path(persist_directory)
            directory.mkdir(parents=True, exist_ok=True)
            self._client = chromadb.PersistentClient(path=str(directory))
            effective_collection_name = collection_name
        else:
            self._client = chromadb.EphemeralClient()
            effective_collection_name = f"{collection_name}_{uuid4().hex}"

        self.collection = self._client.get_or_create_collection(
            name=effective_collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def index_chunks(self, chunks: Iterable[DocumentChunk]) -> int:
        """Embed and upsert existing ingestion chunks into ChromaDB."""
        chunk_list = list(chunks)
        if not chunk_list:
            return 0

        texts = [chunk.text for chunk in chunk_list]
        if any(not text or not text.strip() for text in texts):
            raise ValueError("Cannot index an empty or whitespace-only chunk.")

        embeddings = self.embedding_provider.embed_texts(texts)
        if len(embeddings) != len(chunk_list):
            raise RuntimeError("Embedding count does not match chunk count.")

        dimensions = {len(vector) for vector in embeddings}
        if len(dimensions) != 1:
            raise RuntimeError("All chunk embeddings must have the same dimension.")

        ids = [chunk.chunk_id for chunk in chunk_list]
        metadatas: list[dict[str, str | int]] = []
        for chunk in chunk_list:
            metadata: dict[str, str | int] = {
                "source_filename": chunk.source_filename,
                "document_id": chunk.document_id,
                "document_type": chunk.document_type,
                "chunk_id": chunk.chunk_id,
                "chunk_index": chunk.chunk_index,
            }
            if chunk.page_number is not None:
                metadata["page_number"] = chunk.page_number
            metadatas.append(metadata)

        self.collection.upsert(
            ids=ids,
            embeddings=embeddings,
            documents=texts,
            metadatas=metadatas,
        )
        return len(chunk_list)

    def index_document(
        self,
        file_path: str | Path,
        chunk_size: int = 1000,
        chunk_overlap: int = 150,
    ) -> int:
        """Reuse app.ingestion.create_chunks, then index every resulting chunk."""
        _, chunks = create_chunks(file_path, chunk_size, chunk_overlap)
        return self.index_chunks(chunks)

    def search(self, query: str, top_k: int = 5) -> list[RetrievedChunk]:
        """Generate a query embedding and return the closest stored chunks."""
        if not query or not query.strip():
            raise ValueError("Cannot search with an empty or whitespace-only query.")
        if top_k <= 0:
            raise ValueError("top_k must be greater than zero.")

        try:
            count = self.collection.count()
            if count == 0:
                return []
            query_embedding = self.embedding_provider.embed_query(query)
            result = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=min(top_k, count),
                include=["documents", "metadatas", "distances"],
            )
        except Exception as exc:
            raise RetrievalError("ChromaDB similarity search failed.") from exc

        documents = result.get("documents") or [[]]
        metadatas = result.get("metadatas") or [[]]
        distances = result.get("distances") or [[]]

        retrieved: list[RetrievedChunk] = []
        for text, metadata, distance in zip(
            documents[0], metadatas[0], distances[0]
        ):
            retrieved.append(
                RetrievedChunk(
                    text=text,
                    metadata=dict(metadata),
                    distance=float(distance),
                )
            )
        return retrieved


def initialize_vector_store(
    embedding_provider: EmbeddingProvider,
    persist_directory: str | Path | None = None,
    collection_name: str = "rag_knowledge",
) -> VectorStore:
    """Create a configured ChromaDB vector store."""
    return VectorStore(
        embedding_provider=embedding_provider,
        persist_directory=persist_directory,
        collection_name=collection_name,
    )


def retrieve_top_k(
    store: VectorStore,
    question: str,
    top_k: int = 5,
) -> list[RetrievedChunk]:
    """Embed a question and return top-k relevant chunks from ChromaDB."""
    return store.search(question, top_k=top_k)
