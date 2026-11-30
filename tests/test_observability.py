import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from app import observability as observability_module
from app.observability import LangfuseObservability, MockObservability


MOCK_PUBLIC_KEY = "mock-public-credential"
MOCK_SECRET_KEY = "mock-secret-credential"


@pytest.fixture(autouse=True)
def isolated_observability_environment(monkeypatch, caplog, capsys):
    # Shared conftest disables dotenv before collection; also isolate from_env.
    monkeypatch.setattr(observability_module, "load_dotenv", lambda: False)
    for name in (
        "LANGFUSE_ENABLED", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY",
        "LANGFUSE_BASE_URL", "LANGFUSE_HOST",
    ):
        monkeypatch.delenv(name, raising=False)
    yield
    captured = capsys.readouterr()
    for credential in (MOCK_PUBLIC_KEY, MOCK_SECRET_KEY):
        assert credential not in caplog.text + captured.out + captured.err


@pytest.fixture
def sdk(monkeypatch):
    root = MagicMock(name="root_context")
    child = MagicMock(name="child_context")
    root.__exit__.return_value = False
    child.__exit__.return_value = False
    client = Mock(name="offline_langfuse_client")
    client.create_trace_id.return_value = "mock-trace-id"
    client.start_as_current_observation.side_effect = [root, child]
    get_client = Mock(return_value=client)
    monkeypatch.setitem(sys.modules, "langfuse", SimpleNamespace(get_client=get_client))
    monkeypatch.setenv("LANGFUSE_ENABLED", "true")
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", MOCK_PUBLIC_KEY)
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", MOCK_SECRET_KEY)
    return SimpleNamespace(client=client, root=root, child=child, get_client=get_client)


def _sdk_failure():
    # Deliberately sensitive-looking mock message: never print SDK exceptions.
    return RuntimeError(f"SDK failed: {MOCK_PUBLIC_KEY} {MOCK_SECRET_KEY}")


def _exercise_noop(observability):
    with observability.observe_question("mock question", request_id="mock-request") as context:
        assert context.request_id == "mock-request"
        with context.span("retrieval", input={"query": "mock"}, as_type="retriever") as span:
            span.update(output={"count": 1})
        with context.generation("answer", input="mock", model="mock-model") as generation:
            generation.update(output="mock answer")
        context.set_error("mock error", metadata={"stage": "mock"})
        context.set_success(output="mock answer", metadata={"count": 1})
    observability.flush()


@pytest.mark.parametrize("flag", [None, "", "false", "0", "off", "no", "invalid"])
def test_disabled_mode_makes_no_sdk_calls(monkeypatch, sdk, flag):
    if flag is None:
        monkeypatch.delenv("LANGFUSE_ENABLED")
    else:
        monkeypatch.setenv("LANGFUSE_ENABLED", flag)
    adapter = LangfuseObservability.from_env()
    _exercise_noop(adapter)
    assert adapter.enabled is False
    sdk.get_client.assert_not_called()
    assert sdk.client.mock_calls == []


@pytest.mark.parametrize("flag", ["true", "1", "yes", "on", " TRUE "])
def test_enabled_flags_initialize_mock_sdk(monkeypatch, sdk, flag):
    monkeypatch.setenv("LANGFUSE_ENABLED", flag)
    assert observability_module.get_observability().enabled is True
    sdk.get_client.assert_called_once_with()


@pytest.mark.parametrize("missing", ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "both"])
@pytest.mark.parametrize("value", [None, ""])
def test_missing_credentials_degrade_without_sdk_calls(monkeypatch, sdk, missing, value):
    names = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY") if missing == "both" else (missing,)
    for name in names:
        if value is None:
            monkeypatch.delenv(name)
        else:
            monkeypatch.setenv(name, value)
    adapter = LangfuseObservability.from_env()
    _exercise_noop(adapter)
    assert adapter.enabled is False
    sdk.get_client.assert_not_called()
    assert sdk.client.mock_calls == []


@pytest.mark.parametrize("failure", ["import", "initialization"])
def test_sdk_initialization_failure_is_nonfatal(monkeypatch, sdk, failure):
    if failure == "import":
        monkeypatch.setitem(sys.modules, "langfuse", None)
    else:
        sdk.get_client.side_effect = _sdk_failure()
    adapter = LangfuseObservability.from_env()
    _exercise_noop(adapter)
    assert adapter.enabled is False
    assert sdk.client.mock_calls == []


@pytest.mark.parametrize("base_url", [None, "https://base.example.invalid"])
def test_base_url_precedes_legacy_host(monkeypatch, sdk, base_url):
    host = "https://legacy.example.invalid"
    monkeypatch.setenv("LANGFUSE_HOST", host)
    if base_url is not None:
        monkeypatch.setenv("LANGFUSE_BASE_URL", base_url)
    adapter = LangfuseObservability.from_env()
    assert adapter.base_url == (base_url or host)
    assert observability_module.os.environ["LANGFUSE_BASE_URL"] == (base_url or host)
    sdk.get_client.assert_called_once_with()


@pytest.mark.parametrize("kind", ["span", "generation"])
def test_enabled_sdk_receives_compatible_payloads_and_lifecycle(sdk, kind):
    adapter = LangfuseObservability.from_env()
    payload = {"query": "mock question"}
    metadata = {"chunk_ids": ["mock-chunk"]}
    kwargs = {"input": payload, "metadata": metadata}
    kwargs.update({"as_type": "retriever"} if kind == "span" else {"model": "mock-model"})
    with adapter.observe_question("mock question", request_id="mock-request") as context:
        with getattr(context, kind)("mock-operation", **kwargs) as handle:
            handle.update(output="mock answer", usage_details={"input": 2, "output": 3})
        context.set_success(output="mock answer", metadata={"citation_count": 1})

    sdk.get_client.assert_called_once_with()
    sdk.client.create_trace_id.assert_called_once_with(seed="mock-request")
    root_call, child_call = sdk.client.start_as_current_observation.call_args_list
    assert root_call.kwargs == {
        "as_type": "span", "name": "rag-question-answer",
        "input": {"question": "mock question"},
        "metadata": {"request_id": "mock-request", "workflow": "rag", "citation_count": 1},
        "trace_context": {"trace_id": "mock-trace-id"},
    }
    expected = {"name": "mock-operation", **kwargs}
    if kind == "generation":
        expected["as_type"] = "generation"
    assert child_call.kwargs == expected
    sdk.child.__enter__.return_value.update.assert_called_once_with(
        output="mock answer", usage_details={"input": 2, "output": 3},
    )
    sdk.root.__enter__.return_value.update.assert_called_once_with(
        output="mock answer",
        metadata={"status": "success", "request_id": "mock-request", "workflow": "rag", "citation_count": 1},
    )
    for manager in (sdk.root, sdk.child):
        manager.__enter__.assert_called_once_with()
        manager.__exit__.assert_called_once_with(None, None, None)
    sdk.client.flush.assert_called_once_with()
    adapter.flush()
    assert sdk.client.flush.call_count == 2


@pytest.mark.parametrize("stage", ["trace_id", "start", "enter", "update", "exit", "flush"])
def test_root_sdk_failures_do_not_interrupt_application(sdk, stage):
    targets = {
        "trace_id": sdk.client.create_trace_id,
        "start": sdk.client.start_as_current_observation,
        "enter": sdk.root.__enter__,
        "update": sdk.root.__enter__.return_value.update,
        "exit": sdk.root.__exit__,
        "flush": sdk.client.flush,
    }
    targets[stage].side_effect = _sdk_failure()
    adapter = LangfuseObservability.from_env()
    executions = []
    with adapter.observe_question("mock question") as context:
        executions.append("body")
        context.set_success(output="mock answer")
    assert executions == ["body"]
    sdk.client.flush.assert_called_once_with()
    assert sdk.root.__exit__.call_count == (0 if stage in {"trace_id", "start", "enter"} else 1)
    adapter.flush()


@pytest.mark.parametrize("kind", ["span", "generation"])
@pytest.mark.parametrize("stage", ["start", "enter", "update", "exit"])
def test_child_sdk_failures_are_nonfatal_and_execute_body_once(sdk, kind, stage):
    adapter = LangfuseObservability.from_env()
    executions = []
    with adapter.observe_question("mock question") as context:
        if stage == "start":
            sdk.client.start_as_current_observation.side_effect = _sdk_failure()
        elif stage == "enter":
            sdk.child.__enter__.side_effect = _sdk_failure()
        elif stage == "update":
            sdk.child.__enter__.return_value.update.side_effect = _sdk_failure()
        else:
            sdk.child.__exit__.side_effect = _sdk_failure()
        with getattr(context, kind)("mock-operation", input={"mock": True}) as handle:
            executions.append("body")
            handle.update(output="mock answer")
        context.set_success(output="mock answer")
    assert executions == ["body"]
    assert sdk.child.__exit__.call_count == (0 if stage in {"start", "enter"} else 1)
    sdk.root.__exit__.assert_called_once_with(None, None, None)
    sdk.client.flush.assert_called_once_with()


@pytest.mark.parametrize("kind", ["span", "generation"])
@pytest.mark.parametrize("stage", ["healthy", "start", "enter", "exit", "suppress"])
@pytest.mark.parametrize("error_type", [ValueError, KeyboardInterrupt])
def test_application_exception_preserved_exactly_once(sdk, kind, stage, error_type):
    error = error_type("mock application failure")
    adapter = LangfuseObservability.from_env()
    executions = []
    # Root cleanup must not replace or suppress an application failure either.
    sdk.root.__enter__.return_value.update.side_effect = _sdk_failure()
    sdk.root.__exit__.side_effect = _sdk_failure()
    sdk.client.flush.side_effect = _sdk_failure()
    with pytest.raises(error_type) as raised:
        with adapter.observe_question("mock question") as context:
            if stage == "start":
                sdk.client.start_as_current_observation.side_effect = _sdk_failure()
            elif stage == "enter":
                sdk.child.__enter__.side_effect = _sdk_failure()
            elif stage == "exit":
                sdk.child.__exit__.side_effect = _sdk_failure()
            elif stage == "suppress":
                sdk.child.__exit__.return_value = True
            with getattr(context, kind)("mock-operation"):
                executions.append("body")
                raise error
    assert raised.value is error
    assert executions == ["body"]
    assert context.status == "error"
    sdk.root.__exit__.assert_called_once()
    assert sdk.root.__exit__.call_args.args[:2] == (error_type, error)
    if stage not in {"start", "enter"}:
        sdk.child.__exit__.assert_called_once()
        assert sdk.child.__exit__.call_args.args[:2] == (error_type, error)
        assert sdk.child.__exit__.call_args.args[2] is not None
    else:
        sdk.child.__exit__.assert_not_called()
    sdk.client.flush.assert_called_once_with()


@pytest.mark.parametrize("kind", ["span", "generation"])
@pytest.mark.parametrize("mode", ["disabled", "mock"])
def test_disabled_and_mock_modes_preserve_body_exception(sdk, monkeypatch, kind, mode):
    monkeypatch.setenv("LANGFUSE_ENABLED", "false")
    adapter = MockObservability() if mode == "mock" else LangfuseObservability.from_env()
    error = ValueError("mock application failure")
    executions = []
    with pytest.raises(ValueError) as raised:
        with adapter.observe_question("mock question") as context:
            with getattr(context, kind)("mock-operation"):
                executions.append("body")
                raise error
    assert raised.value is error
    assert executions == ["body"]
    sdk.get_client.assert_not_called()
    assert sdk.client.mock_calls == []
    if mode == "mock":
        records = adapter.spans if kind == "span" else adapter.generations
        assert len(records) == 1
        assert records[0]["level"] == "ERROR"
        assert records[0]["duration_seconds"] >= 0
        assert adapter.traces[0]["status"] == "error"


@pytest.mark.parametrize("enabled", [True, False])
def test_adapter_repr_does_not_expose_credentials(sdk, monkeypatch, enabled):
    monkeypatch.setenv("LANGFUSE_ENABLED", str(enabled))
    adapter = LangfuseObservability.from_env()
    assert MOCK_PUBLIC_KEY not in repr(adapter)
    assert MOCK_SECRET_KEY not in repr(adapter)


def test_enabled_adapter_without_client_uses_noop():
    adapter = LangfuseObservability(True, MOCK_PUBLIC_KEY, MOCK_SECRET_KEY, None)
    _exercise_noop(adapter)


def test_disabled_observability_never_creates_real_trace(monkeypatch) -> None:
    monkeypatch.delenv("LANGFUSE_ENABLED", raising=False)
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)

    observability = LangfuseObservability.from_env()

    with observability.observe_question("What does MLflow track?") as context:
        with context.span("retrieval", input={"question": "What does MLflow track?"}) as span:
            span.update(output={"retrieved_count": 1})
        context.set_success(output={"answer": "test answer"})

    assert observability.enabled is False


def test_mock_observability_captures_trace_retrieval_generation_and_errors() -> None:
    observability = MockObservability()

    with observability.observe_question("What does MLflow track?", request_id="req-123") as context:
        with context.span(
            "retrieval",
            input={"question": "What does MLflow track?"},
            metadata={"retrieved_count": 1, "chunk_ids": ["chunk-1"]},
        ) as span:
            span.update(output={"retrieved_count": 1})

        with context.span("crewai_sequential_workflow", metadata={"agent_count": 2}) as span:
            span.update(output={"status": "success"})

        with context.generation(
            "answer_generation",
            input={"retrieved_chunk_count": 1},
            model="llama3.2:3b",
            metadata={"agent": "Grounded Answer/Verifier Agent"},
        ) as generation:
            generation.update(output={"answer": "test answer", "citation_count": 1})

        context.set_success(output={"answer": "test answer"})

    assert len(observability.traces) == 1
    assert observability.traces[0]["request_id"] == "req-123"
    assert observability.traces[0]["status"] == "success"

    span_names = {span["name"] for span in observability.spans}
    assert "retrieval" in span_names
    assert "crewai_sequential_workflow" in span_names

    assert len(observability.generations) == 1
    assert observability.generations[0]["model"] == "llama3.2:3b"


def test_mock_observability_captures_workflow_errors() -> None:
    observability = MockObservability()

    try:
        with observability.observe_question("broken question") as context:
            raise RuntimeError("workflow failed")
    except RuntimeError:
        pass

    assert observability.traces[0]["status"] == "error"
    assert observability.traces[0]["error"] == "workflow failed"


def test_mock_observability_does_not_record_secret_values() -> None:
    observability = MockObservability()

    with observability.observe_question("secret-safe question") as context:
        with context.span("retrieval", metadata={"source_filenames": ["safe.txt"]}) as span:
            span.update(output={"chunk_ids": ["chunk-1"]})
        context.set_success(output={"answer": "safe answer"})

    assert "LANGFUSE_SECRET_KEY" not in str(observability.traces)
    assert "LANGFUSE_PUBLIC_KEY" not in str(observability.spans)
