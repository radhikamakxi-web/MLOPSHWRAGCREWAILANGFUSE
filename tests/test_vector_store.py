from pathlib import Path

import pytest

from app.embeddings import DeterministicEmbedding
from app.ingestion import DocumentChunk, create_chunks
from app.retrieval import initialize_vector_store

pytestmark = pytest.mark.integration


def make_chunk(
    chunk_id: str,
    text: str,
    *,
    filename: str = "knowledge.txt",
) -> DocumentChunk:
    return DocumentChunk(
        document_id="document-1",
        source_filename=filename,
        document_type="txt",
        chunk_id=chunk_id,
        chunk_index=int(chunk_id[-1]),
        text=text,
        page_number=1,
    )


def test_indexing_chunks_and_metadata_preservation() -> None:
    provider = DeterministicEmbedding(dimension=16)
    store = initialize_vector_store(provider)
    chunk = make_chunk("chunk-1", "MLflow records metrics and parameters")

    indexed = store.index_chunks([chunk])
    result = store.search("MLflow records metrics and parameters", top_k=1)

    assert indexed == 1
    assert len(result) == 1
    assert result[0].text == chunk.text
    assert result[0].metadata["source_filename"] == "knowledge.txt"
    assert result[0].metadata["document_type"] == "txt"
    assert result[0].metadata["chunk_id"] == "chunk-1"
    assert result[0].metadata["document_id"] == "document-1"
    assert result[0].metadata["chunk_index"] == 1
    assert result[0].metadata["page_number"] == 1


def test_top_k_similarity_retrieval() -> None:
    provider = DeterministicEmbedding(dimension=16)
    store = initialize_vector_store(provider)
    chunks = [
        make_chunk("chunk-1", "MLflow tracks machine learning experiments."),
        make_chunk("chunk-2", "MLflow records metrics and parameters."),
        make_chunk("chunk-3", "Toronto weather is cold in winter."),
    ]

    store.index_chunks(chunks)
    result = store.search(chunks[0].text, top_k=2)

    assert len(result) == 2
    assert result[0].text == chunks[0].text
    assert {item.metadata["chunk_id"] for item in result} <= {
        "chunk-1",
        "chunk-2",
        "chunk-3",
    }


def test_stable_upsert_uses_same_chunk_id(tmp_path: Path) -> None:
    provider = DeterministicEmbedding(dimension=16)
    store = initialize_vector_store(provider, persist_directory=tmp_path)
    chunk = make_chunk("chunk-1", "Stable text")

    assert store.index_chunks([chunk]) == 1
    assert store.index_chunks([chunk]) == 1
    assert store.collection.count() == 1


def test_empty_chunk_and_empty_query_are_rejected() -> None:
    provider = DeterministicEmbedding(dimension=16)
    store = initialize_vector_store(provider)

    with pytest.raises(ValueError, match="empty"):
        store.index_chunks([make_chunk("chunk-1", "   ")])

    with pytest.raises(ValueError, match="empty"):
        store.search("   ", top_k=1)


def test_empty_store_returns_no_results() -> None:
    provider = DeterministicEmbedding(dimension=16)
    store = initialize_vector_store(provider)

    assert store.search("anything", top_k=5) == []


def test_index_document_reuses_ingestion_chunks(tmp_path: Path) -> None:
    file_path = tmp_path / "mlflow.txt"
    file_path.write_text(
        "MLflow tracks machine learning experiments.\n"
        "MLflow records metrics and parameters.",
        encoding="utf-8",
    )
    _, expected_chunks = create_chunks(file_path, chunk_size=300, chunk_overlap=20)

    provider = DeterministicEmbedding(dimension=16)
    store = initialize_vector_store(provider)

    indexed = store.index_document(file_path, chunk_size=300, chunk_overlap=20)

    assert indexed == len(expected_chunks)
    assert store.collection.count() == len(expected_chunks)


def test_persistent_collection_reopens_with_identical_records(tmp_path):
    provider = DeterministicEmbedding()
    store = initialize_vector_store(provider, tmp_path, "persisted")
    chunk = make_chunk("chunk-1", "Persisted knowledge")
    store.index_chunks([chunk])
    reopened = initialize_vector_store(provider, tmp_path, "persisted")
    result = reopened.search(chunk.text, top_k=100)
    assert len(result) == 1
    assert result[0].text == chunk.text
    assert result[0].metadata == store.collection.get(include=["metadatas"])["metadatas"][0]


@pytest.mark.parametrize("vectors,message", [
    ([[1.0, 0.0]], "count"),
    ([[1.0], [1.0, 0.0]], "dimension"),
])
def test_bad_embedding_batch_not_stored(monkeypatch, vectors, message):
    provider = DeterministicEmbedding()
    store = initialize_vector_store(provider)
    monkeypatch.setattr(provider, "embed_texts", lambda texts: vectors)
    with pytest.raises(RuntimeError, match=message):
        store.index_chunks([make_chunk("chunk-1", "First"), make_chunk("chunk-2", "Second")])
    assert store.collection.count() == 0


def test_empty_chunk_list_is_noop(monkeypatch):
    provider = DeterministicEmbedding()
    store = initialize_vector_store(provider)
    def forbidden(texts):
        raise AssertionError("Empty indexing must not call embedding provider")
    monkeypatch.setattr(provider, "embed_texts", forbidden)
    assert store.index_chunks([]) == 0
    assert store.collection.count() == 0


@pytest.mark.parametrize("stage", ["embedding", "storage"])
def test_index_failure_cannot_report_success(monkeypatch, stage):
    provider = DeterministicEmbedding()
    store = initialize_vector_store(provider)
    def fail(*args, **kwargs):
        raise RuntimeError("test dependency failed")
    if stage == "embedding":
        monkeypatch.setattr(provider, "embed_texts", fail)
    else:
        monkeypatch.setattr(store.collection, "upsert", fail)
    with pytest.raises(RuntimeError, match="dependency failed"):
        store.index_chunks([make_chunk("chunk-1", "Knowledge")])
    assert store.collection.count() == 0
