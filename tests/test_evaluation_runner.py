"""Offline tests of evaluation accounting, not fabricated live evaluation results."""
import inspect
import json
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from evaluation import run
from app.llm import ABSTENTION_MESSAGE, Citation, GroundedAnswer, OllamaProvider
from app.retrieval import RetrievedChunk, VectorStore

QUESTION = {"id": "q1", "question": "What does tracking record?", "type": "answerable"}
GOLD = {"id": "q1", "expected_sources": ["known.txt"], "expected_answer_points": ["Tracks metrics."],
        "supporting_evidence": [{"source_filename": "known.txt", "quote": "Tracks metrics."}]}
CHUNK = RetrievedChunk("Tracks metrics.", {"source_filename": "known.txt", "chunk_id": "c1"}, 0.1)


def workflow_result(answer="Tracks metrics.", citations=None):
    citations = (Citation("known.txt", "c1", "txt"),) if citations is None else citations
    answer = GroundedAnswer(QUESTION["question"], answer, (CHUNK,), (CHUNK.metadata,), citations)
    return SimpleNamespace(answer=answer, retrieved_chunks=(CHUNK,))


def fake_workflow(result=None, error=None):
    return SimpleNamespace(
        run=Mock(return_value=result or workflow_result(), side_effect=error),
        state={"retriever_executed": True, "answer_verifier_executed": True,
               "retrieved_chunks": (CHUNK,), "observability_context": SimpleNamespace(request_id="r1", root=None)},
    )


def test_reference_answers_are_not_sent_to_workflow():
    workflow = fake_workflow()
    record = run.evaluate_question(workflow, QUESTION)
    workflow.run.assert_called_once_with(QUESTION["question"])
    assert record["answer"] == "Tracks metrics."
    assert record["outcome"] == "answered"
    assert record["latency_seconds"] >= 0
    assert "expected" not in record
    assert record["request_id"] == "r1"
    assert record["trace_id"] is None
    assert record["token_usage"] is None


def test_structural_scores_do_not_claim_semantic_quality():
    record = run.evaluate_question(fake_workflow(), QUESTION)
    scores = run.structural_metrics(record, GOLD)
    assert scores["expected_source_recall"] == 1
    assert scores["exact_evidence_quote_coverage"] == 1
    assert scores["citation_metadata_precision"] == 1
    assert scores["response_behavior_matches_category"] is True
    assert scores["semantic_correctness"] is None
    assert scores["faithfulness"] is None
    assert scores["human_or_judge_score"] is None


def test_fabricated_citation_fails_membership_check():
    record = run.evaluate_question(fake_workflow(workflow_result(citations=(Citation("fake.txt", "fake", "txt"),))), QUESTION)
    scores = run.structural_metrics(record, GOLD)
    assert scores["citation_metadata_precision"] == 0
    assert scores["response_behavior_matches_category"] is False


def test_unanswerable_abstention_has_no_irrelevant_retrieval_denominator():
    question = {**QUESTION, "type": "unanswerable"}
    record = run.evaluate_question(fake_workflow(workflow_result(ABSTENTION_MESSAGE, ())), question)
    metrics = run.structural_metrics(record, {"expected_sources": [], "supporting_evidence": []})
    assert record["outcome"] == "abstained"
    assert metrics["response_behavior_matches_category"] is True
    assert metrics["expected_source_recall"] is None
    assert metrics["citation_metadata_precision"] is None


def test_error_is_not_abstention_and_does_not_expose_exception_secrets():
    workflow = fake_workflow(error=RuntimeError("sensitive-test-value"))
    question = {**QUESTION, "type": "unanswerable"}
    record = run.evaluate_question(workflow, question)
    assert record["outcome"] == "error"
    assert record["answer"] is None
    assert record["error_code"] == "RuntimeError"
    assert "sensitive-test-value" not in json.dumps(record)
    scores = run.structural_metrics(record, {"expected_sources": []})
    assert scores["response_behavior_matches_category"] is False


def test_partial_retrieval_is_preserved_without_retrieving_again():
    workflow = fake_workflow(error=RuntimeError("CrewAI did not execute the required RAG tools."))
    record = run.evaluate_question(workflow, QUESTION)
    assert record["error_code"] == "required_tools_not_executed"
    assert record["retrieved_chunks"][0]["metadata"]["chunk_id"] == "c1"
    assert record["citations"] == []
    workflow.run.assert_called_once()


def test_missing_retrieval_is_unavailable_not_zero():
    workflow = fake_workflow(error=RuntimeError())
    workflow.state["retrieved_chunks"] = ()
    record = run.evaluate_question(workflow, QUESTION)
    assert run.structural_metrics(record, GOLD)["expected_source_recall"] is None


def test_process_timeout_is_recorded_without_retry(monkeypatch, tmp_path):
    launch = Mock(side_effect=subprocess.TimeoutExpired("worker", 300))
    monkeypatch.setattr(run.subprocess, "run", launch)
    record = run.run_process(QUESTION, tmp_path, tmp_path / "q1.json", 300)
    assert record["outcome"] == "timeout"
    assert record["answer"] is None
    launch.assert_called_once()
    assert launch.call_args.kwargs["timeout"] == 300


def test_worker_failure_is_preserved(monkeypatch, tmp_path):
    monkeypatch.setattr(run.subprocess, "run", Mock(return_value=SimpleNamespace(returncode=1)))
    record = run.run_process(QUESTION, tmp_path, tmp_path / "absent.json", 300)
    assert record["outcome"] == "error"
    assert record["error_code"] == "worker_failed"


def test_summary_keeps_failures_and_null_denominators():
    completed = run.evaluate_question(fake_workflow(), QUESTION)
    failed = run.error_record({**QUESTION, "id": "q2"}, "blocked", "setup")
    for record in (completed, failed):
        record["metrics"] = run.structural_metrics(record, GOLD)
    summary = run.summarize([completed, failed])
    assert summary["total_questions"] == 2
    assert summary["outcomes"]["blocked"] == 1
    assert summary["structural_metrics"]["response_behavior_matches_category"]["mean"] == 0.5
    assert summary["structural_metrics"]["expected_source_recall"]["measured_questions"] == 1
    assert "semantic_correctness" in summary["not_measured"]


def test_inputs_and_manifest_hashes_cover_app_dataset_and_corpus():
    questions, expected = run.load_dataset()
    assert len(questions) == len(expected) == 5
    hashes = run.input_hashes()
    assert {"app/crew.py", "app/llm.py", "app/ui.py", "evaluation/questions.jsonl",
            "evaluation/expected_answers.jsonl", "data/sample-knowledge/mlflow_sample.txt"} <= set(hashes)
    assert all(len(value) == 64 for value in hashes.values())
    assert not any(".env" in path for path in hashes)


def test_backend_defaults_match_current_ui_without_live_inference(monkeypatch):
    # Guard against accidentally evaluating API defaults that differ from the UI.
    from app import ui
    from app.crew import CrewRAGWorkflow
    llm_factory = ui.get_llm_provider.__wrapped__
    capture = Mock(return_value="workflow")
    store = Mock()
    monkeypatch.setattr(ui, "CrewRAGWorkflow", capture)
    monkeypatch.setattr(ui, "get_vector_store", lambda: store)
    monkeypatch.setattr(ui, "get_llm_provider", lambda: "llm")
    monkeypatch.setattr(ui, "get_observability", lambda: "observer")
    assert ui.get_crew_workflow.__wrapped__() == "workflow"
    defaults = inspect.signature(CrewRAGWorkflow).parameters
    assert capture.call_args.kwargs["top_k"] == defaults["top_k"].default
    assert capture.call_args.kwargs["crew_llm"] == defaults["crew_llm"].default
    capture_llm = Mock(return_value="llm")
    monkeypatch.setattr(ui, "OllamaProvider", capture_llm)
    llm_factory()
    assert capture_llm.call_args.kwargs["model_name"] == inspect.signature(OllamaProvider).parameters["model_name"].default
    capture_embedding = Mock()
    monkeypatch.setattr(ui, "SentenceTransformerEmbedding", capture_embedding)
    ui.get_embedding_provider.__wrapped__()
    capture_embedding.assert_called_once_with()
    store.index_document.return_value = 1
    ui.index_uploaded_file(SimpleNamespace(name="safe.txt", getvalue=lambda: b"knowledge"), store)
    default_index = inspect.signature(VectorStore.index_document).parameters
    assert store.index_document.call_args.kwargs == {name: default_index[name].default for name in ("chunk_size", "chunk_overlap")}


def test_setup_failure_creates_records_for_every_question_without_retries(monkeypatch, tmp_path):
    monkeypatch.setattr(run, "make_components", Mock(side_effect=RuntimeError("private diagnostic")))
    process = Mock(side_effect=AssertionError("must not run when indexing failed"))
    monkeypatch.setattr(run, "run_process", process)
    output = tmp_path / "run"
    assert run.run_evaluation(output) == 1
    results = [json.loads(line) for line in (output / "results.jsonl").read_text().splitlines()]
    assert len(results) == 5
    assert all(r["outcome"] == "blocked" for r in results)
    assert "private diagnostic" not in (output / "manifest.json").read_text()
    assert json.loads((output / "manifest.json").read_text())["inputs_unchanged"] is True
    process.assert_not_called()
    with pytest.raises(FileExistsError):
        run.run_evaluation(output)
