# Vue.js Documentation RAG Assistant

[![Python tests](https://github.com/zhasminamoldagali/Vue-RAG-assistant/actions/workflows/tests.yml/badge.svg)](https://github.com/zhasminamoldagali/Vue-RAG-assistant/actions/workflows/tests.yml)

A retrieval-augmented generation (RAG) assistant for exploring the official Vue.js documentation. It combines hybrid retrieval (BM25 + multilingual embeddings), Qdrant vector search, and an LLM agent that can navigate documentation and provide answers grounded in source sections.

The project includes a command-line interface, a FastAPI backend, and a lightweight Russian-language web interface.

## What it does

Ask a question in English or Russian, retrieve relevant Vue.js documentation passages, and inspect the source sections used to build an answer.

**Example questions**
- `How do computed properties work?`
- `В чём разница между ref и reactive?`
- `How can a child component emit a custom event?`

## Features

- **Hybrid retrieval:** BM25 keyword search + multilingual `multilingual-e5-large` embeddings.
- **Vector search:** Qdrant with cosine similarity.
- **Rank fusion:** Reciprocal Rank Fusion (RRF) combines semantic and keyword rankings.
- **Tool-using agent:** an LLM can call seven structured documentation tools to search, navigate, and retrieve context.
- **Documentation navigation:** browse the documentation tree, search section titles, retrieve complete sections, or expand a result by line range.
- **Source-grounded answers:** responses include references to the documentation passages used by the application.
- **Web interface and API:** ask questions, run retrieval-only searches, inspect tool-call traces, and browse documentation.
- **Evaluation set:** 15 English and Russian questions with expected documentation pages.
- **Automated tests:** pytest suite runs through GitHub Actions on pushes and pull requests to `main`.

## Architecture

```text
Official Vue.js Markdown documentation
                 |
                 v
       Markdown parser / DocStore
                 |
                 v
     Structure-aware chunks + metadata
           /                 \
          v                   v
 Multilingual embeddings     BM25 index
          |                   |
          v                   |
        Qdrant                 |
          \                   /
           \                 /
          Reciprocal Rank Fusion
                  |
                  v
          Retrieved passages
                  |
                  v
          LLM agent + tools
                  |
                  v
     Answer with documentation sources
```

Each chunk keeps metadata such as its file path, line range, section identifier, heading path, and documentation URL. This allows the application to connect retrieved text back to its original section.

For implementation decisions and the detailed design rationale, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Agent tools

The agent has access to seven tools:

| Tool | Purpose |
|---|---|
| `search_documentation` | Retrieve relevant documentation chunks |
| `get_documentation_tree` | Explore the documentation hierarchy |
| `get_section_contents` | List child sections of a documentation node |
| `search_documentation_sections` | Find pages and sections by title or summary |
| `get_file_content` | Read a documentation file |
| `get_content_by_lines` | Expand context around a specific line range |
| `get_section_content` | Retrieve the full text of a section |

## Web interface

Start the application with `python rag_vue.py serve` and open [http://127.0.0.1:8000](http://127.0.0.1:8000).

The interface provides three modes:

### Application screenshots

**Home page**

![Vue.js RAG assistant home page](docs/screenshots/01-home.png)

**Agent answer with documentation sources and tool-call trace**

![Agent answer](docs/screenshots/02-agent-answer.png)

**Hybrid documentation search**

![Hybrid search results](docs/screenshots/03-hybrid-search.png)


- **Agent answer** — ask a question and let the LLM agent decide which documentation tools to use.
- **Search only** — retrieve relevant passages using hybrid, semantic, or keyword search.
- **Documentation tree** — explore the documentation hierarchy.

The API also exposes endpoints for status, questions, search, sections, and the documentation tree.

## Technology stack

- **Language:** Python
- **Backend:** FastAPI, Uvicorn
- **Retrieval:** BM25, multilingual `multilingual-e5-large` embeddings, Reciprocal Rank Fusion
- **Vector database:** Qdrant
- **LLM / API:** OpenRouter-compatible chat and embedding APIs
- **Testing:** pytest, httpx

## Requirements

- Python 3.10+
- An OpenRouter API key for embeddings and LLM-powered agent responses
- Qdrant server for persistent vector search (a local Qdrant path can also be configured)

## Installation

```bash
git clone https://github.com/zhasminamoldagali/Vue-RAG-assistant.git
cd Vue-RAG-assistant

python -m venv .venv
```

Activate the environment:

```bash
# Windows PowerShell
.venv\\Scripts\\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

## Configuration

Set your OpenRouter API key as an environment variable.

**Windows PowerShell**
```powershell
$env:OPENROUTER_API_KEY="your-key"
```

**macOS / Linux**
```bash
export OPENROUTER_API_KEY="your-key"
```

Optional settings:

| Variable | Default | Purpose |
|---|---|---|
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | API endpoint |
| `EMBED_MODEL` | `intfloat/multilingual-e5-large` | Embedding model |
| `CHAT_MODEL` | `openai/gpt-4o-mini` | Chat model |
| `QDRANT_URL` | `http://localhost:6333` | Qdrant server URL |
| `QDRANT_PATH` | unset | Persistent local Qdrant path |
| `VUE_DOCS_DIR` | `data/docs` | Local documentation directory |

## Quick start

### 1. Fetch the Vue.js documentation

```bash
python rag_vue.py fetch
```

### 2. Build the retrieval index

```bash
python rag_vue.py index
```

Start Qdrant before indexing if you use the default server configuration. Alternatively, configure a local Qdrant path.

### 3. Ask a question

Search the documentation:

```bash
python rag_vue.py ask "How do computed properties work?"
```

Run the tool-using agent:

```bash
python rag_vue.py agent "What is the difference between ref and reactive?"
```

Start the web application:

```bash
python rag_vue.py serve
```

Additional commands:

```bash
python rag_vue.py tree guide/ 2
python rag_vue.py section guide/essentials/computed.md
python rag_vue.py eval
```

Keyword retrieval can work without an API key. Semantic retrieval and LLM-powered agent responses require the configured OpenRouter API key.

## API endpoints

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/status` | Index and feature status |
| `POST` | `/api/ask` | Agent answer with tool-call trace and sources |
| `POST` | `/api/search` | Retrieve top-k documentation passages |
| `GET` | `/api/section?id=...` | Retrieve a documentation section |
| `GET` | `/api/tree?root=...&depth=...` | Browse the documentation tree |
| `GET` | `/api/sections?q=...` | Search section titles and summaries |

FastAPI's interactive API documentation is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs) while the server is running.

## Evaluation and tests

The evaluation dataset is stored in [`eval/questions.json`](eval/questions.json). It contains 15 questions in English and Russian with expected documentation files. Run the retrieval evaluation with:

```bash
python rag_vue.py eval
```

Run the automated test suite with:

```bash
python -m pytest -q
```

GitHub Actions runs the tests automatically on pushes and pull requests targeting `main`. See the [workflow](.github/workflows/tests.yml) and [latest runs](https://github.com/zhasminamoldagali/Vue-RAG-assistant/actions).

## Repository structure

```text
.
├── rag_vue.py
├── vue_rag/
│   ├── agent.py
│   ├── config.py
│   ├── docs.py
│   ├── retrieval.py
│   ├── tools.py
│   ├── web.py
│   └── static/
├── eval/
│   └── questions.json
├── tests/
├── ARCHITECTURE.md
└── requirements.txt
```

## Project scope

This is an independent educational implementation focused on documentation retrieval, tool orchestration, and source-grounded question answering. It is not affiliated with or endorsed by the Vue.js project.
