"""Run the existing evaluator and publish evaluation/results.jsonl and summary.json.

Run from the repository root: python -m evaluation.run_evaluation
No model, prompt, retrieval, or scoring settings are changed here.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path
import sys
from uuid import uuid4

# Also support: python evaluation/run_evaluation.py
if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation import run as existing


def publish_results(run_directory: Path, destination: Path, expected_ids: list[str]) -> dict:
    """Project recorded outcomes into explicit fields, without generating answers."""
    records = [json.loads(line) for line in (run_directory / "results.jsonl").read_text(encoding="utf-8").splitlines()]
    ids = [record["id"] for record in records]
    if ids != expected_ids or len(set(ids)) != len(ids):
        raise ValueError("Evaluation results must contain every dataset question exactly once in order.")
    summary = json.loads((run_directory / "summary.json").read_text(encoding="utf-8"))
    if summary != existing.summarize(records):
        raise ValueError("Recorded summary does not match question results.")

    for record in records:
        outcome = record["outcome"]
        if outcome not in {"answered", "abstained", "error", "timeout", "blocked"}:
            raise ValueError("Unknown evaluation outcome.")
        # Errors/timeouts are unavailable outcomes, not successful abstentions.
        record["abstained"] = outcome == "abstained" if outcome in {"answered", "abstained"} else None
        record["retrieved_sources"] = sorted({
            chunk["metadata"]["source_filename"]
            for chunk in record["retrieved_chunks"]
            if chunk["metadata"].get("source_filename")
        })

    payload = "".join(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n" for record in records)
    summary["source_run"] = run_directory.relative_to(destination).as_posix()
    summary["manifest_path"] = (run_directory / "manifest.json").relative_to(destination).as_posix()
    summary["results_sha256"] = sha256(payload.encode("utf-8")).hexdigest()
    summary["entrypoint_sha256"] = sha256(Path(__file__).read_bytes()).hexdigest()
    summary["field_notes"] = {
        "abstained": "true for a returned abstention, false for a returned answer, null for errors/timeouts/blocked requests",
        "retrieved_sources": "Distinct filenames from captured retrieval metadata; may be partial on failure",
        "latency_seconds": "Existing workflow timer; null if unavailable. worker_wall_seconds is separate.",
    }
    # Each file is replaced atomically; the hash binds the two canonical outputs.
    temporary = destination / "results.jsonl.tmp"
    temporary.write_text(payload, encoding="utf-8")
    temporary.replace(destination / "results.jsonl")
    existing.write_json(destination / "summary.json", summary)
    return summary


def main() -> int:
    questions, _ = existing.load_dataset()
    directory = existing.DATA / "runs" / (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    )
    print(f"Live evaluation evidence: {directory}", flush=True)
    # Real backend, all questions, one attempt each, unchanged existing settings.
    status = existing.run_evaluation(directory)
    summary = publish_results(directory, existing.DATA, [q["id"] for q in questions])
    print("Saved evaluation/results.jsonl and evaluation/summary.json", flush=True)
    print(json.dumps(summary["outcomes"], sort_keys=True), flush=True)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
