"""Настройки. Всё, что зависит от окружения, читается здесь."""
import os
import pathlib

DOCS_DIR = pathlib.Path(os.getenv("VUE_DOCS_DIR", "data/docs"))
ZIP_URL = "https://github.com/vuejs/docs/archive/refs/heads/main.zip"

OPENROUTER_BASE = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
EMBED_MODEL = os.getenv("EMBED_MODEL", "intfloat/multilingual-e5-large")
EMBED_DIM = int(os.getenv("EMBED_DIM", "1024"))
CHAT_MODEL = os.getenv("CHAT_MODEL", "openai/gpt-4o-mini")

# QDRANT_URL=http://... — сервер; QDRANT_URL=:memory: — в памяти процесса;
# QDRANT_PATH=./qdrant_data — локальное хранилище на диске без Docker.
QDRANT_URL = os.getenv("QDRANT_URL", "http://localhost:6333")
QDRANT_PATH = os.getenv("QDRANT_PATH", "")
# если сервер по QDRANT_URL не отвечает, индекс хранится здесь (без Docker)
QDRANT_LOCAL_FALLBACK = os.getenv("QDRANT_LOCAL_FALLBACK", "qdrant_data")
COLLECTION = os.getenv("QDRANT_COLLECTION", "vue_docs")

MAX_CHARS = 1000   # e5 принимает до 512 токенов; код плотнее текста
BATCH = 32
TOP_K = 5
RRF_K = 60         # константа Reciprocal Rank Fusion
AGENT_MAX_STEPS = 8


def openrouter_key() -> str | None:
    return os.getenv("OPENROUTER_API_KEY") or None
