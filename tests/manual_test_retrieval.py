"""Manual demonstration of basic question-to-ChromaDB chunk retrieval."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

project_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_root))

from app.embeddings import SentenceTransformerEmbedding
from app.retrieval import initialize_vector_store, retrieve_top_k


def print_question(store, question: str) -> None:
    print(f"Question: {question}")
    results = retrieve_top_k(store, question, top_k=3)

    for index, result in enumerate(results, start=1):
        print("-" * 45)
        print(f"Result {index}")
        print(f"Retrieved text: {result.text}")
        print(f"Source filename: {result.metadata.get('source_filename')}")
        print(f"Chunk ID: {result.metadata.get('chunk_id')}")
        print(f"Distance: {result.distance:.6f}")


def main() -> None:
    sample_path = project_root / "data" / "sample-knowledge" / "retrieval_sample.txt"

    print("Basic ChromaDB retrieval demonstration")
    print("=" * 45)

    embedding = SentenceTransformerEmbedding()
    print(f"Embedding model: {embedding.model_name}")

    with TemporaryDirectory(prefix="rag-retrieval-demo-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="retrieval_demo",
        )
        indexed = store.index_document(sample_path, chunk_size=500, chunk_overlap=50)
        print(f"Indexed chunks: {indexed}")

        print_question(store, "What does MLflow Tracking record?")
        print_question(store, "How do I cook pasta?")


if __name__ == "__main__":
    main()
