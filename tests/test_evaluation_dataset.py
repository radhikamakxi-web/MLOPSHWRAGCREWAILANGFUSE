"""Static dataset integrity only: no retrieval, models, scoring, or evaluation run.

Reference answer points are source excerpts for auditability, not a requirement
that future generated answers match their wording verbatim.
"""
from collections import Counter
import json
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data" / "sample-knowledge"
ABSTENTION = (
    "I could not find sufficient information in the uploaded knowledge "
    "to answer this question."
)


def read_records(filename):
    lines = (ROOT / "evaluation" / filename).read_text(encoding="utf-8").splitlines()
    assert lines and all(line.strip() for line in lines), "JSONL must not contain blank records"
    records = [json.loads(line) for line in lines]
    assert all(isinstance(record, dict) for record in records)
    return records


@pytest.fixture
def dataset():
    return read_records("questions.jsonl"), read_records("expected_answers.jsonl")


def test_question_schema_and_required_categories(dataset):
    questions, _ = dataset
    assert len(questions) >= 5
    for question in questions:
        assert set(question) == {"id", "question", "type"}
        assert isinstance(question["id"], str) and re.fullmatch(r"q[1-9][0-9]*", question["id"])
        assert isinstance(question["question"], str) and question["question"].strip()
        assert question["type"] in {"answerable", "unanswerable", "multi_context"}
    counts = Counter(question["type"] for question in questions)
    assert counts["answerable"] >= 3
    assert counts["unanswerable"] >= 1
    assert counts["multi_context"] >= 1


def test_unique_matching_stable_ids(dataset):
    questions, answers = dataset
    question_ids = [record["id"] for record in questions]
    answer_ids = [record["id"] for record in answers]
    assert len(set(question_ids)) == len(question_ids)
    assert len(set(answer_ids)) == len(answer_ids)
    assert set(question_ids) == set(answer_ids)
    assert {"q1", "q2", "q3", "q4", "q5"} <= set(question_ids)


def test_expected_answer_schema(dataset):
    _, answers = dataset
    for answer in answers:
        assert set(answer) == {"id", "expected_answer_points", "expected_sources", "supporting_evidence"}
        assert isinstance(answer["id"], str)
        points = answer["expected_answer_points"]
        assert isinstance(points, list) and points
        assert all(isinstance(point, str) and point.strip() for point in points)
        sources = answer["expected_sources"]
        assert isinstance(sources, list)
        assert all(isinstance(source, str) and source.strip() for source in sources)
        assert len(sources) == len(set(sources))
        assert isinstance(answer["supporting_evidence"], list)
        for evidence in answer["supporting_evidence"]:
            assert set(evidence) == {"source_filename", "quote"}
            assert all(isinstance(value, str) and value.strip() for value in evidence.values())


def test_expected_sources_exist_and_are_knowledge_documents(dataset):
    _, answers = dataset
    for answer in answers:
        for source in answer["expected_sources"]:
            assert Path(source).name == source
            assert Path(source).suffix.lower() in {".txt", ".pdf"}
            assert (CORPUS / source).is_file()
            assert (CORPUS / source).stat().st_size > 0


def test_every_supported_answer_point_has_actual_source_evidence(dataset):
    questions, answers = dataset
    types = {question["id"]: question["type"] for question in questions}
    for answer in answers:
        if types[answer["id"]] == "unanswerable":
            continue
        evidence = answer["supporting_evidence"]
        assert evidence
        assert {item["source_filename"] for item in evidence} == set(answer["expected_sources"])
        assert [item["quote"] for item in evidence] == answer["expected_answer_points"]
        for item in evidence:
            text = (CORPUS / item["source_filename"]).read_text(encoding="utf-8")
            assert item["quote"] in text, f"Source evidence changed for {answer['id']}"


def test_unanswerable_reference_requires_abstention_without_sources(dataset):
    questions, answers = dataset
    expected = {answer["id"]: answer for answer in answers}
    for question in questions:
        if question["type"] == "unanswerable":
            answer = expected[question["id"]]
            assert answer["expected_answer_points"] == [ABSTENTION]
            assert answer["expected_sources"] == []
            assert answer["supporting_evidence"] == []
    # Absence of release-year information was established by reading the corpus,
    # not by executing an LLM or assuming lexical checks prove semantic absence.


def test_multi_context_needs_distinct_existing_documents(dataset):
    questions, answers = dataset
    expected = {answer["id"]: answer for answer in answers}
    corpus = {path.name: path.read_text(encoding="utf-8") for path in CORPUS.glob("*.txt")}
    for question in questions:
        if question["type"] != "multi_context":
            continue
        answer = expected[question["id"]]
        assert len(answer["expected_sources"]) >= 2
        evidence = answer["supporting_evidence"]
        # Each required source contributes evidence absent from every other file.
        for source in answer["expected_sources"]:
            assert any(
                item["source_filename"] == source
                and all(item["quote"] not in text for name, text in corpus.items() if name != source)
                for item in evidence
            ), f"{source} is redundant for {question['id']}"
        assert not any(all(item["quote"] in text for item in evidence) for text in corpus.values())
