"""Приоритеты 3 и 6: агент вызывает инструменты. LLM подменена сценарием — сеть не нужна."""
import json

from vue_rag.agent import Agent
from vue_rag.tools import TOOL_NAMES, TOOL_SCHEMAS


def call(name, **args):
    return {"id": f"call_{name}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


class ScriptedLLM:
    """Возвращает заранее заданные ответы и запоминает, что видела модель."""

    def __init__(self, script):
        self.script = list(script)
        self.seen = []

    def complete(self, messages, tools=None):
        self.seen.append((json.loads(json.dumps(messages)), tools))
        step = self.script.pop(0)
        return step(messages) if callable(step) else step


def test_schemas_are_valid():
    assert len(TOOL_SCHEMAS) == 7 == len(TOOL_NAMES)
    for s in TOOL_SCHEMAS:
        f = s["function"]
        assert f["description"] and f["parameters"]["type"] == "object"
        assert set(f["parameters"]["required"]) <= set(f["parameters"]["properties"])


def test_workflow_search_then_navigate_then_read(tools):
    """Сценарий из задания: retrieval → дерево → раздел → полный контент → ответ."""
    def answer(messages):
        tool_msgs = [m for m in messages if m["role"] == "tool"]
        content = json.loads(tool_msgs[-1]["content"])["content"]
        assert "cached based on their reactive dependencies" in content
        return {"role": "assistant", "content": "computed кешируется по реактивным зависимостям.\n"
                "Источники: guide/essentials/computed.md"}

    llm = ScriptedLLM([
        {"role": "assistant", "content": None, "tool_calls": [call("search_documentation", query="computed cache")]},
        {"role": "assistant", "content": None, "tool_calls": [call("get_documentation_tree", max_depth=2)]},
        {"role": "assistant", "content": None, "tool_calls": [call("get_section_contents", section_id="guide/essentials/computed.md")]},
        {"role": "assistant", "content": None, "tool_calls": [
            call("get_section_content", section_id="guide/essentials/computed.md#computed-caching-vs-methods")]},
        answer,
    ])
    res = Agent(llm, tools).run("Как кешируется computed?")
    assert [t.name for t in res.tool_calls] == ["search_documentation", "get_documentation_tree",
                                                "get_section_contents", "get_section_content"]
    assert res.answer.startswith("computed кешируется")
    assert not res.stopped_by_limit
    # результат поиска дошёл до модели вместе с метаданными
    second_call_messages = llm.seen[1][0]
    found = json.loads(second_call_messages[-1]["content"])
    assert found["results"][0]["file_path"] == "guide/essentials/computed.md"
    assert {"start_line", "end_line", "section_id", "url"} <= found["results"][0].keys()
    assert llm.seen[0][1] == TOOL_SCHEMAS


def test_parallel_calls_and_tool_errors_reach_model(tools):
    llm = ScriptedLLM([
        {"role": "assistant", "tool_calls": [call("get_section_content", section_id="nope#x"),
                                             call("search_documentation_sections", query="props")]},
        {"role": "assistant", "content": "ok"},
    ])
    res = Agent(llm, tools).run("q")
    msgs = llm.seen[1][0]
    tool_msgs = [m for m in msgs if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["call_get_section_content",
                                                      "call_search_documentation_sections"]
    assert "error" in json.loads(tool_msgs[0]["content"])
    assert res.answer == "ok" and len(res.tool_calls) == 2


def test_step_limit_forces_final_answer(tools):
    loop = {"role": "assistant", "tool_calls": [call("get_documentation_tree")]}
    llm = ScriptedLLM([loop, loop, loop, {"role": "assistant", "content": "итог"}])
    res = Agent(llm, tools, max_steps=3).run("q")
    assert res.stopped_by_limit and res.answer == "итог" and res.steps == 3
    assert llm.seen[-1][1] is None   # финальный вызов — без инструментов


def test_answer_without_tools(tools):
    llm = ScriptedLLM([{"role": "assistant", "content": "Привет"}])
    res = Agent(llm, tools).run("привет")
    assert res.answer == "Привет" and res.tool_calls == []
