"""Run the unchanged backend on the frozen dataset; never inject reference answers.

Usage: python -m evaluation.run
Fresh temporary ChromaDB, real embeddings/Ollama/Crew, one attempt per question.
Only output location and an external evaluation time budget are configurable.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
from datetime import datetime, timezone
from hashlib import sha256
from importlib.metadata import version
import inspect
import json
import math
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "evaluation"
CORPUS = ROOT / "data/sample-knowledge"


def write_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def load_dataset():
    def read(name):
        records = [json.loads(line) for line in (DATA / name).read_text(encoding="utf-8").splitlines()]
        ids = [record["id"] for record in records]
        if not records or len(ids) != len(set(ids)):
            raise ValueError("Dataset IDs must be nonempty and unique.")
        return records

    questions = read("questions.jsonl")
    expected = {record["id"]: record for record in read("expected_answers.jsonl")}
    if {q["id"] for q in questions} != set(expected):
        raise ValueError("Question and reference IDs must match.")
    for q in questions:
        if q["type"] not in {"answerable", "unanswerable", "multi_context"} or not q["question"].strip():
            raise ValueError("Invalid question record.")
        for source in expected[q["id"]]["expected_sources"]:
            if Path(source).name != source or not (CORPUS / source).is_file():
                raise ValueError("A reference source is missing or invalid.")
    return questions, expected


def input_hashes():
    paths = sorted((ROOT / "app").glob("*.py"))
    paths += sorted(CORPUS.glob("*.txt")) + sorted(CORPUS.glob("*.pdf"))
    paths += [DATA / "questions.jsonl", DATA / "expected_answers.jsonl", Path(__file__)]
    return {str(path.relative_to(ROOT)): sha256(path.read_bytes()).hexdigest() for path in paths}


def settings_snapshot(workflow, embedding):
    """Read actual instances/defaults, not .env values the UI may not consume."""
    from app.ingestion import DEFAULT_CHUNK_SIZE, DEFAULT_CHUNK_OVERLAP
    from app.llm import SYSTEM_PROMPT, answer_from_retrieved_chunks
    from app.retrieval import VectorStore

    defaults = inspect.signature(VectorStore.index_document).parameters
    return {
        "embedding_provider": type(embedding).__name__,
        "embedding_model": embedding.model_name,
        "llm_provider": type(workflow.llm_provider).__name__,
        "llm_model": workflow.llm_provider.model_name,
        "crew_llm": workflow.crew_llm,
        "agent_count": len(workflow.crew.agents),
        "process": workflow.crew.process.value,
        "top_k": workflow.top_k,
        "chunk_size": defaults["chunk_size"].default,
        "chunk_overlap": defaults["chunk_overlap"].default,
        "ingestion_defaults": [DEFAULT_CHUNK_SIZE, DEFAULT_CHUNK_OVERLAP],
        "distance_metric": "cosine",
        "evidence_distance_threshold": inspect.signature(answer_from_retrieved_chunks).parameters["evidence_distance_threshold"].default,
        "answer_provider_timeout_seconds": workflow.llm_provider.timeout_seconds,
        "system_prompt_sha256": sha256(SYSTEM_PROMPT.encode()).hexdigest(),
        "langfuse_adapter_enabled": bool(getattr(workflow.observability, "enabled", False)),
        "langfuse_delivery_verified": False,
    }


def structural_metrics(record, expected):
    """Source/metadata checks only; never label these as semantic correctness."""
    chunks = record["retrieved_chunks"]
    gold = set(expected["expected_sources"])
    retrieved_sources = {c["metadata"].get("source_filename") for c in chunks}
    citation_pairs = [(c["source_filename"], c["chunk_id"]) for c in record["citations"]]
    retrieved_pairs = {(c["metadata"].get("source_filename"), c["metadata"].get("chunk_id")) for c in chunks}
    citation_validity = [bool(source and chunk_id) and (source, chunk_id) in retrieved_pairs for source, chunk_id in citation_pairs]
    completed = record["outcome"] in {"answered", "abstained"}
    retrieval_observed = record["retriever_executed"] is True and (completed or bool(chunks))
    exact_quotes = expected.get("supporting_evidence", [])
    quote_matches = [any(
        c["metadata"].get("source_filename") == evidence["source_filename"]
        and evidence["quote"] in c["text"] for c in chunks
    ) for evidence in exact_quotes]
    if not completed:
        behavior_match = False
    elif record["type"] == "unanswerable":
        behavior_match = record["outcome"] == "abstained" and not citation_pairs
    else:
        behavior_match = record["outcome"] == "answered" and bool(citation_pairs) and all(citation_validity)
    return {
        "expected_source_recall": len(gold & retrieved_sources) / len(gold) if gold and retrieval_observed else None,
        "expected_source_hit": bool(gold & retrieved_sources) if gold and retrieval_observed else None,
        "exact_evidence_quote_coverage": sum(quote_matches) / len(quote_matches) if quote_matches and retrieval_observed else None,
        "citation_metadata_precision": sum(citation_validity) / len(citation_validity) if citation_validity else None,
        "expected_source_citation_recall": len(gold & {s for s, _ in citation_pairs}) / len(gold) if gold and completed else None,
        "response_behavior_matches_category": behavior_match,
        "semantic_correctness": None,
        "faithfulness": None,
        "claim_level_citation_completeness": None,
        "human_or_judge_score": None,
    }


def error_record(question, outcome, code):
    return {
        **question, "outcome": outcome, "error_code": code, "answer": None,
        "citations": [], "retrieved_chunks": [], "latency_seconds": None,
        "retriever_executed": None, "answer_verifier_executed": None,
        "request_id": None, "trace_id": None,
        "token_usage": None, "langfuse_delivery_verified": False,
    }


def evaluate_question(workflow, question):
    """One real workflow attempt. References are deliberately not an argument."""
    from app.llm import ABSTENTION_MESSAGE

    record = error_record(question, "error", None)
    start = perf_counter()
    try:
        result = workflow.run(question["question"])
        record.update(
            outcome="abstained" if result.answer.answer == ABSTENTION_MESSAGE else "answered",
            answer=result.answer.answer,
            citations=[asdict(c) for c in result.answer.citations],
            retrieved_chunks=[asdict(c) for c in result.retrieved_chunks],
        )
    except Exception as exc:
        # Never persist SDK exception strings: they can contain URLs/credentials.
        record["error_code"] = (
            "required_tools_not_executed"
            if str(exc) == "CrewAI did not execute the required RAG tools."
            else type(exc).__name__
        )
        record["retrieved_chunks"] = [asdict(c) for c in workflow.state.get("retrieved_chunks", ())]
    finally:
        record["latency_seconds"] = round(perf_counter() - start, 6)
        for name in ("retriever_executed", "answer_verifier_executed"):
            record[name] = workflow.state.get(name)
        context = workflow.state.get("observability_context")
        record["request_id"] = getattr(context, "request_id", None)
        trace_id = getattr(getattr(context, "root", None), "trace_id", None)
        record["trace_id"] = trace_id if isinstance(trace_id, str) else None
    return record


def summarize(records):
    counts = Counter(record["outcome"] for record in records)
    metrics = {}
    for name in (
        "expected_source_recall", "expected_source_hit", "exact_evidence_quote_coverage",
        "citation_metadata_precision", "expected_source_citation_recall",
        "response_behavior_matches_category",
    ):
        values = [r["metrics"][name] for r in records if r["metrics"][name] is not None]
        metrics[name] = {"mean": sum(values) / len(values) if values else None, "measured_questions": len(values)}
    return {
        "total_questions": len(records),
        "outcomes": {name: counts[name] for name in ("answered", "abstained", "error", "timeout", "blocked")},
        "structural_metrics": metrics,
        "not_measured": ["semantic_correctness", "faithfulness", "answer_relevance", "claim_level_citation_completeness", "human_or_judge_scores", "total_tokens", "cost", "Langfuse_export_delivery"],
        "warning": "Source presence and citation membership do not prove answer correctness. Null is unavailable, not zero. Failures are not abstentions.",
    }


def make_components(directory):
    # These unchanged backend defaults currently match app/ui.py; regression
    # tests lock that correspondence. Never choose alternate models on failure.
    from app.embeddings import SentenceTransformerEmbedding
    from app.llm import OllamaProvider
    from app.retrieval import initialize_vector_store
    from app.crew import CrewRAGWorkflow

    embedding = SentenceTransformerEmbedding()
    store = initialize_vector_store(embedding, directory)
    workflow = CrewRAGWorkflow(store, OllamaProvider())
    return embedding, store, workflow


def run_worker(directory, question_id, output):
    questions, _ = load_dataset()
    question = next(q for q in questions if q["id"] == question_id)
    try:
        _, _, workflow = make_components(directory)
        record = evaluate_question(workflow, question)
    except Exception as exc:
        record = error_record(question, "blocked", type(exc).__name__)
    write_json(output, record)


def run_process(question, directory, destination, timeout_seconds):
    """External deadline preserves timeouts instead of retrying/tuning the model."""
    start = perf_counter()
    try:
        process = subprocess.run(
            [sys.executable, "-m", "evaluation.run", "--worker", question["id"],
             "--store", str(directory), "--worker-output", str(destination)],
            cwd=ROOT, timeout=timeout_seconds, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            check=False,
        )
        if process.returncode != 0 or not destination.is_file():
            record = error_record(question, "error", "worker_failed")
        else:
            record = json.loads(destination.read_text(encoding="utf-8"))
    except subprocess.TimeoutExpired:
        record = error_record(question, "timeout", "evaluation_deadline_exceeded")
    record["worker_wall_seconds"] = round(perf_counter() - start, 6)
    return record


def run_evaluation(output, timeout_seconds=300):
    questions, expected = load_dataset()
    output.mkdir(parents=True, exist_ok=False)  # Never overwrite a previous run.
    hashes = input_hashes()
    manifest = {
        "schema_version": 1, "started_at": datetime.now(timezone.utc).isoformat(),
        "mode": "live", "question_count": len(questions),
        "evaluation_deadline_seconds_per_question": timeout_seconds,
        "attempts_per_question": 1, "independent_question_sessions": True,
        "isolated_temporary_index": True, "settings": None, "indexing": [],
        "input_sha256": hashes, "python_version": sys.version.split()[0],
        "packages": {name: version(name) for name in ("crewai", "chromadb", "sentence-transformers", "langfuse", "pypdf")},
    }
    write_json(output / "manifest.json", manifest)
    records = []
    with TemporaryDirectory(prefix="rag-evaluation-") as directory:
        try:
            started = perf_counter()
            embedding, store, workflow = make_components(directory)
            manifest["settings"] = settings_snapshot(workflow, embedding)
            for path in sorted(CORPUS.iterdir()):
                if path.suffix.lower() not in {".txt", ".pdf"}:
                    continue
                count = store.index_document(path)  # Existing 1000/150 defaults.
                manifest["indexing"].append({"source_filename": path.name, "chunks": count})
            manifest["stored_chunk_count"] = store.collection.count()
            manifest["setup_seconds"] = round(perf_counter() - started, 6)
            model = getattr(embedding, "_model", None)
            manifest["embedding_dimension"] = model.get_sentence_embedding_dimension() if model is not None else None
            # A tag may move: record the loaded HF revision where the library exposes it.
            config = getattr(getattr(model[0], "auto_model", None), "config", None) if model is not None else None
            manifest["embedding_revision"] = getattr(config, "_commit_hash", None)
            manifest["ollama_model_digest"] = None
            try:
                from urllib.request import urlopen
                with urlopen(workflow.llm_provider.host + "/api/tags", timeout=5) as response:
                    models = json.load(response).get("models", [])
                manifest["ollama_model_digest"] = next((m.get("digest") for m in models if m.get("name") == workflow.llm_provider.model_name), None)
            except Exception:
                pass  # Optional provenance is unavailable, not a failed RAG run.
        except Exception as exc:
            manifest["setup_error_code"] = type(exc).__name__
        write_json(output / "manifest.json", manifest)
        with (output / "results.jsonl").open("w", encoding="utf-8") as stream:
            for question in questions:
                if "setup_error_code" in manifest:
                    record = error_record(question, "blocked", manifest["setup_error_code"])
                else:
                    record = run_process(question, directory, output / f"{question['id']}.json", timeout_seconds)
                record["expected"] = expected[question["id"]]
                record["metrics"] = structural_metrics(record, expected[question["id"]])
                records.append(record)
                stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
                stream.flush()
                print(f"{question['id']}: {record['outcome']}", flush=True)
    manifest["finished_at"] = datetime.now(timezone.utc).isoformat()
    manifest["inputs_unchanged"] = hashes == input_hashes()
    write_json(output / "manifest.json", manifest)
    write_json(output / "summary.json", summarize(records))
    return 1 if any(r["outcome"] in {"error", "timeout", "blocked"} for r in records) else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--question-timeout", type=float, default=300, help="External worker deadline, not an LLM/retrieval setting")
    parser.add_argument("--worker", help=argparse.SUPPRESS)
    parser.add_argument("--store", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--worker-output", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not math.isfinite(args.question_timeout) or args.question_timeout <= 0:
        parser.error("Question timeout must be positive.")
    if args.worker:
        run_worker(args.store, args.worker, args.worker_output)
        return 0
    output = args.output_dir or DATA / "runs" / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8])
    output = output.resolve()
    print(f"Evaluation artifacts: {output}", flush=True)
    return run_evaluation(output, args.question_timeout)


if __name__ == "__main__":
    raise SystemExit(main())
