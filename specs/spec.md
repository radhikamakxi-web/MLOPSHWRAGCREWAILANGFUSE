# Agentic RAG Knowledge Assistant Specification

## 1. Product Summary

The product is a Python Streamlit application that allows a user to upload knowledge documents, index their text into ChromaDB, ask natural-language questions, and receive a cited answer or an evidence-based abstention. The question-answer workflow will use CrewAI agents and tasks, and all supported major operations will be traceable in Langfuse.

The assignment must remain small enough for a clean local evaluation while demonstrating specification-first development, grounded RAG, agent orchestration, observability, automated testing, and evaluation reporting.

## 2. Actors and Scope

### Primary actor

- **Knowledge user:** uploads knowledge files, reviews indexing status, asks questions, and reviews answers and citations.

### System actors

- **Ingestion component:** validates, parses, chunks, embeds, and stores documents.
- **Retriever:** searches ChromaDB and returns relevant chunks with source metadata.
- **CrewAI researcher/answer agents:** retrieve evidence, draft the answer, verify support, and emit abstention or citations.
- **Langfuse integration:** records trace and nested-operation telemetry.
- **Evaluation skill:** explicitly invoked by the user to generate an honest Markdown evaluation report.

### In scope

- Streamlit UI with knowledge upload/indexing and question-answer views.
- TXT and PDF ingestion; Markdown is also supported if implemented.
- One or more uploaded files per indexing operation.
- ChromaDB persistence and metadata-preserving chunk retrieval.
- Sequential CrewAI researcher and answer/verifier workflows.
- Langfuse tracing with disabled and mocked test modes.
- pytest automated tests and a repeatable manual test procedure.
- Five-question evaluation dataset and expected-answer rubric.
- Explicitly invoked `rag-evaluation-report` skill.

### Out of scope

- A general-purpose chat or external-web research system.
- User authentication or a production multi-tenant authorization model.
- Continuous crawling or real-time document synchronization.
- Deployment to a cloud platform.
- Treating unverified model knowledge as a grounded answer.

## 3. Data and Metadata Contract

Each uploaded source must map to a stable document identifier. Each index record must retain:

- `document_id`
- `source_file_name`
- `chunk_id`
- `chunk_index`
- `text`
- file type
- ingestion timestamp
- applicable page number or section identifier

For citations, the UI must identify at least the source file name and chunk. Page or section metadata must be shown when provided by the parser.

## 4. User Stories and Acceptance Criteria

### US-01: Upload supported knowledge files

**Story:** As a knowledge user, I can upload one or more TXT or PDF files so that the application can add their content to the knowledge base.

**Acceptance criteria:**

- AC-01.1: The upload view accepts one or more `.txt` or `.pdf` files.
- AC-01.2: A supported file is accepted only if it has a non-empty readable payload.
- AC-01.3: The UI lists every selected file name and a processing status of queued, processing, success, or error.
- AC-01.4: A zero-byte file or a file containing no readable text produces an explicit error and is not indexed.
- AC-01.5: An unsupported extension produces an explicit error and is not sent to the indexer.
- AC-01.6: Markdown (`.md`) is accepted if enabled, but it must follow the same validation rules as other supported formats.
- AC-01.7: At least 95% of valid supported files in repeated smoke tests are indexed successfully when dependencies are available.

### US-02: Parse, chunk, and index documents

**Story:** As a knowledge user, I can process uploaded files so that their content becomes searchable in ChromaDB.

**Acceptance criteria:**

- AC-02.1: Text is split into bounded chunks with overlap only if overlap is explicitly configured.
- AC-02.2: A chunk never combines text from two different source files.
- AC-02.3: Chunk order is preserved within each document.
- AC-02.4: Every stored chunk retains source file name, document ID, chunk ID, chunk index, and available page or section metadata.
- AC-02.5: Re-ingesting the same file through the default mode produces no duplicate document or chunk identifiers.
- AC-02.6: The ingestion operation reports success only after embedding and storage complete for every accepted file.
- AC-02.7: Parsing or embedding failure produces an error identifying the affected file and does not report a false overall success.
- AC-02.8: Automated tests verify metadata preservation for TXT, PDF, and Markdown fixtures where Markdown support is enabled.

### US-03: Inspect indexing status

**Story:** As a knowledge user, I can distinguish successful files from files that failed processing.

**Acceptance criteria:**

- AC-03.1: The UI displays a final success or error summary after an indexing batch.
- AC-03.2: The summary includes successful and failed file counts.
- AC-03.3: Error text does not expose credentials or full internal stack traces.
- AC-03.4: Partial success is clearly described as partial rather than complete success.

### US-04: Ask a grounded question

**Story:** As a knowledge user, I can ask a natural-language question and receive an answer derived from uploaded knowledge.

**Acceptance criteria:**

- AC-04.1: The question view includes a text input and a submit action.
- AC-04.2: While CrewAI is running, the UI visibly shows processing status.
- AC-04.3: Empty or whitespace-only questions are rejected with a clear validation message.
- AC-04.4: The answer workflow executes retrieval before answer drafting.
- AC-04.5: A substantive answer includes one or more citations to retrieved chunks.
- AC-04.6: Citation source information matches the document and chunk returned by retrieval.
- AC-04.7: The answer does not present unsupported facts or fabricate source references.
- AC-04.8: The answer workflow completes or returns a controlled error for 100% of test runs, rather than hanging indefinitely.

### US-05: Cite and inspect supporting evidence

**Story:** As a knowledge user, I can see which uploaded source and chunk support the answer.

**Acceptance criteria:**

- AC-05.1: Each substantive factual claim that is answerable from evidence has a citation visible in the response.
- AC-05.2: Each citation identifies source file name and chunk ID; page or section is included when available.
- AC-05.3: The retrieved supporting text is viewable in the UI or mapped to an inspectable citation reference.
- AC-05.4: If multiple chunks support a claim, all materially relevant supporting chunks are cited.
- AC-05.5: A citation must never reference an unreturned or synthetic chunk.

### US-06: Abstain when evidence is insufficient

**Story:** As a knowledge user, I receive a safe response when the uploaded knowledge does not contain enough evidence.

**Acceptance criteria:**

- AC-06.1: Unsupported or irrelevant questions produce an explicit abstention, such as “I could not find this in the uploaded knowledge.”
- AC-06.2: The abstention response does not present an unsupported answer as fact.
- AC-06.3: The system does not manufacture evidence by repeating retrieval with the sole purpose of creating enough matches.
- AC-06.4: Contradictory retrieved evidence is disclosed rather than silently resolved by model preference.
- AC-06.5: For controlled test fixtures, at least 95% of known unanswerable questions produce abstention or a clearly uncertain insufficient-evidence response.

### US-07: Run a CrewAI agentic workflow

**Story:** As an application operator, I can run a small, understandable CrewAI workflow that separates evidence collection from answer verification.

**Acceptance criteria:**

- AC-07.1: The workflow includes a retriever/researcher agent and an answer/verifier agent.
- AC-07.2: The workflow defines both tasks, task inputs, expected outputs, and sequential execution order.
- AC-07.3: The researcher task uses retrieval and returns relevant chunks with metadata.
- AC-07.4: The answer/verifier task drafts only from retrieved context and verifies citation completeness.
- AC-07.5: Agent task failures produce a controlled application error and are recorded by Langfuse when observability is enabled.
- AC-07.6: CrewAI orchestration is not required for document ingestion in the minimum implementation.

### US-08: Trace questions and agent operations in Langfuse

**Story:** As an application operator, I can trace each question and diagnose retrieval, generation, and workflow failures.

**Acceptance criteria:**

- AC-08.1: A trace is created for each submitted question in enabled Langfuse mode.
- AC-08.2: The trace includes a non-sensitive session/request identifier and the submitted question.
- AC-08.3: Agent and task executions are represented as nested observations or equivalent spans.
- AC-08.4: Retrieval captures the query and retrieved document/chunk metadata but not unnecessary document text beyond an approved observability limit.
- AC-08.5: Generation observations capture model name and, when provided by the SDK, token usage and latency.
- AC-08.6: Errors and failed runs include status and sanitized error information.
- AC-08.7: The README explains local Langfuse configuration and how to confirm successful trace delivery.
- AC-08.8: Unit tests can disable or mock Langfuse without changing answer behavior.
- AC-08.9: A successful run includes at least one exported trace identifier or screenshot in submission evidence.

### US-09: Manage secrets safely

**Story:** As a developer, I can configure providers and observability without committing secrets.

**Acceptance criteria:**

- AC-09.1: The configured LLM provider, embedding provider, Langfuse integration, and environment-specific settings are configurable through environment variables.
- AC-09.2: `.env.example` contains variable names and placeholders only, never real credentials.
- AC-09.3: Missing secrets produce a clear startup or request error only when the selected provider requires credentials.
- AC-09.4: Repository scans find no secret values or credential-bearing configuration in source-controlled files.
- AC-09.5: Trace payloads do not include API keys or secret environment variable values.

### US-10: Run automated tests

**Story:** As a developer, I need automated tests that verify the core RAG behavior and safe failures.

**Acceptance criteria:**

- AC-10.1: pytest tests cover file type and empty-file validation.
- AC-10.2: Tests verify chunking and metadata preservation.
- AC-10.3: Tests verify that retrieval returns relevant evidence for at least one known question.
- AC-10.4: Tests verify that an unsupported question abstains appropriately.
- AC-10.5: Tests verify source references in answerable responses.
- AC-10.6: Tests verify disabled and mocked Langfuse behavior.
- AC-10.7: A health or smoke test exercises the main path with a deterministic fake LLM or test double.
- AC-10.8: A repeatable test command is documented in the README.
- AC-10.9: All required tests pass in a clean environment or fail only for clearly documented missing external configuration.

### US-11: Evaluate retrieval and generation

**Story:** As an evaluator, I can test answer quality against a repeatable dataset and rubric.

**Acceptance criteria:**

- AC-11.1: `evaluation/questions.jsonl` contains at least five questions.
- AC-11.2: The dataset includes three answerable questions, one unanswerable question, and one question requiring evidence from more than one chunk or document.
- AC-11.3: Each record identifies expected answer points and expected source document(s).
- AC-11.4: Dataset content uses public or reproducible source material and does not require private or copyrighted evaluator-only material.
- AC-11.5: The rubric distinguishes answer correctness, grounding, citation correctness, and abstention quality.
- AC-11.6: Evaluation results include only measured values or explicitly marked unavailable values.

### US-12: Generate an evaluation report

**Story:** As a user, I can explicitly request a project evaluation report without triggering it during normal use or agent coding.

**Acceptance criteria:**

- AC-12.1: The skill is named `rag-evaluation-report`.
- AC-12.2: The skill is located at `.agents/skills/rag-evaluation-report/SKILL.md` or `skills/rag-evaluation-report/SKILL.md`.
- AC-12.3: Frontmatter declares `user-invocable: true` and `disable-model-invocation: true`.
- AC-12.4: The skill states that it runs only after an explicit user request.
- AC-12.5: The skill reads specifications, test results, evaluation data, configuration, and available Langfuse trace summaries.
- AC-12.6: The skill writes or proposes `reports/rag-evaluation-report.md`.
- AC-12.7: The report identifies applicable metrics and labels unavailable measurements rather than inventing values.
- AC-12.8: The report includes limitations, data-quality concerns, privacy considerations, and recommended next experiments.
- AC-12.9: The final submission contains a generated report created after implementation and testing.
- AC-12.10: The report considers applicable retrieval metrics: Recall@k, Precision@k, Hit Rate@k, MRR, nDCG, context relevance, and chunk coverage.
- AC-12.11: The report considers applicable generation metrics: faithfulness/groundedness, answer relevance, context utilization, citation correctness, citation completeness, and unsupported-claim rate.
- AC-12.12: The report considers applicable task and agent metrics: correctness, abstention quality, workflow/tool success and failure, retries, trace completeness, latency, and cost/token usage.
- AC-12.13: The report considers applicable operations and safety metrics: upload/indexing outcomes, throughput or latency, error rate, resource use, prompt-injection risk, data leakage, secret exposure, and PII handling.

## 5. Functional Requirements Summary

1. The UI must provide separate or clearly distinguished upload/indexing and question-answer tabs.
2. Ingestion must validate, parse, chunk, embed, persist, and report status for supported documents.
3. Retrieval must return chunks and source metadata from ChromaDB.
4. CrewAI must orchestrate a researcher/retriever task and an answer/verifier task sequentially.
5. Answers must be grounded, cited, and explicit when evidence is insufficient.
6. Langfuse must trace questions and major nested operations when enabled.
7. Tests must use deterministic doubles for external services where practical.
8. The repository must contain specifications, setup instructions, tests, evaluation assets, skill files, and report evidence.

## 6. Non-Functional Requirements

- **Reliability:** failures must be caught and translated into understandable UI or test results.
- **Traceability:** specification requirements must map to implementation tasks and tests.
- **Security:** secrets must remain outside source control and trace payloads.
- **Privacy:** observability must avoid unnecessary personal data and secrets.
- **Maintainability:** ingestion, retrieval, crew orchestration, observability, configuration, and UI responsibilities must remain separable.
- **Repeatability:** setup, tests, sample ingestion, and evaluation must use documented commands and fixtures.
- **Portability:** a clean evaluator environment should be able to install dependencies and run local smoke tests.
- **Performance:** the application is a small assignment prototype; no production-scale throughput target is required, but visible processing state and controlled timeouts are mandatory.

## 7. Hallucination Guardrails

- The answer generation prompt and verifier task must require retrieval context.
- The model must be prohibited from inventing source names, page numbers, chunk IDs, or facts.
- A model response unsupported by retrieved evidence must not be presented as an answer.
- Conflicting evidence must trigger explicit uncertainty or abstention rather than arbitrary synthesis.
- Every accepted answer must expose or link to supporting retrieved chunks.

## 8. Error and Abstention States

The system must distinguish at least these outcomes:

- **Indexed:** one or more valid documents stored successfully.
- **Partial success:** accepted files completed while one or more files failed.
- **Validation error:** empty, unreadable, unsupported, or malformed input.
- **Retrieval error:** ChromaDB or retrieval failure; the UI must report failure rather than guessing.
- **Insufficient evidence:** relevant retrieval is missing or evidence is too weak.
- **Answer error:** CrewAI, model, or orchestration failure; no fabricated answer may be shown.
- **Observability degraded:** Langfuse unavailable while core RAG operation may continue when explicitly configured to do so.

## 9. Acceptance and Definition of Done

The product is complete when:

1. The complete constitution, specification, implementation plan, and task breakdown exist.
2. A clean environment can install dependencies and launch the Streamlit UI using documented setup steps.
3. A user can upload the supplied sample TXT/PDF/Markdown knowledge files, complete indexing, and receive a success or partial/error status.
4. A user can ask an answerable question and receive an answer with matching source citations.
5. A known unanswerable question produces explicit abstention.
6. CrewAI researcher and answer/verifier agents run sequentially for the answer workflow.
7. Langfuse records a trace for a successful question and the submitted trace identifier or screenshot is included.
8. Automated pytest tests pass or clearly report configuration-bound prerequisites.
9. The evaluation JSONL dataset has at least five questions and a documented rubric.
10. The `rag-evaluation-report` skill has the required frontmatter and cannot run automatically.
11. An evaluation report is explicitly generated after testing and is honest about unavailable metrics.
12. No secrets are committed, and `.env.example` contains variable names only.
13. The official CrewAI skill and official Langfuse skill have been installed and configured according to their supported integration guidance.
14. Configurable embedding generation and ChromaDB retrieval.
15. The complete assignment metric families for the `rag-evaluation-report` skill.
16. Demonstrable configurable-provider/vector retrieval and exported Langfuse trace evidence.
17. The submitted specification set documents at least one review/revision iteration.

## 10. Assumptions and Open Decisions

- A runtime LLM provider and model are selected through explicit configuration; providers requiring credentials may use environment variables, while local credential-free providers remain supported.
- A runtime embedding provider and model are selected through explicit configuration and must provide vectors compatible with the ChromaDB collection.
- Provider credentials are mandatory only for the selected provider when that provider requires authentication.
- ChromaDB will be used as the local vector store unless the approved plan documents a different persistence mode.
- Default chunk size, overlap, and retrieval top-k are implementation parameters that require documentation and test coverage.
- The final UI label for the two views may be Streamlit tabs or clearly separated sections.
- Exact citation formatting is flexible, but source file and chunk identity are mandatory.
- Langfuse SDK behavior and credential names must follow the official installed skill and installed package version; the implementation plan must document the chosen API.

## 11. Specification Review and Iteration Evidence

This specification was reviewed against the assignment after its initial drafting. The review resulted in explicit additions for:

- Installation and configuration of the official CrewAI and Langfuse skills.
- Provider-configurable embedding generation and ChromaDB retrieval.
- The complete assignment metric families for the `rag-evaluation-report` skill.
- Demonstrable configurable-provider/vector retrieval and exported Langfuse trace evidence.
- A dedicated release-gate task recording specification review or revision evidence.

No reviewed requirement was found to conflict with the constitution or implementation plan; Markdown remains optional, while TXT and PDF remain mandatory formats.
