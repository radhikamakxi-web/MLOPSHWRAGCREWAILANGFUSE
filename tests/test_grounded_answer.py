from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from tests.fakes import FixtureEmbedding
from app.llm import (
    ABSTENTION_MESSAGE,
    FakeLLMProvider,
    OllamaProvider,
    SYSTEM_PROMPT,
    answer_question,
    build_context,
    build_citations,
    format_citations,
)
from app.retrieval import initialize_vector_store, RetrievedChunk


SAMPLE_DOCUMENT = Path(__file__).resolve().parents[1] / "data" / "sample-knowledge" / "retrieval_sample.txt"


@pytest.mark.integration
def test_answerable_question_uses_retrieved_context() -> None:
    embedding = FixtureEmbedding()

    with TemporaryDirectory(prefix="rag-answer-test-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="answerable_grounded_test",
        )
        store.index_document(SAMPLE_DOCUMENT, chunk_size=500, chunk_overlap=50)

        result = answer_question(
            store=store,
            provider=FakeLLMProvider(),
            question="What does MLflow Tracking record?",
            top_k=3,
        )

        assert result.answer.startswith("MLflow Tracking records")
        assert "Sources:" in result.answer
        assert result.retrieved_chunks
        assert result.sources
        assert all(source["source_filename"] == "retrieval_sample.txt" for source in result.sources)
        assert result.citations
        assert all(citation.source_filename == "retrieval_sample.txt" for citation in result.citations)
        assert all(citation.chunk_id for citation in result.citations)


def test_ollama_http_contract_and_usage_without_live_service(monkeypatch):
    import json
    from unittest.mock import MagicMock

    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps({
        "message": {"content": " Evidence-only answer. "},
        "prompt_eval_count": 12, "eval_count": 5,
    }).encode()
    provider = OllamaProvider(timeout_seconds=7)

    def urlopen(req, timeout):
        assert req.full_url == "http://127.0.0.1:11434/api/chat"
        assert timeout == 7
        payload = json.loads(req.data)
        assert payload["stream"] is False
        assert payload["options"]["temperature"] == 0
        assert payload["messages"] == [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "Supplied evidence"},
        ]
        return response

    monkeypatch.setattr("app.llm.request.urlopen", urlopen)
    assert provider.generate(SYSTEM_PROMPT, "Supplied evidence") == "Evidence-only answer."
    assert provider.last_usage_details == {"input": 12, "output": 5}


@pytest.mark.parametrize("body", [{}, {"message": {"content": "   "}}])
def test_empty_model_output_is_controlled(monkeypatch, body):
    import json
    from unittest.mock import MagicMock
    response = MagicMock()
    response.__enter__.return_value.read.return_value = json.dumps(body).encode()
    monkeypatch.setattr("app.llm.request.urlopen", lambda *a, **kw: response)
    with pytest.raises(RuntimeError, match="empty answer"):
        OllamaProvider().generate("system", "context")


@pytest.mark.integration
def test_unanswerable_question_abstains_without_calling_llm() -> None:
    embedding = FixtureEmbedding()

    class ShouldNotBeCalled:
        model_name = "unused"

        def generate(self, system_prompt: str, user_prompt: str) -> str:
            raise AssertionError("LLM should not run when evidence is insufficient")

    with TemporaryDirectory(prefix="rag-abstention-test-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="abstention_grounded_test",
        )
        store.index_document(SAMPLE_DOCUMENT, chunk_size=500, chunk_overlap=50)

        result = answer_question(
            store=store,
            provider=ShouldNotBeCalled(),
            question="What is the capital of Australia?",
            top_k=3,
        )

        assert result.answer == ABSTENTION_MESSAGE
        assert result.sources == ()


@pytest.mark.integration
def test_empty_question_is_rejected() -> None:
    embedding = FixtureEmbedding()

    with TemporaryDirectory(prefix="rag-answer-validation-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
        )

        with pytest.raises(ValueError, match="Question"):
            answer_question(store, FakeLLMProvider(), "   ")


def test_context_includes_only_retrieved_text_and_metadata() -> None:
    chunk = RetrievedChunk(
        text="MLflow Tracking records parameters and metrics.",
        metadata={"source_filename": "retrieval_sample.txt", "chunk_id": "chunk-123"},
        distance=0.25,
    )

    context = build_context([chunk])

    assert "MLflow Tracking records parameters and metrics." in context
    assert "retrieval_sample.txt" in context
    assert "chunk-123" in context
    assert "invented-source.txt" not in context


def test_system_prompt_forbids_pretrained_knowledge_and_requires_abstention() -> None:
    assert "only the supplied retrieved context" in SYSTEM_PROMPT
    assert "Do not use general pretrained knowledge" in SYSTEM_PROMPT
    assert ABSTENTION_MESSAGE in SYSTEM_PROMPT


def test_ollama_connection_failure_is_controlled(monkeypatch: pytest.MonkeyPatch) -> None:
    provider = OllamaProvider(model_name="llama3.2:3b")

    def fail_urlopen(request_obj, timeout):
        raise RuntimeError("simulated Ollama unavailable")

    monkeypatch.setattr("app.llm.request.urlopen", fail_urlopen)

    with pytest.raises(RuntimeError, match="Could not connect to Ollama"):
        provider.generate("system", "user")


def test_ollama_provider_configuration_is_provider_neutral() -> None:
    provider = OllamaProvider(model_name="llama3.2:3b", host="http://127.0.0.1:11434")

    assert provider.model_name == "llama3.2:3b"
    assert provider.host == "http://127.0.0.1:11434"


@pytest.mark.integration
def test_empty_retrieval_causes_abstention() -> None:
    embedding = FixtureEmbedding()

    with TemporaryDirectory(prefix="rag-empty-retrieval-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="empty_retrieval_answer_test",
        )

        result = answer_question(
            store=store,
            provider=FakeLLMProvider(),
            question="What does MLflow Tracking record?",
            top_k=3,
        )

        assert result.answer == ABSTENTION_MESSAGE
        assert result.citations == ()
        assert result.sources == ()


class FabricatedCitationProvider:
    model_name = "fabricated-citation-fake"

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        return (
            "MLflow Tracking records parameters and metrics.\n"
            "Sources: fake.txt [chunk_id=fake-999]"
        )


@pytest.mark.integration
def test_fabricated_llm_citations_are_removed() -> None:
    embedding = FixtureEmbedding()

    with TemporaryDirectory(prefix="rag-citation-verifier-") as directory:
        store = initialize_vector_store(
            embedding_provider=embedding,
            persist_directory=directory,
            collection_name="citation_verifier_test",
        )
        store.index_document(SAMPLE_DOCUMENT, chunk_size=500, chunk_overlap=50)

        result = answer_question(
            store=store,
            provider=FabricatedCitationProvider(),
            question="What does MLflow Tracking record?",
            top_k=3,
        )

        assert "fake.txt" not in result.answer
        assert "fake-999" not in result.answer
        assert all(citation.source_filename == "retrieval_sample.txt" for citation in result.citations)
