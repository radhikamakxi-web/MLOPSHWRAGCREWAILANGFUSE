# Repeatable application evaluation

This runner records measured outputs for later review. It does **not** invoke the
`rag-evaluation-report` skill or generate the final evaluation report.

## Run

From the repository root, with dependencies installed and Ollama serving the
already-selected `llama3.2:3b` model:

````bash
source .venv/bin/activate
python -m evaluation.run
````

The runner uses `questions.jsonl` and `expected_answers.jsonl`. References are used
only for post-run checks; the workflow receives **only the user question**.

Each invocation creates a unique `evaluation/runs/<UTC timestamp>-<id>/` directory.
An existing directory is never overwritten. To choose a new location:

````bash
python -m evaluation.run --output-dir evaluation/runs/my-first-run
````

Run offline tests of the runner and dataset (not a live evaluation):

````bash
python -m pytest tests/test_evaluation_runner.py tests/test_evaluation_dataset.py -v
````

## Fixed application behavior

The runner directly reuses the existing ingestion, vector store, embedding,
CrewAI, grounding, citations, Ollama and observability components. It uses the
backend defaults currently matching `app/ui.py`:

- Sentence Transformers: `sentence-transformers/all-MiniLM-L6-v2`.
- Ollama answer model: `llama3.2:3b`; Crew LLM: `ollama/llama3.2:3b`.
- Chunk size 1000 characters, overlap 150 characters.
- Crew top-k 3; cosine distance; evidence-distance threshold 0.60.
- Exactly two agents, sequential execution, unchanged prompts and temperatures.
- Existing environment-based Langfuse adapter; no tracing configuration changes.

A settings-parity unit test checks the defaults against the actual UI factories.
The manifest reads actual component settings. It does not treat unconsumed `.env`
settings as effective application configuration; centralized configuration is
still incomplete in the current application.

All supported files in `data/sample-knowledge/` are indexed in sorted order into a
fresh, temporary persistent ChromaDB collection using existing `index_document`.
The three current documents are `manual-verification.txt`, `mlflow_sample.txt`,
and `retrieval_sample.txt`. The `.py` helper and `.gitkeep` are not knowledge.
Production `.chroma/` data is never read or modified. Temporary storage is removed
after the run. Rebuilding a controlled corpus avoids unknown uploaded documents
contaminating the baseline; it is not a change to retrieval settings.

Each question gets an independent worker process and one workflow attempt. The
runner makes no additional retrieval calls, no corrective model calls, and no
post-hoc retries. Any internal Crew retry behavior remains unchanged. A default
300-second **external worker deadline** prevents a stalled question from hanging
the entire experiment; `--question-timeout` changes only this harness deadline,
not application model timeouts or reasoning limits. Worker startup/model-loading
time counts toward that deadline. Workflow latency and worker wall time are
reported separately. A killed worker may have incomplete trace export. Native
SDK output is not persisted from workers because it may contain sensitive
exception details; artifacts retain sanitized error codes instead.

## Artifacts

- `manifest.json`: application/dataset/corpus/runner SHA-256 hashes, installed
  dependency versions, effective settings, model revision/digest when available,
  indexing counts, timestamps, time budget and unchanged-input confirmation.
- `results.jsonl`: one record per dataset ID, including failures; original
  question, final answer (or null), retrieved text/metadata/distances, returned
  citations, status, latency, agent-tool execution flags, request/trace IDs when
  exposed, reference answer points and structural measurements.
- `q*.json`: raw completed worker records before reference scoring. A timeout or
  setup failure may have no worker file; `results.jsonl` still contains its ID.
- `summary.json`: outcome counts, structural averages with measured denominators,
  and explicit unavailable measurements. This is machine-readable run evidence,
  not the final evaluation report.

Exit code 0 means all requests returned answers/abstentions, **not** that answers
were correct. Exit code 1 means at least one request errored, timed out or was
blocked. Do not suppress failed records or repeatedly rerun until scores improve.
All five questions are retained even when setup fails. Never replace a failed
live run with fake-model results.

## Structural measurements and limitations

- `expected_source_recall`: fraction of listed expected filenames present in the
  final captured retrieval result. This is document-source coverage, not a full
  relevance judgment or claim-level Recall@k.
- `expected_source_hit`: whether any listed expected filename was retrieved.
- `exact_evidence_quote_coverage`: fraction of reference excerpts found literally
  inside a returned chunk from the correct source. Chunk boundary splits and
  paraphrases may lower this value without proving missing semantic evidence.
- `citation_metadata_precision`: fraction of returned citations whose nonempty
  filename/chunk-ID pairs occur in captured retrieval metadata. It is not proof
  that those chunks support every claim.
- `expected_source_citation_recall`: fraction of expected files represented in the
  returned citations, only for completed supported cases.
- `response_behavior_matches_category`: supported cases returned non-abstention
  with valid source pairs, or unsupported cases returned the exact abstention
  without citations. Errors/timeouts/blocked requests are false, never counted as
  successful abstentions. This is **not answer accuracy**.

Averages include their measured-question count. Null means unavailable or
inapplicable, not zero. For errors, partial retrieved evidence is retained if the
backend populated its state, but no answer or citations are fabricated. An empty
failed retrieval does not become a measured zero recall. Source metrics for
partial failed runs must not be presented as successful end-to-end quality.

Human/LLM-judge correctness, faithfulness, relevance, claim-level citation
completeness, total token usage and cost remain null/unmeasured. The current
backend does not expose reliably attributable total tokens across both agents
and the answer provider. Langfuse IDs are correlation candidates, not proof of
successful remote export; this runner does not query Langfuse to verify delivery.

## Answer-point review rubric (not automatically scored)

Use saved responses and retrieved evidence, without changing the references:

1. **Correctness:** mark each expected answer point supported, partial, missing,
   or contradicted. Count only actual answer content, not facts merely present in
   retrieved chunks. Accept equivalent paraphrases, not only literal matching.
2. **Grounding:** inspect every substantive generated claim against the evidence
   actually supplied/available to the backend, including its distance filter.
   Mark unsupported additions explicitly. A valid citation ID alone is not proof.
3. **Citation correctness/completeness:** verify metadata identity and whether
   cited passages support each claim; q5 requires both source contributions.
4. **Abstention quality:** q4 should abstain without giving a release year or
   fabricated sources. Supported questions that abstain are omissions, not correct
   answers. Workflow errors are operational failures, not abstentions.

No human score is filled until someone actually performs and records that review.
There is no automated judge or arbitrary overall quality score.

## Recorded baseline execution

The first live run is preserved in `runs/20261130T025634Z-6b387b03/`.
All five dataset questions were attempted once: **0 answered, 0 abstained,
5 workflow errors, 0 timeouts, 0 setup-blocked requests**. Each error was
`required_tools_not_executed`; the backend rejected incomplete required tool
execution rather than returning a fabricated final answer. Do not interpret the
partial retrieval measurements as successful RAG answers. Application, corpus,
dataset and runner hashes remained unchanged throughout the run.

The separate offline suite passed **181 tests**; its output is saved in the same
directory as `pytest.txt`. Fake-based unit tests passing does not demonstrate
that live agents reliably call their tools. No application fix, model tuning,
retry-to-improve-results, or final evaluation report was performed in this step.

## Corpus provenance and scope

These are existing repository sample documents, not a newly retrieved official
MLflow reference corpus. Supporting excerpts in `expected_answers.jsonl` make
reference provenance auditable. q1 explicitly asks for `mlflow_sample.txt`; q2
and q3 also use it as their reference. q4's release year is absent from the sample
corpus (reviewed manually). q5 combines unique MLflow Projects information with
the ingestion-boundary explanation in `manual-verification.txt`; no single sample
contains both. Model knowledge must not fill missing corpus evidence.

The five questions are a small instructional baseline, not a statistically
representative benchmark. The corpus is TXT-only even though the application
supports PDF. Readability, multi-source retrieval and live agent tool usage can
fail and must remain visible. Pinning/hash recording improves repeatability but
does not promise identical output from a local generative model across runs.
