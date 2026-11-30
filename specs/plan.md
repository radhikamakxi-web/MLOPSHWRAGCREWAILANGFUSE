# Agentic RAG Knowledge Assistant Implementation Plan

## 1. Technical Approach

The application is a maintainable local Streamlit prototype built around a document-ingestion pipeline, ChromaDB retrieval, a sequential two-agent CrewAI workflow, and Langfuse observability.

The implementation will use:

- **Python** for application logic and tests.
- **Streamlit** for the two-view UI.
- **CrewAI** for researcher/retriever and answer/verifier agent orchestration.
- **Configurable LLM provider** for answer generation, through an adapter that supports remote credentialed providers or local credential-free models.
- **Configurable embedding provider/model** for vector generation, through an adapter independent from ingestion and retrieval contracts.
- **ChromaDB** for persistent local vector storage.
- **Langfuse** for traces and nested workflow observations.
- **pytest** for unit, integration, smoke, and contract tests.

The design prioritizes grounded answers, traceable citations, explicit abstention, source metadata integrity, and testability over feature breadth.

## 1A. Official Skill and Integration Setup

- Install and configure the official CrewAI skill supplied for the assignment before implementing `app/crew.py`.
- Install and configure the official Langfuse skill supplied for the assignment before implementing `app/observability.py`.
- Record the pinned SDK/package versions and credential names supported by those official integrations in the README and dependency configuration.
- Keep the student-created `rag-evaluation-report` skill separate and do not run it during ingestion or question answering.

## 2. Repository Architecture

The planned repository follows separated responsibilities:

```text
agentic-rag-assignment/
├── app/
│   ├── ui.py
│   ├── ingestion.py
│   ├── retrieval.py
│   ├── crew.py
│   ├── observability.py
│   └── config.py
├── data/sample-knowledge/
├── evaluation/
│   ├── questions.jsonl
│   └── expected_answers.jsonl
├── specs/
│   ├── constitution.md
│   ├── spec.md
│   ├── plan.md
│   └── tasks.md
├── .agents/skills/rag-evaluation-report/
│   └── SKILL.md
├── tests/
├── reports/
├── README.md
├── pyproject.toml
├── requirements.txt
└── .env.example
```

The exact package layout may vary, but module responsibilities must remain clear.

## 3. Module Responsibilities

### `app/config.py`

- Load environment variables and Streamlit/runtime configuration.
- Validate required variables for the selected embedding and LLM providers, ChromaDB, and Langfuse modes.
- Define defaults for chunk size, chunk overlap, retrieval top-k, provider names, model names, and observability mode.
- Use immutable or typed configuration objects where practical.
- Never return secret values into application traces or UI error messages.

### `app/ingestion.py`

- Validate selected files by extension and readable content.
- Reject zero-byte, unreadable, and unsupported files before processing.
- Parse TXT, PDF, and optionally Markdown content.
- Preserve document identity and available source metadata such as page or section.
- Split text into bounded chunks with documented size and overlap settings.
- Create deterministic document and chunk identifiers.
- Embed and persist chunks through a ChromaDB adapter.
- Return structured per-file success, partial-success, or error outcomes.

### `app/retrieval.py`

- Wrap ChromaDB collection lookup and similarity search.
- Accept a normalized question and configured top-k value.
- Return retrieved text together with source file, document ID, chunk ID, chunk index, and page or section metadata.
- Expose a testable evidence-sufficiency check.
- Convert dependency or query errors into explicit retrieval failures.
- Prevent an answer from using retrieval records that did not originate from the store.

### `app/crew.py`

- Configure a Retriever/Researcher agent and an Answer/Verifier agent.
- Define separate tasks for evidence collection and answer drafting/verification.
- Pass the question and retrieval result contract explicitly between tasks.
- Use sequential execution.
- Require the final task to output structured answer text, evidence/citation references, and abstention status.
- Reject final answers that cite chunks outside the retrieved result set.
- Wrap CrewAI exceptions in a controlled application-level outcome.

### `app/observability.py`

- Provide enabled, disabled, and mocked Langfuse operating modes.
- Create one trace per submitted question.
- Add sanitized request/session metadata.
- Create nested observations for retrieval, crew execution, agent tasks, and generation calls where supported by the selected SDK.
- Record latency and status for major steps.
- Record model name and token usage when the provider and SDK expose it.
- Redact secrets and unnecessary personal data.
- Return a trace ID or internal run ID when available for diagnostics and README evidence.

### `app/ui.py`

- Provide one tab/view for Knowledge Upload and Indexing.
- Provide one tab/view for Ask Questions.
- Display per-file names and processing statuses.
- Display batch success, partial success, and sanitized errors.
- Show visible processing state while CrewAI and retrieval run.
- Render answer status, supporting text/citations, insufficient-evidence abstention, and controlled failure states.
- Keep UI orchestration thin and delegate domain behavior to application modules.

## 4. Configuration Management

Environment variables will be the source for secrets and environment-specific settings. A `.env.example` file will contain variable names and clearly marked placeholders only.

Planned configuration includes:

- Selected embedding provider/model and any credentials required by that provider.
- Selected LLM provider/model and any credentials required by that provider.
- Local credential-free provider endpoint or model path when applicable.
- Langfuse public key and secret key.
- Langfuse host.
- Langfuse enable/disable mode.
- ChromaDB persistence directory.
- Collection name.
- Chunk size and overlap.
- Retrieval top-k.
- Retrieval/evidence threshold.
- Application log and observability limits.

Production or real credentials must never be committed. Missing credentials must produce explicit startup or request errors only when the selected provider requires authentication. Credential-free local providers and test doubles must operate without credential variables. Tests must use environment overrides or direct configuration fixtures rather than real credentials.

## 5. Data Flow

### 5.1 Upload and Ingestion Flow

1. The user selects one or more files in the Streamlit upload view.
2. The UI passes files to `app/ingestion.py`.
3. Each file is validated by extension and readable content.
4. TXT, PDF, or enabled Markdown parsing extracts text and available page/section metadata.
5. Text is chunked deterministically while preserving document boundaries and chunk order.
6. Every chunk receives stable document and chunk IDs plus source metadata.
7. The configured embedding provider generates a vector for each chunk.
8. Chunks and metadata are stored in ChromaDB.
9. The UI receives a structured batch result and shows success, partial success, or sanitized errors.

### 5.2 Question-Answer Flow

1. The user submits a natural-language question.
2. The UI validates that the question is non-empty and starts an end-to-end Langfuse trace.
3. The Retriever/Researcher task creates a retrieval query and searches ChromaDB.
4. Retrieved chunks are filtered or ranked by the configured top-k and evidence threshold.
5. An evidence summary and source metadata are passed to the CrewAI Answer/Verifier task.
6. The answer agent drafts an answer using only the retrieved context and identifies missing evidence.
7. The verifier checks that every factual claim has a matching citation and that citations refer only to retrieved chunks.
8. The final response classifies the result as answered, insufficient evidence, or workflow error.
9. The UI displays answer text, source references, retrieved supporting text, or explicit abstention.
10. Langfuse receives retrieval metadata, nested agent/task observations, generation metadata, status, latency, and errors.

## 6. CrewAI Workflow

### Agent 1: Retriever/Researcher

**Responsibility:** turn the user question into a retrieval request and report relevant indexed evidence.

**Task:**

- Receive the question and retrieval configuration.
- Query ChromaDB through the retrieval adapter.
- Select and return evidence chunks with source metadata.
- State whether the evidence appears sufficient to answer.
- Return a structured output rather than inventing facts.

### Agent 2: Answer/Verifier

**Responsibility:** generate a grounded answer or abstain.

**Task:**

- Receive the original question and researcher evidence only.
- Draft claims tied to retrieved chunk IDs.
- Detect missing evidence or conflicting sources.
- Verify citation completeness and source consistency.
- Return the abstention text if evidence is insufficient or contradictory.

### Process

- Use CrewAI sequential process execution.
- Do not call CrewAI for indexing.
- Pass typed or validated dictionaries/structured objects between tasks.
- Keep prompts concise and explicit about anti-hallucination behavior.
- Handle empty retrieval, model failure, task failure, and citation mismatch without exposing fabricated output.

## 6A. Provider Adapter Boundary

- Define narrow `EmbeddingProvider` and `LLMProvider` interfaces.
- Configure provider selection and credentials only outside retrieval, chunking, citation, and abstention logic.
- Support deterministic test implementations of both interfaces.
- Support local credential-free LLM and embedding runtimes when the selected adapter is available.
- Changing provider or model must require configuration changes and adapter implementation only, not redesign of CrewAI task contracts or the ChromaDB pipeline.

## 6B. Runtime LLM Selection

The recommended runtime LLM is a local Ollama model: `llama3.2:3b`.

Ollama is the preferred first choice because it satisfies the assignment without
requiring API credentials or usage charges, works locally after model download,
and provides an OpenAI-compatible local endpoint that can later be isolated behind
the project's `LLMProvider` adapter.

### Recommended model profile

- Model: `llama3.2:3b`
- Approximate model storage: 2-3 GB
- Minimum practical RAM: 8 GB
- Recommended RAM: 16 GB
- CPU fallback: supported, but slower
- Apple Silicon: a common M-series Mac should run the model adequately

A smaller model such as `qwen2.5:1.5b` may be used for constrained machines,
while `qwen2.5:3b` or `llama3.1:8b` may be considered if higher answer quality
is needed and sufficient hardware is available.

### Hosted alternative

A hosted API remains an acceptable alternative for users who prefer higher
quality or faster generation and can provide provider credentials and budget.
The selected provider must be configured only through the LLM adapter and
must never require redesign of retrieval or ingestion code.

CrewAI and Langfuse will remain provider-neutral. They should instrument or
call the selected adapter rather than depending directly on one runtime vendor.
Final model, provider, and pinning decisions must be recorded in the README
before live-answer generation is implemented.

## 7. Document and Metadata Integrity

ChromaDB records and returned retrieval objects must preserve:

- Document ID.
- Source file name.
- Chunk ID.
- Chunk index.
- Chunk text.
- File type.
- Ingestion timestamp.
- Page or section metadata when available.

Before storage, the ingestion pipeline will validate identifier uniqueness, non-empty text, metadata completeness, and chunk boundaries. Re-ingestion behavior must use the documented deterministic ID strategy and must not silently create duplicate logical records.

## 8. Observability Approach

Langfuse will be integrated behind `app/observability.py` so that tracing can be disabled or mocked in tests.

The per-question trace will contain:

- A trace identifier.
- A sanitized request/session identifier.
- The submitted question.
- Retrieval query and returned document/chunk metadata.
- Retriever and answer/verifier task observations.
- Generation model name and token usage when available.
- Major-step latency and status.
- Sanitized errors and failed-run status.

The implementation will avoid tracing API keys, secret values, and unnecessary personal data. Trace payload limits should prevent storing excessive document text. If Langfuse is unavailable, the application may continue with core RAG behavior only when observability mode is explicitly configured for degraded operation; test and production failures must remain visible.

Langfuse setup, SDK usage, trace verification, and an identifier/screenshot example will be documented in the README.

## 9. Testing Strategy

### Unit Tests

pytest unit tests will cover:

- Supported and unsupported file extensions.
- Zero-byte and textless file validation.
- TXT, PDF, and Markdown parsing fixtures.
- Deterministic chunking and chunk boundaries.
- Source, document, chunk, and page/section metadata preservation.
- Re-ingestion duplicate prevention.
- Retrieval result schema and insufficient-evidence classification.
- Citation validation against actual retrieved chunk IDs.
- Abstention behavior for unanswerable fixtures.
- Configuration validation and missing-secret behavior.
- Langfuse disabled and mocked modes.

### Integration Tests

Integration tests will use:

- A temporary ChromaDB directory and collection.
- Controlled local documents.
- A fake embedding provider or deterministic test embeddings where practical.
- A fake LLM/CrewAI test double for repeatable answer behavior.
- Mocked Langfuse events or a local SDK test sink.

External integration tests may be separately marked and require real environment configuration. Core tests must not depend on network access or paid API usage.

### Smoke and Health Test

A deterministic main-path test will:

1. Ingest a small fixture document.
2. Retrieve evidence for a known question.
3. Execute a fake CrewAI answer workflow.
4. Verify a cited answer or controlled abstention.
5. Verify that observability calls occur only according to configured mode.

### UI Testing

Where practical, test underlying UI-facing service functions rather than relying solely on browser automation. Manual Streamlit checks will verify:

- Two clearly separated views.
- File status and batch outcome display.
- Processing state during a query.
- Visible citations and supporting text.
- Clear abstention and error states.

### Repeatable Evaluation

The evaluation dataset will contain five JSONL records:

- Three answerable questions.
- One unanswerable question.
- One multi-chunk or multi-document question.

Each record will include expected answer points and source documents. pytest or an evaluation script may calculate deterministic structural checks. Judgment-based metrics require explicit human or judge instrumentation and must not be fabricated.

## 10. Failure and Abstention Strategy

The application must explicitly distinguish:

- File validation errors.
- Parsing and embedding failures.
- Partial indexing success.
- Retrieval failures.
- Insufficient evidence.
- Conflicting evidence.
- CrewAI/model errors.
- Observability failures.

Retrieval failures must not be converted into model-generated answers. Insufficient evidence must return the abstention response or an equivalent clearly uncertain outcome. Conflicting evidence must be disclosed. Langfuse degradation must not expose secrets or silently affect citation correctness.

## 11. Evaluation and Reports

The project will include a `rag-evaluation-report` skill with the required frontmatter and explicit invocation behavior.

The skill will read:

- The approved specifications.
- pytest test results.
- Evaluation datasets and rubrics.
- Runtime/application configuration with secrets removed.
- Available Langfuse trace summaries or explicitly exported identifiers.

The generated report will consider applicable retrieval metrics: Recall@k, Precision@k, Hit Rate@k, MRR, nDCG, context relevance, and chunk coverage. It will consider generation/RAG metrics: faithfulness/groundedness, answer relevance, context utilization, citation correctness, citation completeness, and unsupported-claim rate. It will consider task and agent metrics: correctness, abstention quality, human preference/rubric score, tool/retrieval failures, retries, trace completeness, step/end-to-end latency, and cost/token usage. It will consider operations and safety: upload success, indexing latency, throughput, error rate, resource use, prompt-injection detection, leakage checks, secret exposure, and PII handling. Every unavailable metric must be labeled unavailable with collection guidance rather than fabricated.

## 12. Security and Privacy Controls

- Never commit real API keys or trace credentials.
- Keep `.env` and credential-bearing local files untracked.
- Redact API keys and sensitive environment values from logs and traces.
- Do not send unnecessary personal data to Langfuse or the model provider.
- Sanitize UI errors before displaying them.
- Prefer local ChromaDB persistence and public sample data for assignment demonstrations.

## 13. Maintainability and Dependencies

Dependencies should be pinned or constrained in `pyproject.toml` or `requirements.txt`. Optional integrations should be isolated behind adapters.

The implementation should favor:

- Small functions with clear contracts.
- Typed configuration and response models where practical.
- A thin Streamlit UI.
- Explicit dataclasses or Pydantic-style schemas for chunks and workflow outcomes.
- Centralized prompt and model configuration.
- Small modules instead of broad orchestration classes.
- Comments only for non-obvious integrity or anti-hallucination rules.

## 14. Implementation Sequencing

Implementation will follow the specification and task breakdown in this order:

1. Project setup and configuration management.
2. Shared schemas and test fixtures.
3. File validation and document parsing.
4. Chunking and metadata preservation.
5. ChromaDB and embedding integration.
6. Retrieval and evidence-sufficiency logic.
7. CrewAI agent/task workflow.
8. Langfuse instrumentation.
9. Streamlit upload and question views.
10. Automated tests and evaluation assets.
11. README and manual test evidence.
12. Explicit evaluation-skill invocation and report generation.

## 15. Validation Gates

Before implementation tasks are considered complete:

1. Every in-scope specification requirement maps to a task and test.
2. Supported uploads, metadata, and citations are verified with fixtures.
3. Answerable and unanswerable behavior is demonstrated.
4. CrewAI execution is sequential and observable.
5. Langfuse can be enabled, disabled, or mocked.
6. Automated tests pass in a clean environment with documented external configuration.
7. The repository contains no application secrets.
8. A trace ID or screenshot can demonstrate a successful question run.
9. The evaluation skill exists with the required frontmatter and explicit invocation behavior.
10. A generated report honestly distinguishes measured and unavailable metrics.
