from pathlib import Path

import pytest

from app.ingestion import EmptyDocumentError, UnsupportedFileTypeError, create_chunks
from app.ui import get_file_extension, index_uploaded_file, validate_upload_filename


class UploadedFile:
    def __init__(self, name: str, content: bytes) -> None:
        self.name = name
        self._content = content

    def getvalue(self) -> bytes:
        return self._content


class ExistingIndexingStore:
    """Test double that calls the existing ingestion chunk implementation."""

    def index_document(self, file_path: str | Path, chunk_size: int, chunk_overlap: int) -> int:
        _, chunks = create_chunks(file_path, chunk_size, chunk_overlap)
        return len(chunks)


def test_valid_txt_extension_is_accepted() -> None:
    assert get_file_extension("knowledge.txt") == "txt"
    assert validate_upload_filename("knowledge.txt") == "txt"


def test_valid_pdf_extension_is_accepted() -> None:
    assert validate_upload_filename("manual.pdf") == "pdf"


def test_unsupported_ui_upload_is_rejected() -> None:
    with pytest.raises(UnsupportedFileTypeError):
        validate_upload_filename("notes.docx")


def test_empty_ui_upload_is_rejected() -> None:
    uploaded = UploadedFile("empty.txt", b"")

    with pytest.raises(EmptyDocumentError):
        index_uploaded_file(uploaded, ExistingIndexingStore())


def test_uploaded_txt_uses_existing_ingestion_and_returns_chunk_count() -> None:
    uploaded = UploadedFile("knowledge.txt", b"MLflow tracks experiments.\nMLflow records metrics.")

    result = index_uploaded_file(uploaded, ExistingIndexingStore())

    assert result.filename == "knowledge.txt"
    assert result.chunk_count >= 1
