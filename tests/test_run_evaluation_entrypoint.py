"""Offline tests of canonical evaluation export; never call a live pipeline."""
from hashlib import sha256
import json
from unittest.mock import Mock

import pytest

from evaluation import run
from evaluation import run_evaluation as entrypoint


def make_record(outcome, question_id="q1"):
    question = {"id": question_id, "question": "Recorded question?", "type": "answerable"}
    record = run.error_record(question, outcome, "test_error" if outcome == "error" else None)
    record["latency_seconds"] = 1.25
    record["answer"] = "Recorded response" if outcome in {"answered", "abstained"} else None
    record["retrieved_chunks"] = [{"text": "Recorded evidence", "metadata": {"source_filename": "known.txt", "chunk_id": "c1"}, "distance": 0.2}] * 2
    record["citations"] = [{"source_filename": "known.txt", "chunk_id": "c1"}] if outcome == "answered" else []
    record["retriever_executed"] = True
    record["metrics"] = run.structural_metrics(record, {"expected_sources": ["known.txt"]})
    return record


def save_run(destination, records):
    directory = destination / "runs" / "test-run"
    directory.mkdir(parents=True)
    (directory / "results.jsonl").write_text("".join(json.dumps(row) + "\n" for row in records))
    run.write_json(directory / "summary.json", run.summarize(records))
    run.write_json(directory / "manifest.json", {"mode": "test-only"})
    return directory


@pytest.mark.parametrize("outcome,abstained", [
    ("answered", False), ("abstained", True), ("error", None), ("timeout", None), ("blocked", None),
])
def test_publish_preserves_actual_outputs_and_unavailable_states(tmp_path, outcome, abstained):
    original = make_record(outcome)
    directory = save_run(tmp_path, [original])
    raw_before = (directory / "results.jsonl").read_bytes()
    summary = entrypoint.publish_results(directory, tmp_path, ["q1"])
    payload = (tmp_path / "results.jsonl").read_bytes()
    row = json.loads(payload)
    assert row["abstained"] is abstained
    assert row["retrieved_sources"] == ["known.txt"]
    for key, value in original.items():
        assert row[key] == value
    assert summary["results_sha256"] == sha256(payload).hexdigest()
    assert summary["source_run"] == "runs/test-run"
    assert summary["manifest_path"] == "runs/test-run/manifest.json"
    assert summary["structural_metrics"] == run.summarize([original])["structural_metrics"]
    precision = summary["structural_metrics"]["citation_metadata_precision"]["mean"]
    assert precision == (1.0 if outcome == "answered" else None)
    assert (directory / "results.jsonl").read_bytes() == raw_before


@pytest.mark.parametrize("ids", [["q2"], ["q1", "q2"]])
def test_missing_or_mismatched_ids_do_not_replace_existing_outputs(tmp_path, ids):
    directory = save_run(tmp_path, [make_record("error")])
    (tmp_path / "results.jsonl").write_text("previous results")
    (tmp_path / "summary.json").write_text("previous summary")
    with pytest.raises(ValueError, match="every dataset question"):
        entrypoint.publish_results(directory, tmp_path, ids)
    assert (tmp_path / "results.jsonl").read_text() == "previous results"
    assert (tmp_path / "summary.json").read_text() == "previous summary"


def test_inconsistent_summary_is_not_published(tmp_path):
    directory = save_run(tmp_path, [make_record("error")])
    run.write_json(directory / "summary.json", {"total_questions": 999})
    with pytest.raises(ValueError, match="summary"):
        entrypoint.publish_results(directory, tmp_path, ["q1"])
    assert not (tmp_path / "results.jsonl").exists()


def test_main_delegates_once_to_existing_evaluator_without_tuning(monkeypatch, tmp_path):
    questions = [{"id": "q1", "question": "Recorded question?", "type": "answerable"}]
    monkeypatch.setattr(run, "DATA", tmp_path)
    monkeypatch.setattr(run, "load_dataset", lambda: (questions, {}))

    def fake_run(directory):
        directory.mkdir(parents=True)
        records = [make_record("error")]
        (directory / "results.jsonl").write_text(json.dumps(records[0]) + "\n")
        run.write_json(directory / "summary.json", run.summarize(records))
        run.write_json(directory / "manifest.json", {"mode": "test-only"})
        return 1

    evaluator = Mock(side_effect=fake_run)
    monkeypatch.setattr(run, "run_evaluation", evaluator)
    assert entrypoint.main() == 1
    evaluator.assert_called_once()
    assert evaluator.call_args.kwargs == {}
    assert (tmp_path / "results.jsonl").is_file()
    assert json.loads((tmp_path / "summary.json").read_text())["outcomes"]["error"] == 1
