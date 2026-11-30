"""Offline test boundaries: never load local credentials or contact services."""
import socket

import dotenv
import pytest


_boundary = pytest.MonkeyPatch()


def pytest_configure(config):
    # Apply before test collection imports application modules/SDKs.
    _boundary.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    for name, value in {
        "LANGFUSE_ENABLED": "false",
        "LANGFUSE_PUBLIC_KEY": "",
        "LANGFUSE_SECRET_KEY": "",
        "CREWAI_DISABLE_TELEMETRY": "true",
        "OTEL_SDK_DISABLED": "true",
        "ANONYMIZED_TELEMETRY": "false",
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
    }.items():
        _boundary.setenv(name, value)

    def reject_network(*args, **kwargs):
        raise AssertionError("Network access is forbidden in automated tests; use a fake.")

    _boundary.setattr(socket.socket, "connect", reject_network)
    _boundary.setattr(socket.socket, "connect_ex", reject_network)
    _boundary.setattr(socket, "create_connection", reject_network)


def pytest_unconfigure(config):
    _boundary.undo()


@pytest.fixture
def embedding():
    from tests.fakes import FixtureEmbedding
    return FixtureEmbedding()


@pytest.fixture
def sample_document():
    from pathlib import Path
    return Path(__file__).resolve().parents[1] / "data/sample-knowledge/retrieval_sample.txt"


@pytest.fixture
def store(tmp_path, embedding):
    from app.retrieval import initialize_vector_store
    return initialize_vector_store(embedding, tmp_path / "chroma", "offline_tests")


@pytest.fixture
def llm():
    from tests.fakes import EvidenceLLM
    return EvidenceLLM()
