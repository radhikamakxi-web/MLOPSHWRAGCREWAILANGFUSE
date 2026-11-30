"""Thin Streamlit interface over existing ingestion and CrewAI RAG components."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import tempfile

import streamlit as st

from app.crew import CrewRAGWorkflow
from app.embeddings import SentenceTransformerEmbedding
from app.ingestion import (
    EmptyDocumentError,
    IngestionError,
    UnsupportedFileTypeError,
)
from app.llm import OllamaProvider
from app.retrieval import VectorStore, initialize_vector_store
from app.observability import get_observability


SUPPORTED_UPLOAD_EXTENSIONS = {"txt", "pdf"}
PROJECT_ROOT = Path(__file__).resolve().parents[1]
CHROMA_DIRECTORY = PROJECT_ROOT / ".chroma" / "rag_knowledge"
COLLECTION_NAME = "rag_knowledge"


def get_file_extension(filename: str) -> str:
    """Return a lowercase file extension without a leading dot."""
    return Path(filename).suffix.lower().lstrip(".")


def validate_upload_filename(filename: str) -> str:
    """Validate UI-selected file names without duplicating parsing logic."""
    if not filename:
        raise UnsupportedFileTypeError("No filename was provided.")

    extension = get_file_extension(filename)
    if extension not in SUPPORTED_UPLOAD_EXTENSIONS:
        raise UnsupportedFileTypeError(
            f"Unsupported file type '.{extension or 'unknown'}'. "
            "Supported types: PDF and TXT."
        )
    return extension


@dataclass
class IndexedUpload:
    """UI-facing summary returned after existing ingestion/indexing completes."""

    filename: str
    chunk_count: int


@st.cache_resource(show_spinner=False)
def get_embedding_provider() -> SentenceTransformerEmbedding:
    return SentenceTransformerEmbedding()


@st.cache_resource(show_spinner=False)
def get_vector_store() -> VectorStore:
    embedding = get_embedding_provider()
    CHROMA_DIRECTORY.mkdir(parents=True, exist_ok=True)
    return initialize_vector_store(
        embedding_provider=embedding,
        persist_directory=CHROMA_DIRECTORY,
        collection_name=COLLECTION_NAME,
    )


@st.cache_resource(show_spinner=False)
def get_llm_provider() -> OllamaProvider:
    return OllamaProvider(model_name="llama3.2:3b")


@st.cache_resource(show_spinner=False)
def get_crew_workflow() -> CrewRAGWorkflow:
    return CrewRAGWorkflow(
        store=get_vector_store(),
        llm_provider=get_llm_provider(),
        top_k=3,
        crew_llm="ollama/llama3.2:3b",
        observability=get_observability(),
    )


def index_uploaded_file(uploaded_file, store: VectorStore) -> IndexedUpload:
    """Save a Streamlit upload temporarily and reuse existing validation/indexing."""
    filename = uploaded_file.name
    validate_upload_filename(filename)

    file_bytes = uploaded_file.getvalue()
    if not file_bytes:
        raise EmptyDocumentError("The uploaded file is empty.")

    try:
        # Preserve provenance while preventing upload names from escaping the
        # isolated directory. The parser sees the original basename, not tmpXYZ.
        with tempfile.TemporaryDirectory(prefix="rag-upload-") as directory:
            temporary_path = Path(directory) / Path(filename.replace("\\", "/")).name
            temporary_path.write_bytes(file_bytes)
            indexed_count = store.index_document(
                temporary_path,
                chunk_size=1000,
                chunk_overlap=150,
            )
    except (IngestionError, OSError, RuntimeError) as exc:
        raise RuntimeError(f"Could not index '{filename}'.") from exc

    if indexed_count <= 0:
        raise RuntimeError(f"Could not index '{filename}'. No chunks were stored.")

    return IndexedUpload(filename=filename, chunk_count=indexed_count)


def render_knowledge_upload_tab() -> None:
    st.subheader("Knowledge Upload")
    st.caption("Upload PDF or TXT documents, then index them into the knowledge base.")

    uploads = st.file_uploader(
        "Choose one or more PDF or TXT files",
        type=["pdf", "txt"],
        accept_multiple_files=True,
    )

    if not uploads:
        st.info("Select one or more PDF or TXT files to begin.")
        return

    if st.button("Index documents", type="primary"):
        store = get_vector_store()
        successes: list[IndexedUpload] = []

        for uploaded_file in uploads:
            status = st.status(f"Processing {uploaded_file.name}...", expanded=False)
            try:
                success = index_uploaded_file(uploaded_file, store)
                successes.append(success)
                status.update(
                    label=f"Indexed {success.filename}: {success.chunk_count} chunks",
                    state="complete",
                )
            except UnsupportedFileTypeError as exc:
                status.update(label=f"Unsupported file '{uploaded_file.name}'", state="error")
                st.error(f"Unsupported file '{uploaded_file.name}': {exc}")
            except EmptyDocumentError as exc:
                status.update(label=f"Empty file '{uploaded_file.name}'", state="error")
                st.error(f"Empty file '{uploaded_file.name}': {exc}")
            except IngestionError as exc:
                status.update(label=f"Could not extract '{uploaded_file.name}'", state="error")
                st.error(f"Could not extract '{uploaded_file.name}': {exc}")
            except RuntimeError as exc:
                status.update(label=f"Could not index '{uploaded_file.name}'", state="error")
                st.error(str(exc))

        if successes:
            st.session_state["knowledge_indexed"] = True
            st.caption(
                f"Successfully indexed {len(successes)} of {len(uploads)} selected documents."
            )


def render_ask_questions_tab() -> None:
    st.subheader("Ask Questions")

    question = st.text_input("Your question")

    if st.button("Ask", type="primary"):
        if not question or not question.strip():
            st.error("Enter a question before asking.")
            return

        with st.spinner("Searching uploaded knowledge..."):
            try:
                result = get_crew_workflow().run(question.strip())
            except Exception as exc:
                st.error("The CrewAI RAG workflow could not complete.")
                st.caption(str(exc))
                return

        st.markdown("### Answer")
        st.write(result.answer.answer)

        st.markdown("### Citations")
        if result.answer.citations:
            for citation in result.answer.citations:
                page = f", page {citation.page_number}" if citation.page_number is not None else ""
                st.markdown(
                    f"- **{citation.source_filename}** — "
                    f"chunk ID: `{citation.chunk_id}`{page}"
                )
        else:
            st.info("No citations were produced because the answer was abstained.")

        if result.retrieved_chunks:
            st.markdown("### Supporting Retrieved Chunks")
            for index, chunk in enumerate(result.retrieved_chunks, start=1):
                source = chunk.metadata.get("source_filename", "unknown")
                chunk_id = chunk.metadata.get("chunk_id", "unknown")
                with st.expander(f"Source {index}: {source} — chunk {chunk_id}"):
                    st.write(chunk.text)


def main() -> None:
    st.set_page_config(page_title="Agentic RAG Knowledge Assistant", layout="wide")
    st.title("Agentic RAG Knowledge Assistant")

    knowledge_tab, questions_tab = st.tabs(["Knowledge Upload", "Ask Questions"])

    with knowledge_tab:
        render_knowledge_upload_tab()

    with questions_tab:
        render_ask_questions_tab()


if __name__ == "__main__":
    main()
