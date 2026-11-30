"""Real local storage/scheduler smoke tests, with only inference replaced."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from crewai import Agent

from app.crew import CrewRAGWorkflow
from app.ingestion import create_chunks
from app.llm import ABSTENTION_MESSAGE, answer_from_retrieved_chunks
from app.observability import MockObservability, LangfuseObservability
from app.retrieval import RetrievedChunk, RetrievalError
from app.ui import index_uploaded_file

pytestmark = pytest.mark.integration


@pytest.mark.smoke
@pytest.mark.integration
@pytest.mark.parametrize("question,answered", [
    ("What does MLflow Tracking record?", True),
    ("What is the capital of Australia?", False),
])
def test_real_crew_scheduler_smoke(monkeypatch, store, sample_document, llm, question, answered):
    _, chunks = create_chunks(sample_document, chunk_size=500, chunk_overlap=50)
    assert store.index_chunks(chunks) == len(chunks)
    original_metadata = {
        chunk.chunk_id: (chunk.source_filename, chunk.text, chunk.document_type)
        for chunk in chunks
    }
    observability = MockObservability()
    workflow = CrewRAGWorkflow(store, llm, observability=observability)
    events = []
    search = store.search

    def tracked_search(*args, **kwargs):
        events.append("search")
        return search(*args, **kwargs)

    monkeypatch.setattr(store, "search", tracked_search)

    def execute_task(agent, task, context=None, tools=None):
        if agent.role == workflow.researcher_agent.role:
            assert not events
            events.append("retriever")
            payload = agent.tools[0]._run(question)
            workflow.state["test_payload"] = payload
            return payload
        events.append("verifier")
        assert task.context == [workflow.retrieval_task]
        assert workflow.state["test_payload"] in context
        evidence = json.loads(workflow.state["test_payload"])
        assert evidence
        for chunk in evidence:
            metadata = chunk["metadata"]
            assert original_metadata[metadata["chunk_id"]] == (
                metadata["source_filename"], chunk["text"], metadata["document_type"]
            )
        return agent.tools[0]._run(question)

    monkeypatch.setattr(Agent, "execute_task", execute_task)
    result = workflow.run(question)
    # No extra retrieval or generation after Crew has finished its tasks.
    assert events == ["retriever", "search", "verifier"]
    assert workflow.state["retriever_task_executed"]
    assert workflow.state["answer_task_executed"]
    assert len(llm.calls) == int(answered)
    assert observability.traces[0]["status"] == "success"
    if answered:
        assert result.answer.answer.startswith("MLflow Tracking records parameters, metrics, and artifacts.")
        assert result.answer.citations
        for citation in result.answer.citations:
            assert citation.chunk_id in original_metadata
            assert citation.source_filename == original_metadata[citation.chunk_id][0]
            assert citation.source_filename in result.answer.answer
            assert citation.chunk_id in result.answer.answer
        assert "Do not use general pretrained knowledge" in llm.calls[0][0]
    else:
        assert result.answer.answer == ABSTENTION_MESSAGE
        assert result.answer.sources == result.answer.citations == ()


def test_crew_cannot_succeed_when_agents_skip_tools(monkeypatch, store, llm):
    workflow = CrewRAGWorkflow(store, llm, observability=MockObservability())
    monkeypatch.setattr(Agent, "execute_task", lambda *args, **kwargs: "Unsupported agent text")
    with pytest.raises(RuntimeError, match="required.*tools"):
        workflow.run("What does MLflow Tracking record?")
    assert not llm.calls


@pytest.mark.integration
def test_upload_preserves_original_filename_in_real_storage(store):
    uploaded = SimpleNamespace(name="course_notes.txt", getvalue=lambda: b"MLflow Tracking records metrics.")
    result = index_uploaded_file(uploaded, store)
    records = store.collection.get(include=["metadatas", "documents"])
    assert result.chunk_count == len(records["ids"]) == 1
    assert records["metadatas"][0]["source_filename"] == "course_notes.txt"
    assert records["metadatas"][0]["chunk_id"] == records["ids"][0]


@pytest.mark.parametrize("stage", ["count", "embed_query", "query"])
def test_all_retrieval_dependency_failures_are_controlled(monkeypatch, store, sample_document, stage):
    store.index_document(sample_document)
    target = store.embedding_provider if stage == "embed_query" else store.collection
    monkeypatch.setattr(target, stage, Mock(side_effect=RuntimeError("dependency unavailable")))
    with pytest.raises(RetrievalError):
        store.search("What does MLflow Tracking record?")


@pytest.mark.parametrize("response", [
    "MLflow Tracking records metrics.\nSources:\n- invented.txt [chunk_id=made-up]",
    "MLflow Tracking records metrics. [invented.txt, chunk_id=made-up]",
])
def test_fabricated_multiline_and_inline_citations_never_escape(response):
    provider = SimpleNamespace(generate=Mock(return_value=response))
    chunk = RetrievedChunk("MLflow Tracking records metrics.", {
        "source_filename": "real.txt", "chunk_id": "real-1", "document_type": "txt"
    }, 0.1)
    result = answer_from_retrieved_chunks(provider, "What does MLflow record?", [chunk])
    assert "invented.txt" not in result.answer
    assert "made-up" not in result.answer
    assert all(c.chunk_id == "real-1" for c in result.citations)


def test_insufficient_close_evidence_honors_llm_abstention():
    provider = SimpleNamespace(generate=Mock(return_value=ABSTENTION_MESSAGE))
    chunk = RetrievedChunk("MLflow Tracking records metrics.", {
        "source_filename": "real.txt", "chunk_id": "real-1", "document_type": "txt"
    }, 0.1)
    result = answer_from_retrieved_chunks(provider, "Which year was MLflow created?", [chunk])
    provider.generate.assert_called_once()
    assert result.answer == ABSTENTION_MESSAGE
    assert result.sources == result.citations == ()


@pytest.mark.parametrize("chunks", [[], [RetrievedChunk("Weak", {}, 0.99)]])
def test_no_sufficient_evidence_never_calls_provider(chunks):
    provider = SimpleNamespace(generate=Mock(side_effect=AssertionError("must not run")))
    result = answer_from_retrieved_chunks(provider, "Unsupported?", chunks)
    assert result.answer == ABSTENTION_MESSAGE
    assert result.sources == result.citations == ()
    provider.generate.assert_not_called()


def test_degraded_langfuse_keeps_workflow_answer(monkeypatch, store, sample_document, llm):
    store.index_document(sample_document)
    broken_client = SimpleNamespace(
        create_trace_id=Mock(side_effect=RuntimeError("offline")),
        start_as_current_observation=Mock(side_effect=RuntimeError("offline")),
        flush=Mock(side_effect=RuntimeError("offline")),
    )
    workflow = CrewRAGWorkflow(store, llm, observability=LangfuseObservability(
        True, "test-public", "test-secret", None, broken_client
    ))
    question = "What does MLflow Tracking record?"
    monkeypatch.setattr(Agent, "execute_task", lambda agent, *a, **kw: agent.tools[0]._run(question))
    result = workflow.run(question)
    assert result.answer.citations
    assert result.answer.answer.startswith("MLflow Tracking records")


@pytest.mark.parametrize("stage", ["retrieval", "generation"])
def test_workflow_dependency_failure_has_no_fabricated_answer(monkeypatch, store, sample_document, llm, stage):
    store.index_document(sample_document)
    observer = MockObservability()
    workflow = CrewRAGWorkflow(store, llm, observability=observer)
    question = "What does MLflow Tracking record?"
    if stage == "retrieval":
        monkeypatch.setattr(store, "search", Mock(side_effect=RetrievalError("unavailable")))
    else:
        monkeypatch.setattr(llm, "generate", Mock(side_effect=RuntimeError("unavailable")))
    monkeypatch.setattr(Agent, "execute_task", lambda agent, *a, **kw: agent.tools[0]._run(question))
    with pytest.raises(RuntimeError):
        workflow.run(question)
    assert "grounded_answer" not in workflow.state
    assert observer.traces[0]["status"] == "error"
