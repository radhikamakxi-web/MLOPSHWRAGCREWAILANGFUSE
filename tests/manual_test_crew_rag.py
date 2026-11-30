"""Manual sequential CrewAI RAG verification using existing retrieval and Ollama."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

project_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_root))

from app.crew import CrewRAGWorkflow
from app.embeddings import SentenceTransformerEmbedding
from app.llm import OllamaProvider
from app.retrieval import initialize_vector_store


def main() -> None:
    sample_path = project_root / "data" / "sample-knowledge" / "retrieval_sample.txt"
    embedding = SentenceTransformerEmbedding()
    llm = OllamaProvider(model_name="llama3.2:3b")

    with TemporaryDirectory(prefix="crew-rag-manual-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="crew_rag_manual",
        )
        store.index_document(sample_path, chunk_size=500, chunk_overlap=50)

        workflow = CrewRAGWorkflow(
            store=store,
            llm_provider=llm,
            top_k=3,
            crew_llm="ollama/llama3.2:3b",
        )

        for question in (
            "What does MLflow Tracking record?",
            "What is the capital of Australia?",
        ):
            result = workflow.run(question)

            print("=" * 60)
            print(f"Agent count: {len(workflow.crew.agents)}")
            print(f"Execution process: {workflow.crew.process}")
            print("Retriever/Researcher Agent")
            print(f"Task executed: {workflow.state.get('retriever_task_executed', False)}")
            print(f"Tool executed: {workflow.state.get('retriever_executed', False)}")
            print(f"Question: {question}")
            print("Retrieved evidence:")
            for index, chunk in enumerate(result.retrieved_chunks, start=1):
                print(f"  [{index}] {chunk.text}")
                print(f"      source_filename={chunk.metadata.get('source_filename')}")
                print(f"      chunk_id={chunk.metadata.get('chunk_id')}")

            print("Answer/Verifier Agent")
            print(f"Task executed: {workflow.state.get('answer_task_executed', False)}")
            print(f"Tool executed: {workflow.state.get('answer_verifier_executed', False)}")
            print(f"Grounded answer: {result.answer.answer}")
            print("Citations:")
            if result.answer.citations:
                for citation in result.answer.citations:
                    print(
                        f"  {citation.source_filename} "
                        f"[chunk_id={citation.chunk_id}]"
                    )
            else:
                print("  None")


if __name__ == "__main__":
    main()
