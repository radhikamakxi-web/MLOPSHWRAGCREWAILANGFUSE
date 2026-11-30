# Agentic RAG Knowledge Assistant Constitution

## Purpose

This constitution establishes the non-negotiable engineering principles for the Agentic RAG Knowledge Assistant. It governs design, implementation, review, testing, operation, and documentation across the project.

## 1. Grounded RAG Answers

- Every factual answer must be supported by evidence retrieved from the approved knowledge corpus.
- Responses must distinguish retrieved evidence from model reasoning or general knowledge.
- The system must not fabricate documents, passages, facts, quotations, metadata, or citations.
- Retrieval quality and answer fidelity take priority over producing a fluent but unsupported response.
- The generation agent must use retrieved context before answering and must not silently override contradicted evidence.
- Where sources conflict, the response must describe the conflict and the supporting evidence rather than selecting a conclusion arbitrarily.

## 2. Citations and Source Transparency

- Every substantive factual claim must include a traceable citation to the relevant retrieved source.
- Citations must expose sufficient provenance to identify the document and, where available, section, page, chunk, and/or stable source identifier.
- The interface must present citations in a consistent format and make the supporting text inspectable.
- If a claim cannot be tied to retrieved evidence, it must not be presented as a factual conclusion.
- Citation generation must be derived from actual retrieval results; citation IDs must never be guessed or synthesized.

## 3. Evidence Sufficiency and Abstention

- The system must abstain when retrieved evidence is irrelevant, contradictory, incomplete, or insufficient to answer reliably.
- Abstention must be explicit, concise, and useful to the user.
- An abstention response must state that the answer is not supported by the available evidence and, where appropriate, suggest a narrower question or additional document.
- Repeated retrieval attempts must not be used to manufacture evidence.
- The system must maintain a defined evidence threshold and surface uncertainty instead of confidently extrapolating beyond it.

## 4. Document and Metadata Integrity

- Ingested documents must preserve source identity, provenance, and accurate document metadata.
- Metadata must include source name and origin where available, plus stable document and chunk identifiers.
- Re-ingestion must be deterministic and must not silently corrupt, duplicate, or overwrite approved source records.
- The ingestion pipeline must validate file type, content readability, encoding, required metadata, and chunk boundaries.
- Chunking must preserve coherent document context and must not combine unrelated documents.
- Any metadata normalization or transformation must be reproducible and documented.
- Retrieved records must be internally consistent: cited source metadata must match the stored document and chunk.
- Processing or retrieval failures must be explicit and must not produce misleading or unverifiable results.

## 5. Langfuse Observability

- Langfuse tracing is required for retrieval and generation operations, including agent workflows and tool calls where applicable.
- Traces must capture the minimum operational evidence needed to evaluate answer quality: request context, retrieval inputs and results, model calls, latency, errors, and outcome metadata.
- Sensitive content must not be written to logs or traces unless it has been explicitly approved and protected.
- Prompt versions, relevant configuration, and release identifiers must be recorded when available to support reproducibility.
- Observability must support debugging, evaluation, monitoring, and incident review without changing normal application behavior.
- Tracing and evaluation failures must be handled safely and must not expose credentials or become a silent dependency for core answer correctness.

## 6. Automated Testing

- Automated pytest tests are required for retrieval, grounding, citation integrity, abstention, metadata, and user-visible output behavior.
- Tests must include representative success cases, insufficient-evidence cases, conflicting evidence, malformed input, and retrieval failures.
- Citations in tests must be verified against real or controlled test fixtures rather than mocked claims.
- Deterministic unit tests must be separated from integration tests that depend on external services.
- External LLM, embedding, ChromaDB, Langfuse, and network dependencies must be isolated behind adapters or explicitly configurable in tests.
- The test suite must detect regressions in grounding, source mapping, schema validity, and abstention behavior.
- Tests must be maintained alongside specifications and implementation; passing tests are evidence, not a substitute for review.

## 7. Environment-Variable Secret Management

- API keys and provider credentials are required only when the selected provider requires authentication; local credential-free providers must remain supported.
- Missing required credentials must fail clearly and safely only for providers that explicitly require them.
- API keys, credentials, tokens, database locations, service endpoints, and environment-specific configuration must be supplied through environment variables or a compatible secure local secret mechanism.
- Secrets must never be committed to source control, written into specifications, embedded in prompts, or included in sample configuration values.
- Example configuration may contain variable names and clearly marked placeholders only.
- Dependencies on secrets must fail clearly and safely when required configuration is missing or invalid.
- Application code must not contain fallback secrets or production credentials.
- Trace and log configuration must be designed to prevent accidental secret disclosure.

## 8. Maintainability

- Components must have clear responsibilities and narrow interfaces, especially for ingestion, retrieval, orchestration, generation, tracing, and presentation.
- Configuration must be centralized, documented, type-safe where practical, and separated from business logic.
- The codebase must favor explicit and readable implementations over clever abstractions.
- Public functions and interfaces must have consistent naming and documented contracts.
- Avoid unnecessary dependencies and isolate optional integrations behind interfaces or adapters.
- Data schemas and prompt contracts must be versioned or explicitly identified when they affect behavior.
- Refactoring must preserve grounding, citation, abstention, metadata, observability, and test guarantees.

## 9. Specification-First Development

- Behavioral requirements must be specified before application implementation.
- Specifications must define user-visible behavior, evidence rules, failure modes, acceptance criteria, and testable constraints.
- Architectural and implementation decisions must derive from approved specifications and must not silently redefine requirements.
- Each implemented behavior must be traceable to a requirement and an automated test.
- Ambiguity must be resolved in the specification before implementation when it materially affects correctness or user trust.
- Application code will not be treated as documentation of intent when a specification exists.
- Constitution principles override implementation convenience and may only be changed through explicit, documented specification revision.
- Specifications must include evidence of at least one review or revision iteration, where material feedback changes or clarifies requirements.

## 10. Quality Gates

The following gates are mandatory before feature completion:

1. The behavior is covered by an approved specification.
2. Factual behavior is grounded in retrievable evidence.
3. Citations and source metadata are verified.
4. Insufficient-evidence behavior has an explicit abstention path.
5. Unit and integration test coverage includes the relevant success and failure cases.
6. Langfuse traces can be correlated with the user request and outcome.
7. Secret handling and environment configuration are validated.
8. Automated checks pass in a clean environment.

No feature may weaken these principles merely to improve demonstration output, speed, or convenience.
