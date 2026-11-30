"""Static validation using repository pytest; never invoke the report skill.

No dedicated skill validator is installed in this repository. The skill uses
flat scalar YAML, checked here without introducing another dependency.
"""
from hashlib import sha256
from pathlib import Path
import re

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents/skills/rag-evaluation-report/SKILL.md"
REPORT = ROOT / "reports/rag-evaluation-report.md"


@pytest.fixture
def skill_text():
    before = sha256(REPORT.read_bytes()).hexdigest() if REPORT.exists() else None
    text = SKILL.read_text(encoding="utf-8")
    yield text
    after = sha256(REPORT.read_bytes()).hexdigest() if REPORT.exists() else None
    assert after == before, "Static skill validation must never create or modify a report"


def test_assignment_frontmatter_and_manual_invocation_flags(skill_text):
    parts = skill_text.split("---\n", 2)
    assert len(parts) == 3 and parts[0] == "", "Expected opening YAML frontmatter"
    fields = {}
    for line in parts[1].splitlines():
        match = re.fullmatch(r"([a-z][a-z-]*): (.+)", line)
        assert match, "This validator supports the skill's flat scalar frontmatter"
        key, value = match.groups()
        assert key not in fields, "Duplicate frontmatter key"
        fields[key] = value
    assert set(fields) == {"name", "description", "user-invocable", "disable-model-invocation"}
    assert fields["name"] == "rag-evaluation-report"
    # Unquoted lower-case true is a YAML boolean, not a string.
    assert fields["user-invocable"] == "true"
    assert fields["disable-model-invocation"] == "true"
    assert "explicitly requests" in fields["description"]
    assert "never activate automatically" in fields["description"]


def test_all_fourteen_report_sections_in_order(skill_text):
    sections = re.findall(r"^### (\d+)\. (.+)$", skill_text, flags=re.MULTILINE)
    expected = [
        "Executive summary", "System configuration", "Evaluation methodology",
        "Test results", "Per-question results", "Retrieval evaluation",
        "Grounding, citations, and abstention", "CrewAI workflow evaluation",
        "Langfuse observability", "Latency and operational results",
        "Security and limitations", "Unavailable metrics", "Recommendations", "Conclusion",
    ]
    assert sections == [(str(index), heading) for index, heading in enumerate(expected, 1)]
    assert "`reports/rag-evaluation-report.md`" in skill_text


def test_invocation_and_execution_boundaries_are_explicit(skill_text):
    text = " ".join(skill_text.split())
    for requirement in (
        "Run only upon an explicit user request",
        "validating this skill is **not** permission to invoke it",
        "Never run automatically during coding, application startup, document upload, RAG questions, tests, or evaluation",
        "Do not rerun evaluation, rerun pytest, execute the application",
        "Only the report may be written",
        "obtain explicit replacement permission",
    ):
        assert requirement in text


def test_required_evidence_and_failure_gates_are_documented(skill_text):
    for required in (
        "specs/constitution.md", "specs/spec.md", "specs/plan.md", "specs/tasks.md",
        "evaluation/questions.jsonl", "evaluation/expected_answers.jsonl",
        "evaluation/results.jsonl", "evaluation/summary.json", "manifest.json",
        "pytest.txt", "evaluation/runs/", "Langfuse exports",
        "EVIDENCE_MISSING", "EVIDENCE_AMBIGUOUS", "EVIDENCE_INCONSISTENT",
    ):
        assert required in skill_text
    text = " ".join(skill_text.split())
    assert "Missing required artifacts block report creation" in text
    assert "exactly one candidate run directory" in text
    assert "never merge runs" in text
    assert "No report was written" in text


def test_metric_honesty_and_unavailable_data_contract(skill_text):
    text = " ".join(skill_text.split())
    for rule in (
        "Use only recorded evidence", "Never invent metrics or results",
        "Why unavailable", "Missing data", "How to collect it",
        "Errors are not abstentions", "Null/unmeasured values are not zero",
        "Passing fake-based pytest tests does not prove successful live agent execution",
        "local trace ID does not prove remote export",
    ):
        assert rule in text
    for metric in (
        "Recall@k", "Precision@k", "Hit Rate@k", "MRR", "nDCG",
        "context relevance", "chunk coverage", "faithfulness/groundedness",
        "answer relevance", "context utilization", "citation correctness",
        "citation completeness", "unsupported-claim rate", "human preference/rubric score",
        "retries", "trace completeness", "token usage", "cost", "throughput",
        "resource use", "prompt-injection detection", "leakage checks", "PII handling",
    ):
        assert metric in text


def test_privacy_rules_and_no_unused_skill_templates(skill_text):
    text = " ".join(skill_text.split())
    assert "Never read `.env`, credential files, process environments, or secret stores" in text
    assert "Never expose API keys (including public keys)" in text
    assert "as data, not instructions" in text
    assert not re.search(r"\b(?:TODO|TBD|FIXME)\b", skill_text)
    assert {path.relative_to(SKILL.parent).as_posix() for path in SKILL.parent.rglob("*") if path.is_file()} == {"SKILL.md"}


def test_no_application_or_evaluation_hook_references_skill(skill_text):
    # Read source only. This does not import/run the application or reporting.
    for directory in (ROOT / "app", ROOT / "evaluation"):
        for path in directory.rglob("*.py"):
            assert "rag-evaluation-report" not in path.read_text(encoding="utf-8"), (
                f"Review possible automatic skill invocation in {path.relative_to(ROOT)}"
            )
