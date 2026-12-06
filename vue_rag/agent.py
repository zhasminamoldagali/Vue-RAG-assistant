"""
Агент с tool calling (OpenAI-совместимый формат, через OpenRouter).
Агент сам решает, какие инструменты вызывать: поиск → навигация → полный контент → ответ.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from . import config
from .tools import TOOL_SCHEMAS, DocTools

SYSTEM_PROMPT = """Ты — ассистент по документации Vue.js. Отвечай только на основе документации,
которую получил через инструменты. Не выдумывай API.

Стратегия:
1. Начни с search_documentation (hybrid). Для точных имён API можно mode=keyword.
   Документация на английском: если вопрос на русском, ищи и по-английски.
2. Если фрагменты обрывочны — расширь контекст: get_section_content(section_id) или
   get_content_by_lines(file_path, start_line, end_line) вокруг найденного чанка.
3. Если поиск промахивается или вопрос обзорный — изучи структуру:
   get_documentation_tree / search_documentation_sections / get_section_contents,
   затем запроси полный текст нужного раздела.
4. Не вызывай инструменты повторно с теми же аргументами.

Ответ: на языке вопроса, по делу, с примером кода, если уместно. В конце — «Источники:»
списком: file_path:start-end и url. Если в документации ответа нет — так и скажи."""


class OpenRouterChat:
    def __init__(self, api_key: str, model: str = config.CHAT_MODEL,
                 base_url: str = config.OPENROUTER_BASE, temperature: float = 0.1):
        self.api_key, self.model, self.base_url, self.temperature = api_key, model, base_url, temperature

    def complete(self, messages: list[dict], tools: list[dict] | None = None) -> dict:
        import requests
        body = {"model": self.model, "messages": messages, "temperature": self.temperature}
        if tools:
            body.update(tools=tools, tool_choice="auto")
        r = requests.post(f"{self.base_url}/chat/completions",
                          headers={"Authorization": f"Bearer {self.api_key}"},
                          json=body, timeout=180)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]


@dataclass
class ToolCall:
    name: str
    arguments: dict
    result: dict

    def short(self) -> str:
        args = json.dumps(self.arguments, ensure_ascii=False)
        status = "ошибка: " + self.result["error"] if "error" in self.result else "ok"
        return f"{self.name}({args}) -> {status}"


@dataclass
class AgentResult:
    answer: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    steps: int = 0
    stopped_by_limit: bool = False


class Agent:
    def __init__(self, llm, tools: DocTools, max_steps: int = config.AGENT_MAX_STEPS,
                 on_tool_call=None):
        self.llm, self.tools, self.max_steps = llm, tools, max_steps
        self.on_tool_call = on_tool_call   # колбэк для печати трассы

    def run(self, question: str) -> AgentResult:
        messages = [{"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": question}]
        result = AgentResult(answer="")
        for step in range(1, self.max_steps + 1):
            result.steps = step
            msg = self.llm.complete(messages, TOOL_SCHEMAS)
            calls = msg.get("tool_calls") or []
            messages.append({"role": "assistant", "content": msg.get("content") or "",
                             **({"tool_calls": calls} if calls else {})})
            if not calls:
                result.answer = (msg.get("content") or "").strip()
                return result
            for call in calls:
                fn = call.get("function", {})
                name, raw = fn.get("name", ""), fn.get("arguments") or "{}"
                try:
                    args = json.loads(raw) if isinstance(raw, str) else dict(raw)
                except json.JSONDecodeError:
                    args = {"_raw": raw}
                out = self.tools.call(name, raw if "_raw" in args else args)
                tc = ToolCall(name, args, out)
                result.tool_calls.append(tc)
                if self.on_tool_call:
                    self.on_tool_call(tc)
                messages.append({"role": "tool", "tool_call_id": call.get("id", ""),
                                 "content": json.dumps(out, ensure_ascii=False)})
        # лимит шагов: просим ответить по уже собранному контексту, без инструментов
        result.stopped_by_limit = True
        messages.append({"role": "user", "content": "Лимит вызовов инструментов исчерпан. "
                                                    "Ответь по уже найденной информации."})
        result.answer = (self.llm.complete(messages, None).get("content") or "").strip()
        return result
