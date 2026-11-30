"""Document validation, text extraction, and chunk generation.

This module is provider-independent: it does not embed text or store vectors.
"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Iterable

from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".txt", ".pdf"}
DEFAULT_CHUNK_SIZE = 1000
DEFAULT_CHUNK_OVERLAP = 150


class IngestionError(ValueError):
    """Base exception for document validation and extraction failures."""


class UnsupportedFileTypeError(IngestionError):
    """Raised when a file extension is not supported."""


class EmptyDocumentError(IngestionError):
    """Raised when a file has no readable text."""


@dataclass(frozen=True)
class SourceDocument:
    document_id: str
    source_filename: str
    document_type: str


@dataclass(frozen=True)
class DocumentChunk:
    document_id: str
    source_filename: str
    document_type: str
    chunk_id: str
    chunk_index: int
    text: str
    page_number: int | None = None


@dataclass(frozen=True)
class IngestionResult:
    source_filename: str
    status: str
    chunks: tuple[DocumentChunk, ...] = ()
    error: str | None = None


@dataclass(frozen=True)
class IngestionBatchResult:
    successful: int
    failed: int
    results: tuple[IngestionResult, ...]


def validate_file(path: str | Path) -> SourceDocument:
    """Validate a supported, readable, non-empty document."""
    file_path = Path(path)

    if not file_path.exists() or not file_path.is_file():
        raise IngestionError(f"File does not exist: {file_path.name}")

    extension = file_path.suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFileTypeError(
            f"Unsupported file type '{extension or 'no extension'}'. "
            "Supported types: .txt and .pdf."
        )

    if file_path.stat().st_size == 0:
        raise EmptyDocumentError("The uploaded file is empty.")

    file_bytes = file_path.read_bytes()
    if not file_bytes:
        raise EmptyDocumentError("The uploaded file is empty.")

    document_id = sha256(file_bytes).hexdigest()
    return SourceDocument(
        document_id=document_id,
        source_filename=file_path.name,
        document_type=extension.lstrip("."),
    )


def extract_text(path: str | Path) -> tuple[str, dict[int, str]]:
    """Extract text and page-level text for TXT or PDF files."""
    file_path = Path(path)
    source = validate_file(file_path)

    if source.document_type == "txt":
        try:
            text = file_path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise IngestionError("The TXT file is not valid UTF-8 text.") from exc
        except OSError as exc:
            raise IngestionError("The TXT file could not be read.") from exc

        if not text.strip():
            raise EmptyDocumentError("The TXT file contains no readable text.")
        return text, {1: text}

    try:
        reader = PdfReader(str(file_path))
        pages: dict[int, str] = {}
        for page_index, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            if page_text.strip():
                pages[page_index] = page_text

        text = "\n".join(pages.values())
    except Exception as exc:
        raise IngestionError("The PDF file could not be parsed.") from exc

    if not text.strip():
        raise EmptyDocumentError("The PDF contains no readable text.")

    return text, pages


def chunk_text(
    text: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> list[str]:
    """Split text into bounded, deterministically ordered chunks."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero.")
    if chunk_overlap < 0:
        raise ValueError("chunk_overlap cannot be negative.")
    if chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size.")

    normalized = "\n".join(line.rstrip() for line in text.splitlines()).strip()
    if not normalized:
        return []

    chunks: list[str] = []
    start = 0
    while start < len(normalized):
        end = min(start + chunk_size, len(normalized))
        chunks.append(normalized[start:end].strip())
        if end == len(normalized):
            break
        start = end - chunk_overlap

    return [chunk for chunk in chunks if chunk]


def create_chunks(
    path: str | Path,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> tuple[SourceDocument, tuple[DocumentChunk, ...]]:
    """Extract and chunk a document while preserving source metadata."""
    file_path = Path(path)
    source = validate_file(file_path)
    text, pages = extract_text(file_path)

    chunks: list[DocumentChunk] = []

    if source.document_type == "txt":
        text_chunks = chunk_text(text, chunk_size, chunk_overlap)
        for chunk_index, chunk in enumerate(text_chunks):
            chunk_payload = f"{source.document_id}:{chunk_index}:{chunk}".encode("utf-8")
            chunk_id = sha256(chunk_payload).hexdigest()[:20]
            chunks.append(
                DocumentChunk(
                    document_id=source.document_id,
                    source_filename=source.source_filename,
                    document_type=source.document_type,
                    chunk_id=chunk_id,
                    chunk_index=chunk_index,
                    text=chunk,
                    page_number=1,
                )
            )
    else:
        chunk_index = 0
        for page_number in sorted(pages):
            page_chunks = chunk_text(pages[page_number], chunk_size, chunk_overlap)
            for page_chunk in page_chunks:
                chunk_payload = (
                    f"{source.document_id}:{chunk_index}:{page_chunk}"
                ).encode("utf-8")
                chunk_id = sha256(chunk_payload).hexdigest()[:20]
                chunks.append(
                    DocumentChunk(
                        document_id=source.document_id,
                        source_filename=source.source_filename,
                        document_type=source.document_type,
                        chunk_id=chunk_id,
                        chunk_index=chunk_index,
                        text=page_chunk,
                        page_number=page_number,
                    )
                )
                chunk_index += 1

    if not chunks:
        raise EmptyDocumentError("The document contains no text suitable for chunking.")

    return source, tuple(chunks)


def ingest_file(
    path: str | Path,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> IngestionResult:
    """Ingest one document and return a structured success or error result."""
    file_path = Path(path)
    try:
        _, chunks = create_chunks(file_path, chunk_size, chunk_overlap)
        return IngestionResult(
            source_filename=file_path.name,
            status="success",
            chunks=chunks,
        )
    except (IngestionError, ValueError, OSError) as exc:
        return IngestionResult(
            source_filename=file_path.name,
            status="error",
            error=str(exc),
        )


def ingest_files(
    paths: Iterable[str | Path],
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> IngestionBatchResult:
    """Process multiple documents and summarize successful and failed files."""
    results = tuple(
        ingest_file(path, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        for path in paths
    )
    successful = sum(result.status == "success" for result in results)
    failed = sum(result.status == "error" for result in results)
    return IngestionBatchResult(
        successful=successful,
        failed=failed,
        results=results,
    )
