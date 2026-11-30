from pathlib import Path

import pytest

from app.ingestion import (
    EmptyDocumentError,
    IngestionError,
    UnsupportedFileTypeError,
    chunk_text,
    create_chunks,
    ingest_file,
    ingest_files,
    validate_file,
)
import app.ingestion as ingestion


def test_valid_txt_ingestion(tmp_path: Path) -> None:
    file_path = tmp_path / "knowledge.txt"
    file_path.write_text("The library opens at nine.\nIt closes at five.", encoding="utf-8")

    source, chunks = create_chunks(file_path)

    assert source.source_filename == "knowledge.txt"
    assert source.document_type == "txt"
    assert len(chunks) >= 1
    assert "library" in chunks[0].text


def test_unsupported_file_is_rejected(tmp_path: Path) -> None:
    file_path = tmp_path / "notes.docx"
    file_path.write_bytes(b"not supported")

    with pytest.raises(UnsupportedFileTypeError):
        validate_file(file_path)


def test_empty_txt_file_is_rejected(tmp_path: Path) -> None:
    file_path = tmp_path / "empty.txt"
    file_path.write_bytes(b"")

    with pytest.raises(EmptyDocumentError):
        validate_file(file_path)


def test_whitespace_only_txt_file_is_rejected(tmp_path: Path) -> None:
    file_path = tmp_path / "whitespace.txt"
    file_path.write_text("  \n\t", encoding="utf-8")

    result = ingest_file(file_path)

    assert result.status == "error"
    assert "no readable text" in result.error.lower()


def test_chunk_creation_is_bounded_and_ordered() -> None:
    text = "A" * 240

    chunks = chunk_text(text, chunk_size=100, chunk_overlap=20)

    assert len(chunks) == 3
    assert all(len(chunk) <= 100 for chunk in chunks)
    assert chunks[0].startswith("A")


def test_chunk_metadata_is_preserved(tmp_path: Path) -> None:
    file_path = tmp_path / "source.txt"
    file_path.write_text("A" * 120, encoding="utf-8")

    source, chunks = create_chunks(file_path, chunk_size=50, chunk_overlap=10)

    assert len(chunks) == 3
    for chunk_index, chunk in enumerate(chunks):
        assert chunk.document_id == source.document_id
        assert chunk.source_filename == "source.txt"
        assert chunk.document_type == "txt"
        assert chunk.chunk_index == chunk_index
        assert chunk.chunk_id
        assert chunk.text


def test_re_ingestion_has_stable_document_and_chunk_ids(tmp_path: Path) -> None:
    file_path = tmp_path / "stable.txt"
    file_path.write_text("Repeatable document text.", encoding="utf-8")

    first_source, first_chunks = create_chunks(file_path)
    second_source, second_chunks = create_chunks(file_path)

    assert first_source.document_id == second_source.document_id
    assert [chunk.chunk_id for chunk in first_chunks] == [
        chunk.chunk_id for chunk in second_chunks
    ]


def test_pdf_extraction(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    file_path = tmp_path / "manual.pdf"
    file_path.write_bytes(b"%PDF-1.4 placeholder")

    class FakePage:
        def __init__(self, text: str) -> None:
            self.text = text

        def extract_text(self) -> str:
            return self.text

    class FakePdfReader:
        def __init__(self, path: str) -> None:
            assert path == str(file_path)

        pages = [FakePage("Page one has readable text."), FakePage("Page two continues.")]

    monkeypatch.setattr(ingestion, "PdfReader", FakePdfReader)

    source, chunks = create_chunks(file_path)

    assert source.document_type == "pdf"
    assert source.source_filename == "manual.pdf"
    assert len(chunks) == 2
    assert chunks[0].page_number == 1
    assert chunks[1].page_number == 2
    assert "readable text" in chunks[0].text


def test_pdf_with_no_readable_text_is_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    file_path = tmp_path / "empty.pdf"
    file_path.write_bytes(b"%PDF-1.4 placeholder")

    class FakePage:
        def extract_text(self) -> str:
            return "  "

    class FakePdfReader:
        def __init__(self, path: str) -> None:
            pass

        pages = [FakePage()]

    monkeypatch.setattr(ingestion, "PdfReader", FakePdfReader)

    with pytest.raises(EmptyDocumentError):
        create_chunks(file_path)


def test_ingestion_batch_reports_success_and_failure(tmp_path: Path) -> None:
    valid = tmp_path / "valid.txt"
    valid.write_text("Valid knowledge.", encoding="utf-8")
    invalid = tmp_path / "invalid.csv"
    invalid.write_text("not supported", encoding="utf-8")

    batch = ingest_files([valid, invalid])

    assert batch.successful == 1
    assert batch.failed == 1
    assert batch.results[0].status == "success"
    assert batch.results[1].status == "error"


def test_chunk_never_mixes_documents(tmp_path: Path) -> None:
    first = tmp_path / "first.txt"
    second = tmp_path / "second.txt"
    first.write_text("First document", encoding="utf-8")
    second.write_text("Second document", encoding="utf-8")

    _, first_chunks = create_chunks(first)
    _, second_chunks = create_chunks(second)

    assert all("Second document" not in chunk.text for chunk in first_chunks)
    assert all("First document" not in chunk.text for chunk in second_chunks)
