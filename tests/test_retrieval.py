from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from tests.fakes import FixtureEmbedding
from app.retrieval import RetrievalError, initialize_vector_store, retrieve_top_k

pytestmark = pytest.mark.integration


SAMPLE_DOCUMENT = Path(__file__).resolve().parents[1] / "data" / "sample-knowledge" / "retrieval_sample.txt"


def test_answerable_question_returns_relevant_chunk() -> None:
    embedding = FixtureEmbedding()

    with TemporaryDirectory(prefix="rag-retrieval-test-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="answerable_retrieval_test",
        )
        store.index_document(SAMPLE_DOCUMENT, chunk_size=500, chunk_overlap=50)

        results = retrieve_top_k(store, "What does MLflow Tracking record?", top_k=3)

        assert results
        assert any("MLflow Tracking" in result.text for result in results)
        assert all(result.metadata["source_filename"] == "retrieval_sample.txt" for result in results)
        assert all(result.metadata["chunk_id"] for result in results)
        assert all(isinstance(result.distance, float) for result in results)


def test_unrelated_question_returns_ranked_results_with_metadata() -> None:
    embedding = FixtureEmbedding()

    with TemporaryDirectory(prefix="rag-retrieval-test-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="unrelated_retrieval_test",
        )
        store.index_document(SAMPLE_DOCUMENT, chunk_size=500, chunk_overlap=50)

        results = retrieve_top_k(store, "How do I cook pasta?", top_k=2)

        assert len(results) == 2
        assert all(result.text for result in results)
        assert all(result.metadata["source_filename"] == "retrieval_sample.txt" for result in results)
        assert all(result.metadata["document_type"] == "txt" for result in results)
        assert all(result.metadata["chunk_id"] for result in results)


def test_top_k_is_bounded_by_available_records() -> None:
    embedding = FixtureEmbedding()

    with TemporaryDirectory(prefix="rag-retrieval-test-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="bounded_retrieval_test",
        )
        store.index_document(SAMPLE_DOCUMENT, chunk_size=500, chunk_overlap=50)

        results = retrieve_top_k(store, "What is MLflow Tracking?", top_k=100)

        assert len(results) == store.collection.count()


def test_chroma_query_failure_is_controlled() -> None:
    embedding = FixtureEmbedding()

    with TemporaryDirectory(prefix="rag-retrieval-error-test-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="retrieval_error_test",
        )
        store.collection.add(
            ids=["known-chunk-id"],
            embeddings=[[0.1] * 384],
            documents=["Known evidence text"],
            metadatas=[{"chunk_id": "known-chunk-id", "source_filename": "test.txt"}],
        )

        def fail_query(**kwargs):
            raise RuntimeError("simulated ChromaDB failure")

        store.collection.query = fail_query

        with pytest.raises(RetrievalError, match="similarity search failed"):
            retrieve_top_k(store, "What is known?", top_k=1)


def test_retrieved_results_contain_only_returned_chunk_ids() -> None:
    embedding = FixtureEmbedding()

    with TemporaryDirectory(prefix="rag-retrieval-citation-test-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="retrieval_citation_test",
        )
        store.index_document(SAMPLE_DOCUMENT, chunk_size=500, chunk_overlap=50)

        results = retrieve_top_k(store, "What does MLflow Tracking record?", top_k=2)

        stored_ids = set(store.collection.get(include=[])["ids"])
        assert all(result.metadata["chunk_id"] in stored_ids for result in results)
