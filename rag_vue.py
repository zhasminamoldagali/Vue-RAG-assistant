"""
RAG по документации Vue.js: hybrid retrieval + агент с инструментами.

Команды:
  python rag_vue.py fetch                           # скачать docs Vue (GitHub)
  python rag_vue.py index                           # чанки + метаданные → эмбеддинги → Qdrant
  python rag_vue.py ask "как работает computed"     # top-k фрагментов (--mode hybrid|semantic|keyword)
  python rag_vue.py agent "как работает computed"   # агент с инструментами отвечает на вопрос
  python rag_vue.py tree [root_id] [depth]          # дерево документации
  python rag_vue.py section <section_id>            # подразделы + полный текст раздела
  python rag_vue.py eval                            # hit@k на eval/questions.json по всем режимам
  python rag_vue.py serve                           # веб-версия на http://127.0.0.1:8000

Флаги:
  --mode hybrid|semantic|keyword   режим поиска для ask (по умолчанию hybrid)
  --embedder openrouter|hash       hash — офлайн-заглушка без семантики, индекс в памяти (для проверки)
  --top-k N
  --host H --port P                для serve (по умолчанию 127.0.0.1 и 8000)

Нужно для семантики и агента:
  - OPENROUTER_API_KEY
  - Qdrant: docker run -p 6333:6333 qdrant/qdrant  (или QDRANT_PATH=./qdrant_data без Docker)
Без ключа ask/tree/section/eval работают в режиме keyword (BM25).
"""
import io
import json
import pathlib
import sys
import urllib.request
import zipfile

from vue_rag import config
from vue_rag.docs import DocStore
from vue_rag.retrieval import (HashEmbedder, OpenRouterEmbedder, Retriever, VectorIndex,
                               make_qdrant_client)
from vue_rag.tools import DocTools


def fetch():
    print("Скачиваю документацию Vue...")
    data = urllib.request.urlopen(config.ZIP_URL, timeout=120).read()
    config.DOCS_DIR.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            if name.endswith(".md"):
                z.extract(name, config.DOCS_DIR)
    print(f"Готово: {config.DOCS_DIR}")


def make_embedder(name: str):
    if name == "hash":
        return HashEmbedder()
    key = config.openrouter_key()
    if not key:
        return None
    return OpenRouterEmbedder(key, verbose=True)


def build(embedder_name: str = "openrouter") -> tuple[DocStore, Retriever]:
    store = DocStore.from_dir(config.DOCS_DIR)
    embedder = make_embedder(embedder_name)
    vector = None
    if embedder_name == "hash":
        vector = VectorIndex(make_qdrant_client(url=":memory:", path=""), embedder, "vue_docs_hash")
        vector.build(store.chunks)
    elif embedder is not None:
        try:
            vector = VectorIndex(make_qdrant_client(), embedder)
            if not vector.is_ready():
                print("! Коллекция Qdrant не найдена — выполните `python rag_vue.py index`. "
                      "Пока работает только keyword.", file=sys.stderr)
                vector = None
        except Exception as e:
            print(f"! Qdrant недоступен ({e}); работает только keyword.", file=sys.stderr)
            vector = None
    else:
        print("! OPENROUTER_API_KEY не задан — семантика выключена, работает keyword (BM25).",
              file=sys.stderr)
    return store, Retriever(store, vector)


def index(embedder_name: str):
    store = DocStore.from_dir(config.DOCS_DIR)
    print(f"Страниц: {len(store.files)}, разделов: "
          f"{sum(n.kind == 'section' for n in store.nodes.values())}, чанков: {len(store.chunks)}")
    embedder = make_embedder(embedder_name)
    if embedder is None:
        sys.exit("Нужен OPENROUTER_API_KEY (или --embedder hash для офлайн-проверки).")
    VectorIndex(make_qdrant_client(), embedder).build(store.chunks)
    print("Индекс готов.")


def ask(query: str, mode: str, top_k: int, embedder_name: str):
    store, retriever = build(embedder_name)
    hits, used = retriever.search(query, top_k, mode)
    print(f"режим: {used}\n")
    for h in hits:
        c = h.chunk
        print(f"[{h.score:.4f}] {' > '.join(c.heading_path)}  {h.ranks}")
        print(f"  {c.file_path}:{c.start_line}-{c.end_line}  section_id={c.section_id}")
        print(f"  {c.url}")
        print("  " + c.text[:300].replace("\n", " ") + "...\n")


def run_agent(question: str, embedder_name: str):
    from vue_rag.agent import Agent, OpenRouterChat
    key = config.openrouter_key()
    if not key:
        sys.exit("Для агента нужен OPENROUTER_API_KEY (LLM через OpenRouter).")
    store, retriever = build(embedder_name)
    agent = Agent(OpenRouterChat(key), DocTools(store, retriever),
                  on_tool_call=lambda tc: print("  → " + tc.short()))
    print(f"Модель: {config.CHAT_MODEL}\nВызовы инструментов:")
    res = agent.run(question)
    print(f"\nШагов: {res.steps}{' (лимит)' if res.stopped_by_limit else ''}\n")
    print(res.answer)


def serve(host: str, port: int, embedder_name: str):
    try:
        import uvicorn
        from vue_rag.web import create_app
    except ModuleNotFoundError as e:
        sys.exit(f"Не установлен модуль {e.name}. Выполните: python -m pip install -r requirements.txt")
    from vue_rag.agent import OpenRouterChat
    store, retriever = build(embedder_name)
    key = config.openrouter_key()
    if not key:
        print("! Агент выключен (нет OPENROUTER_API_KEY); в браузере доступен только поиск.",
              file=sys.stderr)
    app = create_app(store, retriever, OpenRouterChat(key) if key else None)
    print(f"Откройте http://{host}:{port}")
    uvicorn.run(app, host=host, port=port, log_level="warning")


def show_tree(root: str, depth: int):
    store = DocStore.from_dir(config.DOCS_DIR)
    tools = DocTools(store, Retriever(store))
    res = tools.get_documentation_tree(depth, root)
    print(res.get("tree") or res)


def show_section(section_id: str):
    store = DocStore.from_dir(config.DOCS_DIR)
    tools = DocTools(store, Retriever(store))
    print(json.dumps(tools.get_section_contents(section_id), ensure_ascii=False, indent=2))
    res = tools.get_section_content(section_id)
    print(res.get("content") or json.dumps(res, ensure_ascii=False, indent=2))


def evaluate(top_k: int, embedder_name: str, path: str = "eval/questions.json"):
    """hit@k: попала ли хотя бы одна ожидаемая страница в top-k."""
    questions = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    store, retriever = build(embedder_name)
    modes = ["keyword"] + (["semantic", "hybrid"] if retriever.vector else [])
    totals = {m: 0 for m in modes}
    for q in questions:
        row = []
        for m in modes:
            hits, _ = retriever.search(q["question"], top_k, m)
            files = [h.chunk.file_path for h in hits]
            ok = any(f in q["expected_files"] for f in files)
            totals[m] += ok
            row.append(f"{m}:{'✓' if ok else '✗'}")
        print(f"{'  '.join(row)}  | {q['question']}")
    print()
    for m in modes:
        print(f"{m:8s} hit@{top_k} = {totals[m]}/{len(questions)} = {totals[m] / len(questions):.0%}")
    if not retriever.vector:
        print("(semantic/hybrid пропущены: нет OPENROUTER_API_KEY или индекса Qdrant)")
    return totals


def _opt(args: list[str], name: str, default):
    if name in args:
        i = args.index(name)
        val = args[i + 1]
        del args[i:i + 2]
        return type(default)(val)
    return default


if __name__ == "__main__":
    args = sys.argv[1:]
    mode = _opt(args, "--mode", "hybrid")
    top_k = _opt(args, "--top-k", config.TOP_K)
    embedder_name = _opt(args, "--embedder", "openrouter")
    host = _opt(args, "--host", "127.0.0.1")
    port = _opt(args, "--port", 8000)
    cmd = args[0] if args else ""
    rest = args[1:]
    if cmd == "fetch":
        fetch()
    elif cmd == "index":
        index(embedder_name)
    elif cmd == "ask" and rest:
        ask(" ".join(rest), mode, top_k, embedder_name)
    elif cmd == "agent" and rest:
        run_agent(" ".join(rest), embedder_name)
    elif cmd == "tree":
        show_tree(rest[0] if rest else "/", int(rest[1]) if len(rest) > 1 else 2)
    elif cmd == "section" and rest:
        show_section(rest[0])
    elif cmd == "eval":
        evaluate(top_k, embedder_name)
    elif cmd == "serve":
        serve(host, port, embedder_name)
    else:
        print(__doc__)
