"""Configuration/input validation and bounded, non-secret-printing checks."""
from pathlib import Path
import re

import pytest
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject

from app.embeddings import DeterministicEmbedding
from app.ingestion import IngestionError, chunk_text, create_chunks, extract_text, ingest_file
from app.llm import OllamaProvider


@pytest.mark.parametrize("size,overlap", [(0, 0), (-1, 0), (10, -1), (10, 10), (10, 11)])
def test_invalid_chunk_configuration(size, overlap):
    with pytest.raises(ValueError):
        chunk_text("knowledge", size, overlap)


@pytest.mark.parametrize("dimension", [0, -1])
def test_invalid_embedding_dimension(dimension):
    with pytest.raises(ValueError, match="dimension"):
        DeterministicEmbedding(dimension)


@pytest.mark.parametrize("top_k", [0, -1])
@pytest.mark.integration
def test_invalid_retrieval_configuration(store, top_k):
    with pytest.raises(ValueError, match="top_k"):
        store.search("question", top_k=top_k)


@pytest.mark.parametrize("kwargs", [
    {"model_name": ""}, {"model_name": " "}, {"host": ""},
    {"host": "not-a-url"}, {"timeout_seconds": 0}, {"timeout_seconds": -1},
])
def test_invalid_llm_configuration(kwargs):
    with pytest.raises(ValueError):
        OllamaProvider(**kwargs)


def test_local_llm_requires_no_api_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    provider = OllamaProvider()
    assert provider.model_name == "llama3.2:3b"


def test_real_pdf_extraction_and_page_metadata(tmp_path):
    # Construct a valid text PDF using the existing PyPDF dependency, not a parser mock.
    writer = PdfWriter()
    expected = ("MLflow Tracking records metrics.", "Artifacts are output files.")
    for text in expected:
        page = writer.add_blank_page(width=300, height=200)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})
        })
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 12 Tf 20 100 Td ({text}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    path = tmp_path / "real.pdf"
    writer.write(path)
    text, pages = extract_text(path)
    assert all(item in text for item in expected)
    assert set(pages) == {1, 2}
    _, chunks = create_chunks(path)
    assert [c.page_number for c in chunks] == [1, 2]
    assert all(c.document_type == "pdf" and c.source_filename == "real.pdf" for c in chunks)
    assert [c.text for c in chunks] == list(expected)


def test_txt_extraction_exact_text(tmp_path):
    path = tmp_path / "text.txt"
    text = "Experiments record metrics.\nUnicode: café."
    path.write_text(text, encoding="utf-8")
    assert extract_text(path) == (text, {1: text})


@pytest.mark.parametrize("name,payload", [("bad.txt", b"\xff\xfe"), ("bad.pdf", b"not a PDF")])
def test_unreadable_inputs_report_controlled_errors(tmp_path, name, payload):
    path = tmp_path / name
    path.write_bytes(payload)
    with pytest.raises(IngestionError):
        extract_text(path)
    assert ingest_file(path).status == "error"


def test_chunk_overlap_preserves_order_and_content():
    text = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    chunks = chunk_text(text, 12, 3)
    assert chunks == [text[0:12], text[9:21], text[18:30], text[27:36]]
    assert chunks[0] + "".join(c[3:] for c in chunks[1:]) == text


def test_example_credentials_are_placeholders_only():
    from dotenv import dotenv_values
    root = Path(__file__).resolve().parents[1]
    values = dotenv_values(root / ".env.example")
    allowed = {None, "", "your-public-key", "your-secret-key"}
    # Do not include values in failure output.
    for name in ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        safe = values.get(name) in allowed
        assert safe, f"{name} must be an empty value or documented placeholder"
    assert values.get("LANGFUSE_ENABLED", "false").lower() == "false"


def test_source_files_have_no_recognizable_literal_provider_keys():
    root = Path(__file__).resolve().parents[1]
    pattern = re.compile(r"(?:[sp]k-lf-[0-9a-f-]{32,}|sk-(?:proj-)?[A-Za-z0-9_-]{32,})")
    paths = list((root / "app").glob("*.py")) + list((root / "specs").glob("*.md"))
    paths += [root / "README.md", root / ".env.example"]
    offending_paths = [str(path.relative_to(root)) for path in paths if pattern.search(path.read_text())]
    assert not offending_paths, f"Possible literal provider credentials in: {offending_paths}"


def test_ignore_rules_protect_local_secrets_and_artifacts():
    root = Path(__file__).resolve().parents[1]
    rules = set((root / ".gitignore").read_text().splitlines())
    assert {".env", ".env.*", "!.env.example", ".venv/", ".chroma/", "__pycache__/"} <= rules
