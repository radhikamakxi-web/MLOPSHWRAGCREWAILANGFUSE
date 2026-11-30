"""Exactly two-agent sequential CrewAI workflow over the existing RAG pipeline."""

from __future__ import annotations

from dataclasses import dataclass
import json

from crewai import Agent, Crew, Process, Task
from crewai.tools import BaseTool
from pydantic import BaseModel

from app.llm import (
    GroundedAnswer,
    LLMProvider,
    answer_from_retrieved_chunks,
)
from app.retrieval import RetrievedChunk, VectorStore, retrieve_top_k
from app.observability import NoOpObservability, get_observability


class RetrieveArgs(BaseModel):
    question: str


class AnswerArgs(BaseModel):
    question: str


@dataclass(frozen=True)
class CrewRAGResult:
    question: str
    retrieved_chunks: tuple[RetrievedChunk, ...]
    answer: GroundedAnswer


class KnowledgeRetrieverTool(BaseTool):
    name: str = "knowledge_retriever"
    description: str = (
        "Retrieve relevant ChromaDB chunks for a user question. "
        "Return chunk text and source metadata; never invent evidence."
    )
    args_schema: type[BaseModel] = RetrieveArgs

    def __init__(
        self,
        store: VectorStore,
        top_k: int = 3,
        state: dict[str, object] | None = None,
        observability=None,
    ) -> None:
        super().__init__()
        self._store = store
        self._top_k = top_k
        self._state = state if state is not None else {}
        self._observability = observability

    def _run(self, question: str) -> str:
        self._state["retriever_executed"] = True
        chunks = retrieve_top_k(self._store, question, top_k=self._top_k)

        context = self._state.get("observability_context")
        if context is not None:
            with context.span(
                "knowledge-retriever-agent",
                input={"question": question},
                metadata={"agent": "Knowledge Retriever/Researcher Agent"},
                as_type="agent",
            ):
                with context.span(
                    "retrieve-context",
                    input={"question": question, "top_k": self._top_k},
                    metadata={"retrieved_count": len(chunks)},
                    as_type="retriever",
                ) as handle:
                    handle.update(
                        output={
                            "retrieved_count": len(chunks),
                            "source_filenames": sorted({str(chunk.metadata.get("source_filename", "")) for chunk in chunks}),
                            "chunk_ids": [str(chunk.metadata.get("chunk_id", "")) for chunk in chunks],
                        },
                        status_message="success",
                    )

        payload = [
            {"text": chunk.text, "metadata": dict(chunk.metadata), "distance": chunk.distance}
            for chunk in chunks
        ]
        self._state["retrieved_chunks"] = tuple(chunks)
        return json.dumps(payload, ensure_ascii=False)


class GroundedAnswerTool(BaseTool):
    name: str = "grounded_answer_verifier"
    description: str = (
        "Determine whether retrieved evidence is sufficient, generate a grounded answer, "
        "and apply metadata-derived citations or abstain."
    )
    args_schema: type[BaseModel] = AnswerArgs

    def __init__(
        self,
        llm_provider: LLMProvider,
        state: dict[str, object] | None = None,
        observability=None,
    ) -> None:
        super().__init__()
        self._llm_provider = llm_provider
        self._state = state if state is not None else {}
        self._observability = observability

    def _run(self, question: str) -> str:
        self._state["answer_verifier_executed"] = True
        chunks = list(self._state.get("retrieved_chunks", ()))
        context = self._state.get("observability_context")

        if context is not None:
            with context.span(
                "grounded-answer-verifier-agent",
                input={"question": question, "retrieved_chunk_count": len(chunks)},
                metadata={"agent": "Grounded Answer/Verifier Agent"},
                as_type="agent",
            ):
                with context.generation(
                    "generate-grounded-answer",
                    input={
                        "question": question,
                        "retrieved_chunk_count": len(chunks),
                        "source_filenames": sorted({str(chunk.metadata.get("source_filename", "")) for chunk in chunks}),
                        "chunk_ids": [str(chunk.metadata.get("chunk_id", "")) for chunk in chunks],
                    },
                    model=getattr(self._llm_provider, "model_name", None),
                    metadata={"agent": "Grounded Answer/Verifier Agent"},
                ) as handle:
                    result = answer_from_retrieved_chunks(
                        provider=self._llm_provider,
                        question=question,
                        retrieved_chunks=chunks,
                    )
                    usage_details = getattr(self._llm_provider, "last_usage_details", None)
                    handle.update(output={
                        "answer": result.answer,
                        "citation_count": len(result.citations),
                        "abstained": not bool(result.citations),
                    }, usage_details=usage_details)
        else:
            result = answer_from_retrieved_chunks(
                provider=self._llm_provider,
                question=question,
                retrieved_chunks=chunks,
            )

        self._state["grounded_answer"] = result
        return result.answer


class CrewRAGWorkflow:
    """Exactly two-agent sequential CrewAI wrapper over existing RAG functions."""

    def __init__(
        self,
        store: VectorStore,
        llm_provider: LLMProvider,
        top_k: int = 3,
        crew_llm: str = "ollama/llama3.2:3b",
        observability=None,
    ) -> None:
        self.store = store
        self.llm_provider = llm_provider
        self.top_k = top_k
        self.crew_llm = crew_llm
        self.observability = observability or get_observability()
        self.state: dict[str, object] = {}

        retriever_tool = KnowledgeRetrieverTool(store, top_k, self.state, self.observability)
        answer_tool = GroundedAnswerTool(llm_provider, self.state, self.observability)

        self.researcher_agent = Agent(
            role="Knowledge Retriever/Researcher Agent",
            goal="Retrieve only relevant evidence from the indexed knowledge base.",
            backstory=(
                "You receive user questions and use the knowledge retrieval tool. "
                "You preserve retrieved text and source metadata and never invent evidence."
            ),
            tools=[retriever_tool],
            llm=crew_llm,
            function_calling_llm=crew_llm,
            allow_delegation=False,
            verbose=False,
        )

        self.answer_agent = Agent(
            role="Grounded Answer/Verifier Agent",
            goal="Verify evidence sufficiency and produce a grounded cited answer or abstention.",
            backstory=(
                "You accept retrieved evidence and use only that evidence. "
                "You preserve metadata-derived citations and abstain when evidence is insufficient."
            ),
            tools=[answer_tool],
            llm=crew_llm,
            function_calling_llm=crew_llm,
            allow_delegation=False,
            verbose=False,
        )

        self.retrieval_task = Task(
            description=(
                "Receive this user question: {question}. "
                "Use the knowledge_retriever tool to retrieve the top relevant chunks. "
                "Return the evidence text and metadata without inventing sources."
            ),
            expected_output="Retrieved chunk text plus source filename and chunk ID metadata.",
            agent=self.researcher_agent,
            tools=[retriever_tool],
        )

        self.answer_task = Task(
            description=(
                "Use the evidence returned for this question: {question}. "
                "Call the grounded_answer_verifier tool. "
                "Do not add sources outside verified retrieval metadata. "
                "Abstain if evidence is insufficient."
            ),
            expected_output="A grounded answer with metadata-derived citations or an abstention.",
            agent=self.answer_agent,
            context=[self.retrieval_task],
            tools=[answer_tool],
        )

        self.crew = Crew(
            agents=[self.researcher_agent, self.answer_agent],
            tasks=[self.retrieval_task, self.answer_task],
            process=Process.sequential,
            task_callback=self._task_callback,
            verbose=False,
        )

    def run(self, question: str) -> CrewRAGResult:
        if not question or not question.strip():
            raise ValueError("Question cannot be empty or whitespace-only.")

        with self.observability.observe_question(question) as context:
            self.state["observability_context"] = context
            self.state["retrieved_chunks"] = ()
            self.state.pop("grounded_answer", None)
            self.state["retriever_executed"] = False
            self.state["answer_verifier_executed"] = False

            try:
                with context.span(
                    "crewai_sequential_workflow",
                    input={"question": question},
                    metadata={
                        "agent_count": 2,
                        "process": "sequential",
                        "agents": [
                            "Knowledge Retriever/Researcher Agent",
                            "Grounded Answer/Verifier Agent",
                        ],
                    },
                    as_type="chain",
                ) as crew_handle:
                    self.crew.kickoff(inputs={"question": question})

                    # Only the tools executed by Crew's tasks may produce evidence
                    # and answers; never run a second pipeline after kickoff.
                    if not (
                        self.state["retriever_executed"]
                        and self.state["answer_verifier_executed"]
                        and isinstance(self.state.get("grounded_answer"), GroundedAnswer)
                    ):
                        raise RuntimeError("CrewAI did not execute the required RAG tools.")

                    crew_handle.update(status_message="success")

                chunks = list(self.state.get("retrieved_chunks", ()))
                result = self.state.get("grounded_answer")

                assert isinstance(result, GroundedAnswer)

                context.set_success(
                    output={
                        "answer": result.answer,
                        "citation_count": len(result.citations),
                        "abstained": not bool(result.citations),
                    },
                    metadata={
                        "retrieved_chunk_count": len(result.retrieved_chunks),
                        "source_filenames": sorted({str(chunk.metadata.get("source_filename", "")) for chunk in result.retrieved_chunks}),
                        "chunk_ids": [str(chunk.metadata.get("chunk_id", "")) for chunk in result.retrieved_chunks],
                        "model": getattr(self.llm_provider, "model_name", "unknown"),
                    },
                )

                return CrewRAGResult(
                    question=question,
                    retrieved_chunks=tuple(chunks),
                    answer=result,
                )
            except Exception as exc:
                context.set_error(str(exc))
                raise

    def _task_callback(self, task_output) -> None:
        description = str(getattr(task_output, "description", ""))
        if "Receive this user question" in description:
            self.state["retriever_task_executed"] = True
        if "Use the evidence returned" in description:
            self.state["answer_task_executed"] = True
