"""Веб-версия: API поверх тех же инструментов. LLM подменена сценарием, сеть не нужна."""
import json

import pytest
from fastapi.testclient import TestClient

from vue_rag.retrieval import Retriever
from vue_rag.web import create_app


def call(name, **args):
    return {"id": f"call_{name}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


class ScriptedLLM:
    def __init__(self, script):
        self.script = list(script)

    def complete(self, messages, tools=None):
        return self.script.pop(0)


@pytest.fixture
def client_no_llm(store):
    return TestClient(create_app(store, Retriever(store), llm=None))


def test_index_page_and_assets(client_no_llm):
    r = client_no_llm.get("/")
    assert r.status_code == 200
    assert "/static/css/style.css" in r.text and "/static/js/app.js" in r.text
    css = client_no_llm.get("/static/css/style.css")
    assert css.status_code == 200 and "text/css" in css.headers["content-type"]
    js = client_no_llm.get("/static/js/app.js")
    assert js.status_code == 200 and "/api/ask" in js.text


def test_status_without_key(client_no_llm, store):
    s = client_no_llm.get("/api/status").json()
    assert s == {"pages": len(store.files), "chunks": len(store.chunks),
                 "semantic": False, "agent": False, "model": None}


def test_ask_without_llm_is_503(client_no_llm):
    r = client_no_llm.post("/api/ask", json={"question": "computed"})
    assert r.status_code == 503 and "OPENROUTER_API_KEY" in r.json()["detail"]


def test_search_falls_back_to_keyword(client_no_llm):
    d = client_no_llm.post("/api/search", json={"query": "defineProps", "mode": "hybrid"}).json()
    assert d["mode"] == "keyword" and "note" in d
    assert d["results"][0]["file_path"] == "guide/components/props.md"


def test_search_validation(client_no_llm):
    assert client_no_llm.post("/api/search", json={"query": "x", "mode": "bad"}).status_code == 400
    assert client_no_llm.post("/api/search", json={"query": ""}).status_code == 422
    assert client_no_llm.post("/api/search", json={"query": "x", "top_k": 99}).status_code == 422


def test_section(client_no_llm):
    d = client_no_llm.get("/api/section", params={"id": "guide/essentials/computed.md#writable-computed"}).json()
    assert "setter" in d["content"] and d["url"].endswith("#writable-computed")
    r = client_no_llm.get("/api/section", params={"id": "nope.md#x"})
    assert r.status_code == 404


def test_ask_returns_answer_trace_and_sources(store):
    llm = ScriptedLLM([
        {"role": "assistant", "content": "", "tool_calls": [
            call("search_documentation", query="computed caching"),
            call("get_section_content", section_id="guide/essentials/computed.md#computed-caching-vs-methods"),
            call("get_file_content", file_path="missing.md")]},
        {"role": "assistant", "content": "computed кешируется.\n\nИсточники:\n- guide/essentials/computed.md"},
    ])
    client = TestClient(create_app(store, Retriever(store), llm=llm, model_name="test-model"))
    assert client.get("/api/status").json()["model"] == "test-model"
    d = client.post("/api/ask", json={"question": "Как кешируется computed?"}).json()
    assert d["answer"].startswith("computed кешируется") and d["steps"] == 2
    assert [t["name"] for t in d["tool_calls"]] == ["search_documentation", "get_section_content",
                                                     "get_file_content"]
    assert d["tool_calls"][2]["error"] and not d["tool_calls"][0]["error"]
    keys = [(s["file_path"], s["start_line"], s["end_line"]) for s in d["sources"]]
    assert len(keys) == len(set(keys))            # без повторов
    assert any(s["section_id"].endswith("#computed-caching-vs-methods") for s in d["sources"])
    assert all(s["file_path"] != "missing.md" for s in d["sources"])


def test_ask_llm_failure_is_502(store):
    class Broken:
        def complete(self, messages, tools=None):
            raise ConnectionError("openrouter down")
    client = TestClient(create_app(store, Retriever(store), llm=Broken()))
    r = client.post("/api/ask", json={"question": "q"})
    assert r.status_code == 502 and "openrouter down" in r.json()["detail"]


def test_tree_and_sections(client_no_llm):
    d = client_no_llm.get("/api/tree", params={"root": "/", "depth": 2}).json()
    assert "[guide/components/]" in d["tree"]
    d = client_no_llm.get("/api/tree", params={"root": "guide/components/", "depth": 3}).json()
    assert "[guide/components/props.md]" in d["tree"]
    assert client_no_llm.get("/api/tree", params={"root": "nope/"}).status_code == 404
    r = client_no_llm.get("/api/sections", params={"q": "named slots"}).json()
    assert r["results"][0]["id"] == "guide/components/slots.md#named-slots"
