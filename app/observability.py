"""Isolated, environment-configured Langfuse observability adapter."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import os
from time import perf_counter
from typing import Any, Iterator
from uuid import uuid4

from dotenv import load_dotenv

load_dotenv()


@dataclass
class ObservationHandle:
    """Minimal update interface shared by real and mock observability spans."""

    def update(self, **kwargs: Any) -> None:
        return None


@dataclass
class MockObservability:
    """Deterministic in-memory observability implementation for tests."""

    traces: list[dict[str, Any]] = field(default_factory=list)
    spans: list[dict[str, Any]] = field(default_factory=list)
    generations: list[dict[str, Any]] = field(default_factory=list)

    def observe_question(self, question: str, request_id: str | None = None):
        return _MockQuestionContext(self, question, request_id or str(uuid4()))


@dataclass
class NoOpObservability:
    """Disabled observability that has no external side effects."""

    def observe_question(self, question: str, request_id: str | None = None):
        return _NoOpQuestionContext(request_id or str(uuid4()))


class _MockSpanHandle:
    def __init__(self, owner: MockObservability, kind: str, name: str, input_data: Any, metadata: dict[str, Any], as_type: str) -> None:
        self.owner = owner
        self.record = {
            "kind": kind,
            "name": name,
            "as_type": as_type,
            "input": input_data,
            "metadata": metadata,
            "started_at": perf_counter(),
        }

    def update(self, **kwargs: Any) -> None:
        self.record.update(kwargs)

    def close(self) -> None:
        self.record["duration_seconds"] = round(perf_counter() - self.record.pop("started_at"), 6)
        if self.record["kind"] == "generation":
            self.owner.generations.append(dict(self.record))
        else:
            self.owner.spans.append(dict(self.record))


class _MockQuestionContext:
    def __init__(self, owner: MockObservability, question: str, request_id: str) -> None:
        self.owner = owner
        self.question = question
        self.request_id = request_id
        self.record = {"question": question, "request_id": request_id, "status": "running", "name": "rag-question-answer"}

    def __enter__(self):
        self.owner.traces.append(self.record)
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is not None:
            self.record["status"] = "error"
            self.record["error"] = str(exc_value)
        return False

    @contextmanager
    def span(self, name: str, input: Any = None, metadata: dict[str, Any] | None = None, as_type: str = "span") -> Iterator[ObservationHandle]:
        handle = _MockSpanHandle(self.owner, "span", name, input, metadata or {}, as_type)
        try:
            yield handle
        except Exception as exc:
            handle.update(status_message=str(exc), level="ERROR")
            raise
        finally:
            handle.close()

    @contextmanager
    def generation(self, name: str, input: Any = None, model: str | None = None, metadata: dict[str, Any] | None = None) -> Iterator[ObservationHandle]:
        handle = _MockSpanHandle(self.owner, "generation", name, input, metadata or {}, "generation")
        handle.update(model=model)
        try:
            yield handle
        except Exception as exc:
            handle.update(status_message=str(exc), level="ERROR")
            raise
        finally:
            handle.close()

    def set_success(self, output: Any = None, metadata: dict[str, Any] | None = None) -> None:
        self.record["status"] = "success"
        if output is not None:
            self.record["output"] = output
        if metadata:
            self.record["metadata"] = metadata

    def set_error(self, error: str, metadata: dict[str, Any] | None = None) -> None:
        self.record["status"] = "error"
        self.record["error"] = error
        if metadata:
            self.record["metadata"] = metadata


class _NoOpQuestionContext:
    def __init__(self, request_id: str) -> None:
        self.request_id = request_id

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    @contextmanager
    def span(self, name: str, input: Any = None, metadata: dict[str, Any] | None = None, as_type: str = "span") -> Iterator[ObservationHandle]:
        yield ObservationHandle()

    @contextmanager
    def generation(self, name: str, input: Any = None, model: str | None = None, metadata: dict[str, Any] | None = None) -> Iterator[ObservationHandle]:
        yield ObservationHandle()

    def set_success(self, output: Any = None, metadata: dict[str, Any] | None = None) -> None:
        return None

    def set_error(self, error: str, metadata: dict[str, Any] | None = None) -> None:
        return None


@dataclass
class LangfuseObservability:
    """Real Langfuse SDK v5 adapter using nested active observations."""

    enabled: bool
    public_key: str | None = field(repr=False)
    secret_key: str | None = field(repr=False)
    base_url: str | None
    _client: Any = field(default=None, repr=False)

    @classmethod
    def from_env(cls) -> "LangfuseObservability":
        load_dotenv()
        enabled = os.getenv("LANGFUSE_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}
        public_key = os.getenv("LANGFUSE_PUBLIC_KEY")
        secret_key = os.getenv("LANGFUSE_SECRET_KEY")
        base_url = os.getenv("LANGFUSE_BASE_URL") or os.getenv("LANGFUSE_HOST")

        if not enabled:
            return cls(False, public_key, secret_key, base_url)
        if not public_key or not secret_key:
            return cls(False, public_key, secret_key, base_url)

        try:
            from langfuse import get_client

            if base_url:
                os.environ["LANGFUSE_BASE_URL"] = base_url
            client = get_client()
            return cls(True, public_key, secret_key, base_url, client)
        except Exception:
            return cls(False, public_key, secret_key, base_url)

    def observe_question(self, question: str, request_id: str | None = None):
        if not self.enabled or self._client is None:
            return _NoOpQuestionContext(request_id or str(uuid4()))
        return _LangfuseQuestionContext(self._client, question, request_id or str(uuid4()))

    def flush(self) -> None:
        if self.enabled and self._client is not None:
            try:
                self._client.flush()
            except Exception:
                return None


class _LangfuseSpanHandle:
    def __init__(self, wrapper: Any) -> None:
        self.wrapper = wrapper

    def update(self, **kwargs: Any) -> None:
        try:
            self.wrapper.update(**kwargs)
        except Exception:
            return None


class _LangfuseQuestionContext:
    def __init__(self, client: Any, question: str, request_id: str) -> None:
        self.client = client
        self.question = question
        self.request_id = request_id
        self.root = None
        self.root_context = None
        self.status = "running"
        self.output: Any = None
        self.metadata: dict[str, Any] = {"request_id": request_id, "workflow": "rag"}

    def __enter__(self):
        try:
            trace_id = self.client.create_trace_id(seed=self.request_id)
            self.root_context = self.client.start_as_current_observation(
                as_type="span",
                name="rag-question-answer",
                input={"question": self.question},
                metadata=self.metadata,
                trace_context={"trace_id": trace_id},
            )
            self.root = self.root_context.__enter__()
        except Exception:
            self.root_context = None
            self.root = None
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        if exc_type is not None:
            self.set_error(str(exc_value))

        if self.root is not None:
            try:
                self.root.update(output=self.output, metadata={"status": self.status, **self.metadata})
            except Exception:
                pass

        if self.root_context is not None:
            try:
                self.root_context.__exit__(exc_type, exc_value, traceback)
            except Exception:
                pass

        try:
            self.client.flush()
        except Exception:
            pass
        return False

    @contextmanager
    def _observation(self, **kwargs: Any) -> Iterator[_LangfuseSpanHandle | ObservationHandle]:
        context = None
        handle: _LangfuseSpanHandle | ObservationHandle = ObservationHandle()
        try:
            candidate = self.client.start_as_current_observation(**kwargs)
            wrapper = candidate.__enter__()
            context = candidate
            handle = _LangfuseSpanHandle(wrapper)
        except Exception:
            pass

        # Yield exactly once, outside SDK setup handling. SDK failures must not
        # replace application exceptions, and SDK suppression is intentionally ignored.
        try:
            yield handle
        except BaseException as exc:
            if context is not None:
                try:
                    context.__exit__(type(exc), exc, exc.__traceback__)
                except Exception:
                    pass
            raise
        else:
            if context is not None:
                try:
                    context.__exit__(None, None, None)
                except Exception:
                    pass

    @contextmanager
    def span(self, name: str, input: Any = None, metadata: dict[str, Any] | None = None, as_type: str = "span") -> Iterator[_LangfuseSpanHandle | ObservationHandle]:
        with self._observation(as_type=as_type, name=name, input=input, metadata=metadata) as handle:
            yield handle

    @contextmanager
    def generation(self, name: str, input: Any = None, model: str | None = None, metadata: dict[str, Any] | None = None) -> Iterator[_LangfuseSpanHandle | ObservationHandle]:
        with self._observation(as_type="generation", name=name, input=input, model=model, metadata=metadata) as handle:
            yield handle

    def set_success(self, output: Any = None, metadata: dict[str, Any] | None = None) -> None:
        self.status = "success"
        self.output = output
        if metadata:
            self.metadata.update(metadata)

    def set_error(self, error: str, metadata: dict[str, Any] | None = None) -> None:
        self.status = "error"
        self.output = {"status": "error", "error": error}
        if metadata:
            self.metadata.update(metadata)


def get_observability() -> LangfuseObservability:
    """Create observability from environment variables."""
    return LangfuseObservability.from_env()
