"""Provider-neutral grounded answer generation using existing retrieval results."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import math
import re
from urllib import request
from urllib.parse import urlparse

from app.retrieval import RetrievedChunk, VectorStore, retrieve_top_k


ABSTENTION_MESSAGE = (
    "I could not find sufficient information in the uploaded knowledge "
    "to answer this question."
)

SYSTEM_PROMPT = """You are a grounded RAG answer assistant.
Use only the supplied retrieved context to answer the user's question.
Do not use general pretrained knowledge, assumptions, or information outside the context.
Do not invent filenames, chunk IDs, source citations, or source references.
The application adds citations after generation from verified retrieval metadata.
If the context is irrelevant or does not contain sufficient evidence, respond exactly with:
I could not find sufficient information in the uploaded knowledge to answer this question.
Keep the answer concise and factual."""


class LLMProvider(ABC):
    """Provider-neutral interface for generating a grounded answer."""

    model_name: str

    @abstractmethod
    def generate(self, system_prompt: str, user_prompt: str) -> str:
        """Generate text from a system prompt and user prompt."""


class OllamaProvider(LLMProvider):
    """Ollama local chat provider using the local HTTP API."""

    def __init__(
        self,
        model_name: str = "llama3.2:3b",
        host: str = "http://127.0.0.1:11434",
        timeout_seconds: float = 120.0,
    ) -> None:
        if not model_name or not model_name.strip():
            raise ValueError("LLM model name is required.")
        endpoint = urlparse(host)
        if endpoint.scheme not in {"http", "https"} or not endpoint.hostname:
            raise ValueError("LLM host must be an HTTP(S) URL.")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("LLM timeout must be finite and greater than zero.")
        self.model_name = model_name
        self.host = host.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.last_usage_details: dict[str, int] | None = None

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        payload = json.dumps(
            {
                "model": self.model_name,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "stream": False,
                "options": {"temperature": 0},
            }
        ).encode("utf-8")

        req = request.Request(
            f"{self.host}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            with request.urlopen(req, timeout=self.timeout_seconds) as response:
                body = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            raise RuntimeError(
                f"Could not connect to Ollama or generate with model '{self.model_name}'."
            ) from exc

        message = body.get("message") or {}
        content = message.get("content")
        if not isinstance(content, str) or not content.strip():
            raise RuntimeError("Ollama returned an empty answer.")

        prompt_tokens = body.get("prompt_eval_count")
        completion_tokens = body.get("eval_count")
        usage: dict[str, int] = {}
        if isinstance(prompt_tokens, int):
            usage["input"] = prompt_tokens
        if isinstance(completion_tokens, int):
            usage["output"] = completion_tokens
        self.last_usage_details = usage or None

        return content.strip()


class FakeLLMProvider(LLMProvider):
    """Deterministic test provider with no live model dependency."""

    model_name = "fake-llm"

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        if "parameters, metrics, and artifacts" in user_prompt.lower():
            return "MLflow Tracking records parameters, metrics, and artifacts."
        if "mlflow tracking" in user_prompt.lower():
            return "MLflow Tracking records parameters, metrics, and artifacts."
        if "noevidence" in user_prompt.lower():
            return ABSTENTION_MESSAGE
        return ABSTENTION_MESSAGE


@dataclass(frozen=True)
class Citation:
    source_filename: str
    chunk_id: str
    document_type: str
    page_number: int | None = None


@dataclass(frozen=True)
class GroundedAnswer:
    question: str
    answer: str
    retrieved_chunks: tuple[RetrievedChunk, ...]
    sources: tuple[dict[str, str | int | float], ...]
    citations: tuple[Citation, ...]


def build_citations(retrieved_chunks: list[RetrievedChunk]) -> tuple[Citation, ...]:
    """Construct citations only from verified retrieval metadata."""
    citations: list[Citation] = []
    seen: set[tuple[str, str]] = set()

    for chunk in retrieved_chunks:
        source_filename = str(chunk.metadata.get("source_filename", ""))
        chunk_id = str(chunk.metadata.get("chunk_id", ""))
        document_type = str(chunk.metadata.get("document_type", ""))
        page_value = chunk.metadata.get("page_number")
        page_number = int(page_value) if isinstance(page_value, int) else None

        if not source_filename or not chunk_id:
            continue

        key = (source_filename, chunk_id)
        if key in seen:
            continue
        seen.add(key)
        citations.append(
            Citation(
                source_filename=source_filename,
                chunk_id=chunk_id,
                document_type=document_type,
                page_number=page_number,
            )
        )

    return tuple(citations)


def format_citations(citations: tuple[Citation, ...]) -> str:
    """Format metadata-derived citations for display."""
    if not citations:
        return ""

    lines = ["Sources:"]
    for citation in citations:
        suffix = f"; page {citation.page_number}" if citation.page_number is not None else ""
        lines.append(
            f"- {citation.source_filename} [chunk_id={citation.chunk_id}{suffix}]"
        )
    return "\n".join(lines)


def remove_untrusted_citation_text(answer: str) -> str:
    """Remove model-generated source/citation sections and keep the answer text."""
    kept: list[str] = []
    for line in answer.splitlines():
        normalized = line.strip().lower()
        if normalized.startswith(("sources:", "source:", "citations:", "citation:", "references:")):
            break
        kept.append(line)
    cleaned = "\n".join(kept).strip()
    # Inline provenance is not trustworthy either. Fail closed rather than
    # presenting freely generated filenames/IDs as application citations.
    if re.search(r"chunk[_ -]?id\s*[:=]|\b\S+\.(?:txt|pdf|md)\b", cleaned, re.IGNORECASE):
        return ABSTENTION_MESSAGE
    return cleaned or ABSTENTION_MESSAGE


def build_context(retrieved_chunks: list[RetrievedChunk]) -> str:
    """Construct a compact evidence block with source metadata."""
    if not retrieved_chunks:
        return "No relevant retrieved context was provided."

    sections: list[str] = []
    for index, chunk in enumerate(retrieved_chunks, start=1):
        metadata = chunk.metadata
        source = metadata.get("source_filename", "unknown")
        chunk_id = metadata.get("chunk_id", "unknown")
        sections.append(
            f"[Source {index}: {source}, chunk_id={chunk_id}]\n{chunk.text}"
        )
    return "\n\n".join(sections)


def answer_from_retrieved_chunks(
    provider: LLMProvider,
    question: str,
    retrieved_chunks: list[RetrievedChunk],
    evidence_distance_threshold: float = 0.60,
) -> GroundedAnswer:
    """Generate a grounded answer and citations from already-retrieved chunks."""
    if not question or not question.strip():
        raise ValueError("Question cannot be empty or whitespace-only.")

    relevant = [
        chunk
        for chunk in retrieved_chunks
        if chunk.distance <= evidence_distance_threshold
    ]

    if not relevant:
        return GroundedAnswer(
            question=question,
            answer=ABSTENTION_MESSAGE,
            retrieved_chunks=tuple(retrieved_chunks),
            sources=(),
            citations=(),
        )

    context = build_context(relevant)
    user_prompt = (
        "Retrieved context:\n"
        f"{context}\n\n"
        f"Question: {question}\n"
        "Answer using only the retrieved context above."
    )

    answer = remove_untrusted_citation_text(
        provider.generate(SYSTEM_PROMPT, user_prompt).strip()
    )

    citations = build_citations(relevant)
    if not answer or answer == ABSTENTION_MESSAGE or not citations:
        return GroundedAnswer(
            question=question,
            answer=ABSTENTION_MESSAGE,
            retrieved_chunks=tuple(relevant),
            sources=(),
            citations=(),
        )

    formatted_citations = format_citations(citations)
    return GroundedAnswer(
        question=question,
        answer=f"{answer}\n\n{formatted_citations}",
        retrieved_chunks=tuple(relevant),
        sources=tuple(chunk.metadata for chunk in relevant),
        citations=citations,
    )


def answer_question(
    store: VectorStore,
    provider: LLMProvider,
    question: str,
    top_k: int = 5,
    evidence_distance_threshold: float = 0.60,
) -> GroundedAnswer:
    """Retrieve evidence and generate an answer using only that evidence."""
    if not question or not question.strip():
        raise ValueError("Question cannot be empty or whitespace-only.")

    retrieved = retrieve_top_k(store, question, top_k=top_k)
    return answer_from_retrieved_chunks(
        provider=provider,
        question=question,
        retrieved_chunks=retrieved,
        evidence_distance_threshold=evidence_distance_threshold,
    )
