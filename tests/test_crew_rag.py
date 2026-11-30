from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from crewai import Process

from app.crew import CrewRAGWorkflow
from tests.fakes import FixtureEmbedding
from app.llm import FakeLLMProvider
from app.retrieval import initialize_vector_store
from app.observability import MockObservability

pytestmark = pytest.mark.integration


SAMPLE_DOCUMENT = Path(__file__).resolve().parents[1] / "data" / "sample-knowledge" / "retrieval_sample.txt"


def create_workflow() -> tuple[CrewRAGWorkflow, TemporaryDirectory[str]]:
    embedding = FixtureEmbedding()
    directory = TemporaryDirectory(prefix="crew-rag-test-")
    store = initialize_vector_store(
        embedding_provider=embedding,
        persist_directory=directory.name,
        collection_name="crew_rag_test",
    )
    store.index_document(SAMPLE_DOCUMENT, chunk_size=500, chunk_overlap=50)
    workflow = CrewRAGWorkflow(
        store=store,
        llm_provider=FakeLLMProvider(),
        top_k=3,
    )
    return workflow, directory


def test_crew_has_exactly_two_agents_and_sequential_process() -> None:
    workflow, directory = create_workflow()
    try:
        assert workflow.crew.agents == [workflow.researcher_agent, workflow.answer_agent]
        assert len(workflow.crew.agents) == 2
        assert len(workflow.crew.tasks) == 2
        assert workflow.crew.process == Process.sequential
        assert workflow.researcher_agent.role == "Knowledge Retriever/Researcher Agent"
        assert workflow.answer_agent.role == "Grounded Answer/Verifier Agent"
    finally:
        directory.cleanup()


def test_researcher_and_answer_tools_preserve_evidence_and_citations() -> None:
    workflow, directory = create_workflow()
    try:
        question = "What does MLflow Tracking record?"

        retriever_tool = workflow.researcher_agent.tools[0]
        retriever_payload = retriever_tool._run(question)
        assert "retrieval_sample.txt" in retriever_payload
        assert "chunk_id" in retriever_payload

        answer_tool = workflow.answer_agent.tools[0]
        answer_text = answer_tool._run(question)

        assert answer_text.startswith("MLflow Tracking records")
        assert "retrieval_sample.txt" in answer_text
        assert "chunk_id=" in answer_text

        result = workflow.state["grounded_answer"]
        assert result.citations
        assert all(citation.source_filename == "retrieval_sample.txt" for citation in result.citations)
    finally:
        directory.cleanup()


def test_unsupported_question_abstains_without_fabricated_sources() -> None:
    workflow, directory = create_workflow()
    try:
        question = "What is the capital of Australia?"

        workflow.researcher_agent.tools[0]._run(question)
        answer_text = workflow.answer_agent.tools[0]._run(question)

        assert answer_text == "I could not find sufficient information in the uploaded knowledge to answer this question."
        result = workflow.state["grounded_answer"]
        assert result.sources == ()
        assert result.citations == ()
    finally:
        directory.cleanup()


def test_crewai_run_creates_mock_observability_around_retrieval_and_generation(monkeypatch) -> None:
    workflow, directory = create_workflow()
    mock_observability = MockObservability()
    workflow.observability = mock_observability

    # Keep the real Crew sequential scheduler, replacing only agent inference.
    def execute_task(agent, task, context=None, tools=None):
        return agent.tools[0]._run("What does MLflow Tracking record?")

    monkeypatch.setattr(type(workflow.researcher_agent), "execute_task", execute_task)

    try:
        result = workflow.run("What does MLflow Tracking record?")

        assert result.answer.answer.startswith("MLflow Tracking records")
        assert len(mock_observability.traces) == 1
        assert mock_observability.traces[0]["status"] == "success"
        assert {span["name"] for span in mock_observability.spans} >= {
            "retrieve-context",
            "crewai_sequential_workflow",
        }
        assert len(mock_observability.generations) >= 1
    finally:
        directory.cleanup()
