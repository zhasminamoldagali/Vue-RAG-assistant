"""
Веб-версия: FastAPI-приложение поверх тех же DocStore, Retriever, DocTools и Agent, что и CLI.

  GET  /                 страница с интерфейсом (vue_rag/static/index.html)
  GET  /static/...       стили и скрипт страницы (static/css/style.css, static/js/app.js)
  GET  /api/status       что доступно: семантика, агент, модель, размер индекса
  POST /api/ask          ответ агента + трасса вызовов инструментов + источники
  POST /api/search       top-k фрагментов (hybrid | semantic | keyword)
  GET  /api/section?id=  полный текст раздела (для просмотра источника)
  GET  /api/tree?root=&depth=   дерево документации (get_documentation_tree)
  GET  /api/sections?q=         поиск раздела по названию (search_documentation_sections)

Запуск: python rag_vue.py serve  (см. README).
"""
from __future__ import annotations

import pathlib

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config
from .agent import Agent
from .docs import DocStore
from .retrieval import Retriever
from .tools import DocTools

STATIC = pathlib.Path(__file__).parent / "static"


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: str = "hybrid"
    top_k: int = Field(default=config.TOP_K, ge=1, le=15)


def collect_sources(tool_calls) -> list[dict]:
    """Фрагменты и разделы, которые агент реально получил через инструменты (без повторов)."""
    seen, out = set(), []

    def add(file_path, start, end, url="", title="", section_id=""):
        key = (file_path, start, end)
        if file_path and key not in seen:
            seen.add(key)
            out.append({"file_path": file_path, "start_line": start, "end_line": end,
                        "url": url or "", "title": title or "", "section_id": section_id or ""})

    for tc in tool_calls:
        r = tc.result
        if "error" in r:
            continue
        if tc.name == "search_documentation":
            for h in r.get("results", []):
                add(h["file_path"], h["start_line"], h["end_line"], h.get("url"), h.get("section"),
                    h.get("section_id"))
        elif tc.name in ("get_section_content", "get_content_by_lines", "get_file_content"):
            add(r.get("file_path"), r.get("start_line"), r.get("end_line"),
                r.get("url"), r.get("heading_path") or r.get("title"), r.get("section_id"))
    return out


def create_app(store: DocStore, retriever: Retriever, llm=None,
               model_name: str = config.CHAT_MODEL) -> FastAPI:
    """llm — объект с методом complete(messages, tools); None — агент выключен, работает только поиск."""
    tools = DocTools(store, retriever)
    app = FastAPI(title="Vue.js Docs RAG")
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index():
        return (STATIC / "index.html").read_text(encoding="utf-8")

    @app.get("/api/status")
    def status():
        return {
            "pages": len(store.files),
            "chunks": len(store.chunks),
            "semantic": retriever.vector is not None,
            "agent": llm is not None,
            "model": model_name if llm is not None else None,
        }

    # обычные def: FastAPI выполняет их в пуле потоков, долгий вызов LLM не блокирует сервер
    @app.post("/api/ask")
    def ask(req: AskRequest):
        if llm is None:
            raise HTTPException(503, "Агент выключен: не задан OPENROUTER_API_KEY. "
                                     "Доступен только поиск фрагментов.")
        try:
            res = Agent(llm, tools).run(req.question.strip())
        except Exception as e:   # сеть, ключ, лимиты OpenRouter
            raise HTTPException(502, f"Ошибка LLM: {type(e).__name__}: {e}")
        return {
            "answer": res.answer,
            "steps": res.steps,
            "stopped_by_limit": res.stopped_by_limit,
            "tool_calls": [{"name": tc.name, "arguments": tc.arguments,
                            "error": tc.result.get("error")} for tc in res.tool_calls],
            "sources": collect_sources(res.tool_calls),
        }

    @app.post("/api/search")
    def search(req: SearchRequest):
        res = tools.search_documentation(req.query, req.top_k, req.mode)
        if "error" in res:
            raise HTTPException(400, res["error"])
        return res

    @app.get("/api/section")
    def section(id: str):
        res = tools.get_section_content(id)
        if "error" in res:
            raise HTTPException(404, res["error"])
        return res

    @app.get("/api/tree")
    def tree(root: str = "/", depth: int = 2):
        res = tools.get_documentation_tree(depth, root)
        if "error" in res:
            raise HTTPException(404, res["error"])
        return res

    @app.get("/api/sections")
    def sections(q: str, limit: int = 15):
        res = tools.search_documentation_sections(q, limit)
        if "error" in res:
            raise HTTPException(400, res["error"])
        return res

    return app
