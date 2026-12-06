"""
Retrieval: семантический поиск (Qdrant + эмбеддинги), keyword (BM25) и hybrid (RRF).

Семантика ловит перефразировки и русские вопросы к английской документации,
BM25 — точные идентификаторы API (defineModel, v-memo, shallowRef), которые эмбеддинги размывают.
Hybrid сливает два ранжирования через Reciprocal Rank Fusion: не нужно приводить
несравнимые оценки (cosine и BM25) к одной шкале.
"""
from __future__ import annotations

import hashlib
import math
import re
import uuid
from collections import Counter
from dataclasses import dataclass, field

from . import config
from .docs import Chunk, DocStore

# ---------- Keyword: BM25 ----------

STOPWORDS = set("""
a an and are as at be by can do does for from how i if in into is it its of on or that the
their them then there these this to use used using vs was what when where which while who why
will with you your we our not no
""".split())

TOKEN_RE = re.compile(r"[\w$][\w$.-]*")


def _norm(tok: str) -> str:
    tok = tok.lower().strip(".-")
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 3 and tok.endswith("s") and not tok.endswith(("ss", "us", "is")):
        return tok[:-1]
    return tok


def tokenize(text: str) -> list[str]:
    """Слова + части идентификаторов: 'defineProps' -> defineprops, define, prop;
    'v-model' -> v-model, model; 'app.config' -> app.config, app, config."""
    out = []
    for m in TOKEN_RE.finditer(text):
        raw = m.group().strip(".-")
        if not raw:
            continue
        whole = _norm(raw)
        if whole not in STOPWORDS:
            out.append(whole)
        parts = []
        segments = [p for p in re.split(r"[-_.$]", raw) if p]
        for seg in segments:
            sub = [p for p in re.split(r"(?<=[a-z0-9])(?=[A-Z])", seg) if p]
            parts += ([seg] if len(segments) > 1 else []) + (sub if len(sub) > 1 else [])
        out += [w for w in (_norm(p) for p in parts) if w and w not in STOPWORDS and len(w) > 1]
    return out


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.5, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = [Counter(d) for d in docs]
        self.len = [len(d) for d in docs]
        self.avgdl = (sum(self.len) / len(docs)) if docs else 0.0
        df = Counter(t for d in self.tf for t in d)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def scores(self, query: list[str]) -> list[float]:
        res = [0.0] * len(self.tf)
        for t in set(query):
            idf = self.idf.get(t)
            if idf is None:
                continue
            for i, tf in enumerate(self.tf):
                f = tf.get(t)
                if f:
                    norm = self.k1 * (1 - self.b + self.b * self.len[i] / self.avgdl)
                    res[i] += idf * f * (self.k1 + 1) / (f + norm)
        return res


class KeywordIndex:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        # путь заголовков дублируем: совпадение в заголовке важнее, чем в тексте
        self.bm25 = BM25([tokenize(" ".join(c.heading_path) + "\n" + c.search_text())
                          for c in chunks])

    def search(self, query: str, k: int) -> list[tuple[str, float]]:
        scores = self.bm25.scores(tokenize(query))
        order = sorted(range(len(scores)), key=lambda i: -scores[i])
        return [(self.chunks[i].chunk_id, scores[i]) for i in order[:k] if scores[i] > 0]


# ---------- Semantic: эмбеддинги + Qdrant ----------

class OpenRouterEmbedder:
    """e5 требует префиксы 'passage: ' / 'query: '."""

    def __init__(self, api_key: str, model: str = config.EMBED_MODEL, dim: int = config.EMBED_DIM,
                 base_url: str = config.OPENROUTER_BASE, verbose: bool = False):
        self.api_key, self.model, self.dim, self.base_url = api_key, model, dim, base_url
        self.verbose = verbose

    def embed(self, texts: list[str], kind: str) -> list[list[float]]:
        import requests
        prefix = "passage: " if kind == "passage" else "query: "
        vectors = []
        for i in range(0, len(texts), config.BATCH):
            batch = [prefix + t for t in texts[i:i + config.BATCH]]
            r = requests.post(
                f"{self.base_url}/embeddings",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "input": batch},
                timeout=120,
            )
            r.raise_for_status()
            items = sorted(r.json()["data"], key=lambda d: d["index"])
            vectors += [d["embedding"] for d in items]
            if self.verbose:
                print(f"  эмбеддинги: {min(i + config.BATCH, len(texts))}/{len(texts)}")
        return vectors


class HashEmbedder:
    """Детерминированный «эмбеддер» без сети: хэшированный мешок токенов.
    Это НЕ семантика — нужен для тестов и для проверки конвейера без ключа."""

    def __init__(self, dim: int = 256):
        self.dim = dim

    def embed(self, texts: list[str], kind: str) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            for tok in tokenize(t):
                h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
                v[h % self.dim] += 1.0 if (h >> 64) & 1 else -1.0
            norm = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / norm for x in v])
        return out


def make_qdrant_client(url: str | None = None, path: str | None = None):
    from qdrant_client import QdrantClient
    path = path if path is not None else config.QDRANT_PATH
    url = url or config.QDRANT_URL
    if path:
        return QdrantClient(path=path)
    if url == ":memory:":
        return QdrantClient(location=":memory:")
    client = QdrantClient(url=url, check_compatibility=False)
    try:
        client.get_collections()
        return client
    except Exception:
        # сервер Qdrant не запущен (нет Docker) — работаем с локальной папкой на диске
        import sys
        print(f"! Qdrant-сервер {url} недоступен; использую локальную папку "
              f"{config.QDRANT_LOCAL_FALLBACK}", file=sys.stderr)
        return QdrantClient(path=config.QDRANT_LOCAL_FALLBACK)


def point_id(chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, chunk_id))


class VectorIndex:
    def __init__(self, client, embedder, collection: str = config.COLLECTION):
        self.client, self.embedder, self.collection = client, embedder, collection

    def build(self, chunks: list[Chunk]):
        from qdrant_client import models
        exists = self.client.collection_exists(self.collection)   # проверяем Qdrant до долгих эмбеддингов
        vectors = self.embedder.embed([c.search_text() for c in chunks], "passage")
        dim = len(vectors[0]) if vectors else getattr(self.embedder, "dim", config.EMBED_DIM)
        if exists:
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            self.collection,
            vectors_config=models.VectorParams(size=dim, distance=models.Distance.COSINE),
        )
        points = [models.PointStruct(id=point_id(c.chunk_id), vector=v, payload=c.payload())
                  for c, v in zip(chunks, vectors)]
        for i in range(0, len(points), 256):
            self.client.upsert(self.collection, points=points[i:i + 256])

    def is_ready(self) -> bool:
        try:
            return self.client.collection_exists(self.collection)
        except Exception:
            return False

    def search(self, query: str, k: int) -> list[tuple[str, float, dict]]:
        qv = self.embedder.embed([query], "query")[0]
        hits = self.client.query_points(self.collection, query=qv, limit=k, with_payload=True).points
        return [(h.payload["chunk_id"], h.score, h.payload) for h in hits]


# ---------- Hybrid ----------

@dataclass
class SearchHit:
    chunk: Chunk
    score: float
    ranks: dict = field(default_factory=dict)   # {"semantic": 1, "keyword": 3}

    def to_dict(self, max_chars: int | None = None) -> dict:
        c = self.chunk
        text = c.text if not max_chars or len(c.text) <= max_chars else c.text[:max_chars] + " …"
        return {
            "chunk_id": c.chunk_id, "score": round(self.score, 4), "ranks": self.ranks,
            "file_path": c.file_path, "start_line": c.start_line, "end_line": c.end_line,
            "section_id": c.section_id, "section": " > ".join(c.heading_path),
            "url": c.url, "text": text,
        }


def rrf(rankings: dict[str, list[str]], k: int = config.RRF_K) -> list[tuple[str, float, dict]]:
    scores: dict[str, float] = {}
    ranks: dict[str, dict] = {}
    for name, ids in rankings.items():
        for r, cid in enumerate(ids, 1):
            scores[cid] = scores.get(cid, 0.0) + 1.0 / (k + r)
            ranks.setdefault(cid, {})[name] = r
    order = sorted(scores, key=lambda c: -scores[c])
    return [(cid, scores[cid], ranks[cid]) for cid in order]


class Retriever:
    MODES = ("hybrid", "semantic", "keyword")

    def __init__(self, store: DocStore, vector: VectorIndex | None = None):
        self.store = store
        self.keyword = KeywordIndex(store.chunks)
        self.vector = vector
        self.semantic_error: str | None = None if vector else "семантический индекс не подключён"

    def _chunk(self, cid: str, payload: dict | None = None) -> Chunk | None:
        c = self.store.chunk_by_id.get(cid)
        if c is None and payload:   # индекс построен на другой версии документации
            c = Chunk(**{k: payload[k] for k in Chunk.__dataclass_fields__})
        return c

    def search(self, query: str, k: int = config.TOP_K, mode: str = "hybrid") -> tuple[list[SearchHit], str]:
        """Возвращает (результаты, фактически использованный режим).
        Если семантика недоступна (нет ключа/Qdrant), hybrid и semantic деградируют до keyword."""
        if mode not in self.MODES:
            raise ValueError(f"mode должен быть одним из {self.MODES}")
        pool = max(k * 4, 20)
        sem: list[tuple[str, float, dict]] = []
        if mode in ("hybrid", "semantic") and self.vector is not None:
            try:
                sem = self.vector.search(query, pool)
                self.semantic_error = None
            except Exception as e:   # сеть, ключ, Qdrant
                self.semantic_error = f"{type(e).__name__}: {e}"
        used = mode
        if mode != "keyword" and not sem and self.semantic_error:
            used = "keyword"

        payloads = {cid: p for cid, _, p in sem}
        if used == "semantic":
            ranked = [(cid, s, {"semantic": r}) for r, (cid, s, _) in enumerate(sem, 1)]
        elif used == "keyword":
            kw = self.keyword.search(query, pool)
            ranked = [(cid, s, {"keyword": r}) for r, (cid, s) in enumerate(kw, 1)]
        else:
            kw = self.keyword.search(query, pool)
            ranked = rrf({"semantic": [c for c, _, _ in sem], "keyword": [c for c, _ in kw]})

        hits = []
        for cid, score, ranks in ranked:
            chunk = self._chunk(cid, payloads.get(cid))
            if chunk:
                hits.append(SearchHit(chunk, score, ranks))
            if len(hits) == k:
                break
        return hits, used
