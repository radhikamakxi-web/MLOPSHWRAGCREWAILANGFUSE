"""Manual verification of embeddings and ChromaDB chunk storage only."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

project_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_root))

from app.embeddings import SentenceTransformerEmbedding
from app.ingestion import create_chunks
from app.retrieval import initialize_vector_store


def main() -> None:
    sample_path = project_root / "data" / "sample-knowledge" / "mlflow_sample.txt"

    print("Embedding and ChromaDB manual verification")
    print("=" * 45)

    _, chunks = create_chunks(sample_path, chunk_size=500, chunk_overlap=50)
    print(f"Number of chunks: {len(chunks)}")

    provider = SentenceTransformerEmbedding()
    embeddings = provider.embed_texts([chunk.text for chunk in chunks])
    print(f"Embedding model: {provider.model_name}")
    print(f"Embedding dimension: {len(embeddings[0])}")
    print(f"Number of embeddings: {len(embeddings)}")

    with TemporaryDirectory(prefix="rag-vector-test-") as temp_directory:
        vector_store = initialize_vector_store(
            embedding_provider=provider,
            persist_directory=temp_directory,
            collection_name="manual_verification",
        )

        indexed = vector_store.index_chunks(chunks)
        print(f"Records stored: {indexed}")

        stored = vector_store.collection.get(include=["documents", "metadatas"])
        stored_ids = stored.get("ids") or []
        stored_documents = stored.get("documents") or []
        stored_metadatas = stored.get("metadatas") or []

        for record_index, (chunk_id, document, metadata) in enumerate(
            zip(stored_ids, stored_documents, stored_metadatas),
            start=1,
        ):
            print("-" * 45)
            print(f"Record {record_index}")
            print(f"Source filename survived storage: {metadata.get('source_filename')}")
            print(f"Chunk ID survived storage: {metadata.get('chunk_id')}")
            print(f"Stored Chroma ID: {chunk_id}")
            print(f"Document type: {metadata.get('document_type')}")
            print(f"Chunk index: {metadata.get('chunk_index')}")
            print(f"Text: {document[:200]}")


if __name__ == "__main__":
    main()
