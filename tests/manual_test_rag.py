"""Manual end-to-end grounded RAG demonstration using existing components."""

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

    with TemporaryDirectory(prefix="manual-rag-") as temp_directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=temp_directory,
            collection_name="manual_rag",
        )
        indexed = store.index_document(sample_path, chunk_size=500, chunk_overlap=50)
        print(f"Indexed chunks: {indexed}")

        questions = (
            "What does MLflow Tracking record?",
            "What is the capital of Australia?",
        )

        for question in questions:
            result = answer_question(store, llm, question, top_k=3)

            print("=" * 60)
            print(f"Question:\n{question}")
            print("Retrieved chunks:")
            for index, chunk in enumerate(result.retrieved_chunks, start=1):
                print(f"  [{index}] {chunk.text}")

            print("Retrieved metadata:")
            for metadata in result.sources:
                print(
                    "  "
                    f"source filename: {metadata.get('source_filename')}; "
                    f"chunk ID: {metadata.get('chunk_id')}; "
                    f"document type: {metadata.get('document_type')}"
                )

            print(f"Generated answer:\n{result.answer}")

            print("Sources:")
            if result.sources:
                for metadata in result.sources:
                    print(
                        f"  {metadata.get('source_filename')} "
                        f"[{metadata.get('chunk_id')}]"
                    )
            else:
                print("  None")

            print("Citations:")
            if result.citations:
                for citation in result.citations:
                    suffix = f"; page {citation.page_number}" if citation.page_number is not None else ""
                    print(
                        f"  {citation.source_filename} "
                        f"[chunk_id={citation.chunk_id}{suffix}]"
                    )
            else:
                print("  None")


if __name__ == "__main__":
    main()
