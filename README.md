# Vue.js Documentation RAG Assistant

A retrieval-augmented generation (RAG) assistant that searches the Vue.js documentation and answers questions with source-grounded references. It combines a command-line interface, a FastAPI backend, and a lightweight browser interface.

## Key features

- **Hybrid retrieval:** BM25 keyword search and multilingual `multilingual-e5-large` embeddings.
- **Vector search:** Qdrant with cosine similarity.
- **Rank fusion:** Reciprocal Rank Fusion (RRF) combines semantic and keyword results.
- **Tool-using agent:** an LLM accesses documentation through seven structured tools.
- **Documentation navigation:** browse the documentation tree, search section titles, and retrieve full sections.
- **Web interface and API:** ask questions, inspect retrieved sources, and view tool-call traces.
- **Evaluation set:** 15 English and Russian questions for retrieval evaluation.
- **Tests:** automated tests are included under `tests/`.

## Architecture

```text
Vue.js Markdown documentation
          |
          v
Document parser -> section tree -> metadata-aware chunks
          |                         |
          v                         v
  multilingual embeddings         BM25
          |                         |
          v                         v
        Qdrant                 keyword results
          \                         /
           \\                       /
            Reciprocal Rank Fusion
                     |
                     v
           LLM agent + 7 tools
                     |
                     v
        Answer with documentation sources
```

## Technology stack

- Python
- FastAPI
- Qdrant
- BM25 retrieval
- `multilingual-e5-large` embeddings
- OpenRouter-compatible chat and embedding APIs
- pytest

## Requirements

- Python 3.10+
- An OpenRouter API key for semantic retrieval and agent responses
- Qdrant server (optional; local fallback storage is supported)

Install dependencies:

```bash
python -m venv .venv
# Windows
.venv\\Scripts\\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

## Configuration

Set the API key as an environment variable.

PowerShell:

```powershell
$env:OPENROUTER_API_KEY="your-key"
```

macOS / Linux:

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

Fetch the Vue.js documentation:

```bash
python rag_vue.py fetch
```

Build the retrieval index:

```bash
python rag_vue.py index
```

Ask a question:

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

Open `http://127.0.0.1:8000`.

Additional commands:

```bash
python rag_vue.py tree guide/ 2
python rag_vue.py section guide/essentials/computed.md
python rag_vue.py eval
```

The keyword retrieval mode can work without an API key. Semantic retrieval and LLM-powered agent responses require the configured API key. See the CLI help and source code for available retrieval modes.

## Tests

Run:

```bash
pytest
```

The test suite is located in `tests/`. The evaluation questions are in `eval/questions.json`.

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
├── tests/
├── ARCHITECTURE.md
└── requirements.txt
```

## Project scope

This project focuses on documentation retrieval, tool orchestration, and grounded question answering. It is an independent implementation and is not affiliated with or endorsed by the Vue.js project.
