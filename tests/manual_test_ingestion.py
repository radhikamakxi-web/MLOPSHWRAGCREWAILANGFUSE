"""Manual verification of the document ingestion layer only."""

from pathlib import Path
import sys

project_root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(project_root))

from app.ingestion import create_chunks, extract_text, validate_file


def main() -> None:
    sample_path = project_root / "data" / "sample-knowledge" / "manual-verification.txt"

    source = validate_file(sample_path)
    extracted_text, _ = extract_text(sample_path)
    _, chunks = create_chunks(sample_path, chunk_size=300, chunk_overlap=30)

    print("Document ingestion manual verification")
    print("=" * 40)
    print(f"Source filename: {source.source_filename}")
    print(f"Document type: {source.document_type}")
    print(f"Document ID: {source.document_id}")
    print(f"Total extracted text length: {len(extracted_text)}")
    print(f"Number of chunks: {len(chunks)}")

    for chunk in chunks:
        print("-" * 40)
        print(f"Chunk ID: {chunk.chunk_id}")
        print(f"Chunk text: {chunk.text}")
        print(
            "Metadata: "
            f"{{source_filename={chunk.source_filename!r}, "
            f"document_type={chunk.document_type!r}, "
            f"document_id={chunk.document_id!r}, "
            f"chunk_index={chunk.chunk_index}, "
            f"page_number={chunk.page_number!r}}}"
        )


if __name__ == "__main__":
    main()
