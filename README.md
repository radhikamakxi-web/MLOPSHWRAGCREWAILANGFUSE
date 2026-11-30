# Agentic RAG Knowledge Assistant

A specification-first Agentic RAG application using Python, Streamlit, CrewAI, ChromaDB, Langfuse, PyPDF, and pytest.

The runtime LLM and embedding providers are configurable. This repository does not require OpenAI or assume a particular provider.

## Project Status

The repository includes document ingestion, local embeddings, ChromaDB retrieval, grounded answers, citations, abstention, a two-agent sequential CrewAI workflow, Streamlit UI, and optional Langfuse tracing. The evaluation report workflow remains unimplemented.

## Requirements

- Python 3.11 or newer
- macOS, Linux, or Windows
- Credentials only when a later-selected provider requires them
- Langfuse credentials only when live tracing is enabled

## macOS and Linux Setup

From the VS Code terminal:

```bash
cd "/Users/radhakarthikeyan/MLOPS 2026/MLOPSHWRAGCREWAILANGFUSE"
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Windows Setup

PowerShell:

```powershell
cd "C:\path\to\MLOPSHWRAGCREWAILANGFUSE"
py -3.11 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Command Prompt:

```bat
cd C:\path\to\MLOPSHWRAGCREWAILANGFUSE
py -3.11 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Environment Configuration

Create a local environment file when later configuration is needed:

```bash
cp .env.example .env
```

Never commit `.env` or credentials. `.env.example` contains variable names and empty placeholders only. Provider credentials are required only if the selected provider requires authentication.

## Langfuse Configuration

Live tracing is disabled unless explicitly enabled. Configure these variables in a local `.env` file:

```dotenv
LANGFUSE_ENABLED=true
LANGFUSE_PUBLIC_KEY=your-public-key
LANGFUSE_SECRET_KEY=your-secret-key
LANGFUSE_BASE_URL=https://cloud.langfuse.com
```

Use `LANGFUSE_BASE_URL=http://localhost:3000` for a local Langfuse deployment. Do not commit real keys. Missing keys or SDK initialization failures fall back to disabled observability.

To generate a test trace:

1. Start Ollama and confirm `llama3.2:3b` is available.
2. Start Streamlit with `python -m streamlit run app/ui.py`.
3. Index `data/sample-knowledge/mlflow_sample.txt`.
4. Ask `What does MLflow Tracking record?`.
5. Open Langfuse and find a trace named `rag-question-answer`.

Verify nested observations named `crewai_sequential_workflow`, `knowledge-retriever-agent`, `retrieve-context`, `grounded-answer-verifier-agent`, and `generate-grounded-answer`. Check source filenames, chunk IDs, retrieved chunk count, model name, answer status, citation count, and latency/duration.

## Verify the Environment

```bash
python --version
python -m pip --version
python -m pytest --version
```

## Test Command

Run all automated tests (no internet, Ollama server, paid API, or Langfuse service required):

````bash
python -m pytest -q --tb=short --disable-warnings
````

Optional selectors:

````bash
python -m pytest -q -m "not integration"
python -m pytest -q -m integration
python -m pytest -q -m smoke
````

`integration` means real local ChromaDB/Crew scheduling with fake inference, not live services.
The smoke runs answerable and unsupported scenarios. Tests block network access and do not load `.env`.
See [tests/README.md](tests/README.md) for results, requirement coverage, regression fixes, and limitations.

**Security action:** Langfuse credential-shaped values were removed from `.env.example` during testing.
Revoke/rotate those credentials; removing them from the example does not invalidate previously exposed copies.

## Launch Streamlit

```bash
cd "/Users/radhakarthikeyan/MLOPS 2026/MLOPSHWRAGCREWAILANGFUSE"
source .venv/bin/activate
python -m streamlit run app/ui.py
```

## Manual UI Test Procedure

1. Open `Knowledge Upload` and upload `data/sample-knowledge/mlflow_sample.txt` or `data/sample-knowledge/retrieval_sample.txt`.
2. Click `Index documents`; confirm a filename and chunk-count success message.
3. Test PDF ingestion with a valid PDF containing readable text.
4. Test an unsupported file such as `.docx` to confirm it is rejected.
5. Test an empty `.txt` file to confirm it is rejected.
6. Open `Ask Questions` and ask `What does MLflow Tracking record?`.
7. Confirm the answer is grounded and citations show the source filename and chunk ID.
8. Ask `What is the capital of Australia?`.
9. Confirm the abstention message is displayed and no citations are shown.

## Repository Layout

- `app/`: application modules; currently starter placeholders.
- `tests/`: pytest test package.
- `data/sample-knowledge/`: public sample documents.
- `evaluation/`: evaluation questions and expected answers.
- `reports/`: generated evaluation reports.
- `specs/`: constitution, specification, plan, and implementation tasks.
- `.agents/skills/rag-evaluation-report/`: explicitly invoked evaluation skill.
- `.env.example`: safe placeholder configuration only.
