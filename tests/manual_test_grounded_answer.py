"""Manual verification of grounded answer generation using Ollama and retrieval."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

project_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_root))

from app.embeddings import SentenceTransformerEmbedding
from app.llm import OllamaProvider, answer_question
from app.retrieval import initialize_vector_store


def main() -> None:
    sample_path = project_root / "data" / "sample-knowledge" / "retrieval_sample.txt"

    embedding = SentenceTransformerEmbedding()
    llm = OllamaProvider(model_name="llama3.2:3b")

    with TemporaryDirectory(prefix="rag-grounded-answer-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="grounded_answer_demo",
        )
        store.index_document(sample_path, chunk_size=500, chunk_overlap=50)

        for question in (
            "What does MLflow Tracking record?",
            "What is the capital of Australia?",
        ):
            result = answer_question(store, llm, question, top_k=3)

            print("=" * 60)
            print(f"Question: {result.question}")
            print("Retrieved chunks:")
            for index, chunk in enumerate(result.retrieved_chunks, start=1):
                print(f"  [{index}] {chunk.text}")
            print("Source metadata:")
            for metadata in result.sources:
                print(f"  {metadata}")
            print(f"Generated answer: {result.answer}")


if __name__ == "__main__":
    main()
