# Automated verification notes

This is testing evidence, not an evaluation report. No evaluation dataset or report was generated.

## Recorded run — 2026-11-29

Environment: existing project `.venv`, Python 3.13.13. No fresh dependency installation was performed.

| Command | Passed | Failed | Skipped | Deselected |
|---|---:|---:|---:|---:|
| `python -m pytest -q --tb=short --disable-warnings` | 161 | 0 | 0 | 0 |
| `python -m pytest -q -m "not integration" --disable-warnings` | 118 | 0 | 0 | 43 |
| `python -m pytest -q -m integration --disable-warnings` | 43 | 0 | 0 | 118 |
| `python -m pytest -q -m smoke --disable-warnings` | 2 | 0 | 0 | 159 |

The full run emitted 235 third-party CrewAI/Pydantic deprecation/configuration warnings. They were not converted into errors or hidden through persistent pytest filters; omit `--disable-warnings` to inspect them. Marker deselection is not a skip.

## Reproducible boundaries

- `conftest.py` disables dotenv loading before application imports, disables tracing/telemetry, forces Hugging Face offline mode, and blocks outbound Python socket connections. Ordinary tests never use the local `.env` or require credentials.
- Real ingestion, PyPDF, ChromaDB collections, retrieval, citation construction and Crew sequential scheduling run locally.
- ChromaDB integration tests use temporary directories or isolated ephemeral collections, never `.chroma/` application data.
- `FixtureEmbedding` is a controlled topic-vector double, not a semantic-quality benchmark. The Sentence Transformers adapter is separately tested with a fake model encoder.
- The Crew smoke replaces only `Agent.execute_task` inference: real `Crew.kickoff` orders both tasks, passes task context, and invokes existing retrieval and answer tools. The answer provider is a prompt-recording fake. No local Ollama server is needed.
- Langfuse uses SDK mocks; error injection covers startup, context entry, updates, exit and flushing. Core application exceptions retain their identity rather than being swallowed or replaced.
- `manual_test_*.py` files are deliberately not collected; live model/trace quality is a separate manual check. Nothing in the automated suite is skipped for missing services.

## Requirement coverage

| Requested checks | Coverage |
|---|---|
| 1–5: TXT/PDF, empty/unsupported, extraction | `test_ingestion.py`; `test_validation_security.py` adds a valid two-page PyPDF fixture, exact UTF-8 text, malformed PDF and invalid UTF-8 |
| 6–9: chunks, source and chunk IDs | `test_ingestion.py`; ordered overlap reconstruction and upload-to-storage original filename regression |
| 10–13: vectors, dimensions, indexing, metadata | `test_embeddings.py`, `test_vector_store.py`; adapter contract, stable upsert, temporary persistence reopen, mismatched vector counts/dimensions and failures |
| 14–16: relevant retrieval, top-k, provenance | `test_retrieval.py`, real ChromaDB smoke; controlled count/query/embedding errors |
| 17–22: grounded answers, citations, abstention | `test_grounded_answer.py`, `test_pipeline_regressions.py`; weak/empty evidence, close-but-insufficient evidence, exact source membership, multiline/inline fabricated sources |
| 23–26: exactly two sequential agents, order, handoff | `test_crew_rag.py`; `test_real_crew_scheduler_smoke` asserts actual task execution order, evidence context and one retrieval/generation, including unsupported scenario |
| 27–29: mocked/disabled/degraded Langfuse | `test_observability.py`; `test_degraded_langfuse_keeps_workflow_answer` |
| 30–31: secrets/config validation | `test_validation_security.py`; adapter config, missing Langfuse credentials, secret-free repr, safe example placeholders and recognizable key-pattern checks |
| 32: core end-to-end smoke | `test_pipeline_regressions.py::test_real_crew_scheduler_smoke`: sample → real ingestion → fake embeddings → temporary real ChromaDB → retrieval → real Crew scheduler/fake inference → answer/citation or abstention |

## Regression fixes established by failing tests

- Removed duplicate retrieval/generation after Crew kickoff; missing required tool execution now fails rather than disguising a non-agentic fallback as successful Crew orchestration.
- Uploaded documents retain their original filename in stored metadata instead of a random temporary filename.
- Collection-count and query-embedding failures now use the existing controlled retrieval error contract.
- Untrusted multiline source sections are removed; model-generated inline filename/chunk-ID references fail closed to abstention.
- Empty model names, invalid endpoints and invalid LLM timeouts fail configuration validation before HTTP requests.
- Langfuse SDK failures no longer cause generator-context double yields or replace/suppress application exceptions. Adapter repr hides credential fields.
- Credential-shaped values in `.env.example` were replaced with empty placeholders and disabled tracing defaults.

## Limits and remaining work

- **Security action:** revoke/rotate the Langfuse credentials previously present in `.env.example`. Deleting them from this file cannot revoke them or remove copies/history. The local `.env` was not read or modified. No `.git` directory was present, so committed history could not be audited. Pattern checks are bounded regression checks, not a comprehensive secrets scanner.
- `app/config.py` remains a placeholder. Validation tests cover existing component settings and observability environment handling, not a nonexistent centralized configuration loader. T005/T006 remain incomplete.
- Fake-based grounding tests verify contracts and controlled fixtures, not general semantic entailment, conflict detection, production prompt-injection resistance, or arbitrary LLM hallucination prevention. The current answer path still relies on the model obeying its grounding prompt for factual content.
- Live Sentence Transformers semantic quality, Ollama behavior, and actual Langfuse export delivery were not tested. Manual checks require a downloaded embedding model, running Ollama with the selected model, and valid Langfuse credentials/endpoint for enabled tracing.
- No new UI, agent, evaluation, or observability features were added. Future-feature tasks and unrelated historical checkboxes were not certified by this milestone.
