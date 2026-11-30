# Agentic RAG Knowledge Assistant Implementation Tasks

## Task Rules

- Implement phases in dependency order.
- Complete and test each checkbox independently before starting dependent work.
- Do not mark a task complete until its implementation and relevant tests are finished.
- External-service tests require configuration only when a task explicitly calls for them.
- Specifications take precedence over implementation convenience.
- No task may weaken grounding, citation, abstention, metadata, secret, or observability requirements.

## Phase 0: Repository and Configuration Foundation

- [X]  **T001:** Create the recommended Python project structure (`app/`, `tests/`, `data/`, `evaluation/`, `reports/`, `specs/`, and skill directories).
- [X]  **T002:** Add dependency declarations for Python, Streamlit, CrewAI, a configurable LLM/embedding integration, ChromaDB, Langfuse, pytest, and PDF parsing.
- [X]  **T003:** Add `.env.example` containing provider, Langfuse, ChromaDB, chunking, retrieval, and observability variable names without secrets.
- [X]  **T004:** Update `.gitignore` to exclude `.env`, virtual environments, local ChromaDB data, caches, and generated runtime artifacts.
- [ ]  **T005:** Implement typed or validated environment/config loading in `app/config.py`, supporting credentialed providers and credential-free local providers.
- [ ]  **T006:** Add tests for missing required settings and clearly separated enabled, disabled, and mock observability modes.
- [X]  **T007:** Add the pytest configuration and shared test fixtures for temporary directories and fake dependencies.
- [ ]  **T008:** Add a minimal smoke entry point or health function that verifies configuration and module startup without external API calls.
- [X]  **T009:** Document the install and test commands in `README.md` in an initial setup section.

**Phase 0 acceptance:** a clean environment can install dependencies, load configuration, run the test suite, and execute the health/smoke check without contacting external services.

## Phase 1: Document Schemas and Validation

- [ ]  **T010:** Define shared chunk, source, ingestion-result, retrieval-result, and answer-result data contracts.
- [X]  **T011:** Implement file-extension validation for `.txt`, `.pdf`, and optionally `.md`.
- [X]  **T012:** Implement zero-byte file rejection and readable-text validation.
- [X]  **T013:** Implement unsupported-file error handling with a sanitized user-facing message.
- [X]  **T014:** Add tests for supported, unsupported, empty, and unreadable file inputs.
- [X]  **T015:** Implement deterministic stable source/document ID generation.
- [X]  **T016:** Add tests proving that re-ingestion uses deterministic IDs and does not silently duplicate logical source identifiers.

**Phase 1 acceptance:** validation and shared result types are testable independently and prevent unsupported or empty content from reaching parsing.

## Phase 2: Document Parsing and Chunking

- [X]  **T017:** Implement TXT parsing as a deterministic text extraction adapter.
- [X]  **T018:** Add TXT fixture tests for text extraction and source metadata.
- [X]  **T019:** Implement PDF parsing with page metadata where supported by the selected parser.
- [X]  **T020:** Add PDF fixture tests for readable text and page metadata; mark external parser limitations explicitly.
- [ ]  **T021:** Implement Markdown parsing if included in the initial supported format set.
- [ ]  **T022:** Add Markdown fixture tests if Markdown support is enabled.
- [X]  **T023:** Implement deterministic chunking with configurable chunk size and overlap.
- [X]  **T024:** Preserve document boundaries, chunk order, source file name, document ID, and chunk index.
- [X]  **T025:** Add chunk metadata tests covering required fields and missing optional page/section fields.
- [X]  **T026:** Implement an ingestion batch summary with success, partial-success, validation, and parsing outcomes.
- [X]  **T027:** Add tests proving that one chunk never combines text from two source documents.
- [X]  **T028:** Add tests proving zero-length and textless parsing output is rejected before chunk storage.

**Phase 2 acceptance:** all accepted fixtures become bounded chunks with complete source metadata and no cross-document chunk merging.

## Phase 3: ChromaDB and Embedding Integration

- [ ]  **T029:** Implement a ChromaDB configuration and collection initialization adapter.
- [ ]  **T030:** Implement an embedding adapter interface and at least one configurable provider implementation.
- [ ]  **T030A:** Select and configure the embedding model/provider, document whether credentials are required, and verify local or deterministic test operation.
- [ ]  **T031:** Add deterministic fake embeddings for unit tests.
- [ ]  **T032:** Implement document/chunk upsert behavior using stable document and chunk IDs.
- [ ]  **T033:** Add tests for collection initialization and temporary persistent storage.
- [ ]  **T034:** Add tests that stored metadata equals the source chunk metadata.
- [ ]  **T035:** Implement ingestion orchestration: validate → parse → chunk → embed → store.
- [ ]  **T036:** Add tests for partial batch success and per-file error reporting.
- [ ]  **T037:** Add tests for embedding and ChromaDB failure without false overall success.
- [ ]  **T038:** Implement safe cleanup or rollback behavior for failed batch storage where supported by the store adapter.
- [ ]  **T039:** Document the configured chunk size, overlap, collection name, and persistence directory in the README.

**Phase 3 acceptance:** valid files persist in a temporary ChromaDB store with matching metadata, while invalid or failed files produce controlled outcomes.

## Phase 4: Retrieval and Evidence Sufficiency

- [X]  **T040:** Implement a retrieval adapter that searches ChromaDB using the configured top-k.
- [X]  **T041:** Add tests that retrieval returns text and complete source metadata for a known fixture.
- [X]  **T043:** Add tests for relevant, irrelevant, weak, and empty retrieval results.
- [X]  **T044:** Implement evidence-sufficiency classification for answered and insufficient-evidence outcomes.
- [X]  **T042:** Implement configurable relevance/evidence threshold handling.
- [X]  **T045:** Add tests proving that relevant retrieved evidence is not replaced by general model knowledge.
- [ ]  **T046:** Implement contradictory-evidence detection or a clear uncertainty outcome for conflicting retrieved chunks.
- [ ]  **T047:** Add tests for conflicting evidence fixtures.
- [X]  **T048:** Implement retrieval error handling that returns a controlled failure rather than a model answer.
- [X]  **T049:** Add tests for ChromaDB unavailable/error response behavior.
- [X]  **T050:** Verify that retrieval response objects contain no synthetic or unreturned citation IDs.

**Phase 4 acceptance:** retrieval, sufficiency, conflict, and store failures have independently testable outcomes that cannot become fabricated answers.

## Phase 5: CrewAI Workflow

- [X]  **T051:** Implement a configurable CrewAI LLM/provider adapter compatible with the project's pinned SDK versions.
- [X]  **T051A:** Select and configure the runtime LLM provider/model. Ollama with `llama3.2:3b` is configured and verified with local and fake-provider operation.
- [X]  **T052:** Define the Retriever/Researcher agent and its instructions.
- [X]  **T053:** Define the Answer/Verifier agent and anti-hallucination instructions.
- [X]  **T054:** Define the researcher task with retrieval input and structured evidence expected output.
- [X]  **T055:** Define the answer/verifier task with only retrieved evidence and the original question.
- [X]  **T056:** Configure sequential CrewAI execution and pass validated result objects between tasks.
- [X]  **T057:** Implement a workflow input/output schema for question, evidence, citations, status, and abstention.
- [X]  **T058:** Implement citation validation against the exact retrieved chunk ID set.
- [X]  **T059:** Add tests that valid citations are accepted and fabricated citation IDs are rejected.
- [X]  **T060:** Implement abstention in the Answer/Verifier tool when evidence is insufficient or conflicting.
- [X]  **T061:** Add tests for answerable, unanswerable, and conflicting-evidence workflow fixtures using a deterministic fake LLM.
- [ ]  **T062:** Implement controlled handling for agent/task/model exceptions.
- [ ]  **T063:** Add tests for CrewAI/model failures that return no fabricated answer.
- [ ]  **T064:** Implement a workflow timeout or bounded-execution strategy where supported.
- [ ]  **T065:** Add a test for bounded execution or a controlled timeout outcome.

**Phase 5 acceptance:** the sequential CrewAI workflow returns grounded answers, explicit abstention, or controlled errors and rejects fabricated citations.

## Phase 6: Langfuse Observability

- [X]  **T066:** Implement a Langfuse observability adapter with enabled, disabled, and mocked modes.
- [X]  **T067:** Create a trace for each submitted question in enabled mode.
- [X]  **T068:** Record a sanitized request/session identifier and the submitted question on the trace.
- [X]  **T069:** Add nested observations for retrieval, CrewAI, and agent/task execution where supported.
- [X]  **T070:** Capture retrieval query and retrieved document/chunk metadata in observations.
- [X]  **T071:** Capture model name and token usage when available.
- [X]  **T072:** Capture latency and status for retrieval, crew, and generation operations.
- [X]  **T073:** Capture sanitized errors and failed-run status.
- [X]  **T074:** Implement secret/redaction rules for keys and unnecessary personal data.
- [X]  **T075:** Add tests proving disabled Langfuse mode has no required external calls.
- [X]  **T076:** Add tests proving mocked Langfuse captures the expected trace and nested event structure.
- [X]  **T077:** Implement degraded observability behavior that does not block core RAG answers unless the application is explicitly configured otherwise.
- [X]  **T078:** Export or document a successful Langfuse trace identifier or screenshot workflow.
- [X]  **T079:** Document Langfuse setup, confirmation steps, and trace evidence in `README.md`.

**Phase 6 acceptance:** each question can be traced, test and deployment modes are isolated, and sensitive values cannot be written to Langfuse observations.

## Phase 7: Streamlit UI

- [X]  **T080:** Implement the Knowledge Upload and Indexing tab/view.
- [X]  **T081:** Implement file selection for one or more supported files.
- [X]  **T082:** Display file names and per-file status: queued, processing, success, or error.
- [X]  **T083:** Display batch success, partial success, and sanitized error summaries.
- [X]  **T084:** Implement the Ask Questions tab/view.
- [X]  **T085:** Validate empty or whitespace-only questions in the UI.
- [X]  **T086:** Display visible processing state while retrieval and CrewAI execute.
- [X]  **T087:** Render grounded answer text and citation/source references.
- [X]  **T088:** Render inspectable supporting chunk text where available.
- [X]  **T089:** Render explicit insufficient-evidence abstention.
- [X]  **T090:** Render controlled retrieval, CrewAI, and observability errors.
- [X]  **T091:** Keep UI modules thin and delegate domain behavior to `app/` service modules.
- [X]  **T092:** Add UI-facing service tests or Streamlit tests for key answer and indexing states.
- [X]  **T093:** Add a repeatable manual test procedure for upload, answer, abstention, and trace verification.

**Phase 7 acceptance:** the UI clearly separates indexing and question answering and presents success, citations, abstention, partial success, and controlled errors.

## Phase 8: Evaluation Dataset and Test Corpus

- [ ]  **T094:** Create public or reproducible sample knowledge files in `data/sample-knowledge/`.
- [X]  **T095:** Create `evaluation/questions.jsonl` with three answerable, one unanswerable, and one multi-source or multi-chunk question.
- [X]  **T096:** Create `evaluation/expected_answers.jsonl` with expected answer points and source documents.
- [X]  **T097:** Validate JSONL schema and ensure each record has stable IDs and complete expected metadata.
- [X]  **T098:** Add tests that the dataset has exactly the required minimum question categories and unique IDs.
- [X]  **T099:** Implement a deterministic evaluation runner or pytest coverage for structural answer checks.
- [X]  **T100:** Add an answer-point rubric covering correctness, grounding, citation correctness, and abstention quality.
- [X]  **T101:** Ensure the runner does not fabricate judge or human metrics when only structural checks are available.
- [X]  **T102:** Document data provenance and any limitations of the sample knowledge corpus.

**Phase 8 acceptance:** at least five documented evaluation records exist and can be validated and run without inventing private or unsupported ground truth.

## Phase 9: Automated Test Completion

- [X]  **T103:** Implement test coverage for file type and empty-file validation.
- [X]  **T104:** Implement test coverage for chunking and metadata preservation.
- [X]  **T105:** Implement test coverage for known-question retrieval relevance.
- [X]  **T106:** Implement test coverage for unknown-question abstention.
- [X]  **T107:** Implement test coverage proving answer source references correspond to retrieved chunks.
- [X]  **T108:** Implement test coverage for mocked or disabled Langfuse behavior.
- [X]  **T109:** Implement one deterministic fake-LLM end-to-end health/smoke test.
- [X]  **T110:** Add a test command or script for unit-only and integration-enabled suites.
- [X]  **T111:** Run the complete test suite and record passed, skipped, and environment-blocked results.
- [X]  **T112:** Fix only test failures supported by specification or correct test fixtures; document external-service prerequisites.

**Phase 9 acceptance:** the assignment's minimum automated coverage is present and repeatable in a clean environment.

## Phase 10: Documentation and Operational Evidence

- [ ]  **T113:** Write the complete `README.md` setup instructions for Python dependencies and virtual environment.
- [ ]  **T114:** Document CrewAI installation/configuration and the selected LLM provider/model, including credential or local-model requirements.
- [ ]  **T115:** Document Langfuse local setup, trace confirmation, and disabled observability mode.
- [ ]  **T116:** Document Streamlit startup and sample upload/query procedure.
- [ ]  **T117:** Document test commands, external-service configuration, and expected outputs.
- [ ]  **T118:** Add a secrets-safety checklist and confirm no credentials are committed.
- [ ]  **T119:** Record at least one successful Langfuse trace identifier or screenshot in the repository.
- [ ]  **T120:** Record manual test evidence for upload, answer, abstention, and processing-state behavior.

**Phase 10 acceptance:** a clean evaluator can install dependencies, configure secrets, run tests, start the UI, and locate trace evidence using repository documentation.

## Phase 11: Evaluation Skill

- [X]  **T121:** Create `.agents/skills/rag-evaluation-report/SKILL.md` or `skills/rag-evaluation-report/SKILL.md`.
- [X]  **T122:** Add the skill frontmatter `user-invocable: true` and `disable-model-invocation: true`.
- [ ]  **T123:** State explicitly that the skill runs only upon an explicit user request.
- [ ]  **T124:** Define skill inputs: specifications, test results, evaluation dataset, configuration, and Langfuse summaries.
- [ ]  **T125:** Define the output path `reports/rag-evaluation-report.md`.
- [ ]  **T126:** Define applicable retrieval, generation/RAG, task, agent/workflow, operations, and privacy/safety metrics.
- [ ]  **T127:** Define unavailable-metric labeling and a ban on invented Langfuse or measured values.
- [ ]  **T128:** Define report sections for limitations, data quality, privacy, and recommended experiments.
- [ ]  **T129:** Add a test or static check for required skill frontmatter and explicit invocation wording.
- [ ]  **T130:** Verify that normal application startup and question answering never invoke the skill automatically.

**Phase 11 acceptance:** the evaluation skill is discoverable, explicitly user-invocable, and safely constrained against fabricating metrics.

## Phase 12: Final Evaluation Report and Release Gate

- [X]  **T131:** Run all automated tests and preserve the test output as evidence.
- [X]  **T132:** Run the evaluation dataset against the implemented application or its deterministic test harness.
- [ ]  **T133:** Export available Langfuse trace summaries or the successful trace identifier.
- [ ]  **T134:** Explicitly invoke `rag-evaluation-report` after testing and implementation.
- [ ]  **T135:** Generate `reports/rag-evaluation-report.md` with measured values only or explicit unavailable labels.
- [ ]  **T136:** Review the report for privacy, data-quality limitations, and honest metric coverage.
- [ ]  **T137:** Complete the traceability check: specification acceptance criteria map to implementation and tests.
- [ ]  **T137A:** Record evidence of at least one specification review/revision iteration in the spec folder or a clearly linked change summary.
- [ ]  **T138:** Re-run the clean-environment setup and smoke test.
- [ ]  **T139:** Package the repository as a ZIP for submission if required.
- [ ]  **T140:** Complete a final secrets scan and remove all credential-bearing local files from the submission package.

**Phase 12 acceptance:** the repository is runnable, traceable, tested, observed, explicitly evaluated, and free of committed secrets before submission.
