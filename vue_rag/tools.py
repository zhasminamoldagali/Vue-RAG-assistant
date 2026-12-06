"""
Инструменты агента. Три группы с разными вопросами:
  retrieval  — «какие фрагменты подходят под запрос?»        search_documentation
  навигация  — «где находится нужная информация?»            get_documentation_tree,
                                                             get_section_contents,
                                                             search_documentation_sections
  контент    — «какой полный контекст за фрагментом?»        get_file_content,
                                                             get_content_by_lines,
                                                             get_section_content

Каждый инструмент возвращает dict (сериализуется в JSON для LLM). Ошибки не бросаются
наружу, а возвращаются как {"error": ...}, чтобы агент мог исправиться сам.
"""
from __future__ import annotations

import json
import re

from . import config
from .docs import ROOT_ID, DocStore, Node
from .retrieval import Retriever, tokenize

MAX_LINES = 300          # больше строк за один вызов не отдаём — бережём контекст LLM
MAX_CONTENT_CHARS = 16000


def numbered(lines: list[str], start: int) -> str:
    width = len(str(start + len(lines) - 1))
    return "\n".join(f"{str(start + i).rjust(width)}| {line}" for i, line in enumerate(lines))


class DocTools:
    def __init__(self, store: DocStore, retriever: Retriever):
        self.store = store
        self.retriever = retriever

    # ---------- 1. Retrieval ----------

    def search_documentation(self, query: str, top_k: int = config.TOP_K, mode: str = "hybrid") -> dict:
        if not query or not query.strip():
            return {"error": "Пустой запрос"}
        top_k = max(1, min(int(top_k), 15))
        try:
            hits, used = self.retriever.search(query, top_k, mode)
        except ValueError as e:
            return {"error": str(e)}
        res = {"query": query, "mode": used, "results": [h.to_dict(max_chars=1200) for h in hits]}
        if used != mode:
            res["note"] = f"Режим '{mode}' недоступен ({self.retriever.semantic_error}); использован keyword (BM25)."
        if not hits:
            res["note"] = "Ничего не найдено. Попробуйте английские термины Vue API или навигацию по дереву."
        return res

    # ---------- 2. Навигация ----------

    def get_documentation_tree(self, max_depth: int = 2, root_id: str = ROOT_ID) -> dict:
        root = self.store.node(root_id)
        if root is None:
            return {"error": f"Узел '{root_id}' не найден"}
        max_depth = max(1, min(int(max_depth), 6))
        lines = [f"{root.title} [{root.node_id}]"]

        def walk(node: Node, prefix: str, depth: int):
            kids = node.children
            for i, cid in enumerate(kids):
                child = self.store.nodes[cid]
                last = i == len(kids) - 1
                more = f"  (+{len(child.children)})" if child.children and depth >= max_depth else ""
                lines.append(f"{prefix}{'└── ' if last else '├── '}{child.title} [{cid}]{more}")
                if depth < max_depth:
                    walk(child, prefix + ("    " if last else "│   "), depth + 1)

        walk(root, "", 1)
        return {
            "root": root.node_id, "max_depth": max_depth, "tree": "\n".join(lines),
            "hint": "В квадратных скобках — id узла для get_section_contents / get_section_content. "
                    "(+N) — у узла есть N скрытых детей.",
        }

    def get_section_contents(self, section_id: str) -> dict:
        node = self.store.node(section_id)
        if node is None:
            return self._not_found(section_id)
        res = {"node": node.brief(),
               "children": [self.store.nodes[c].brief() for c in node.children]}
        if node.parent_id:
            res["parent"] = {"id": node.parent_id, "title": self.store.nodes[node.parent_id].title}
        if not node.children:
            res["note"] = "Подразделов нет. Полный текст: get_section_content."
        return res

    def search_documentation_sections(self, query: str, limit: int = 10) -> dict:
        q_tokens = set(tokenize(query))
        q_low = query.lower().strip()
        if not q_tokens and not q_low:
            return {"error": "Пустой запрос"}

        def match(qt: str, tokens: set[str]) -> bool:
            return qt in tokens or (len(qt) >= 4 and any(t.startswith(qt) or qt.startswith(t)
                                                        for t in tokens if len(t) >= 4))

        scored = []
        for node in self.store.nodes.values():
            if node.kind == "root":
                continue
            title_t = set(tokenize(node.title))
            path_t = set(tokenize(" ".join(node.heading_path[:-1]) + " " + node.node_id))
            sum_t = set(tokenize(node.summary))
            score = 0.0
            for qt in q_tokens:
                if match(qt, title_t):
                    score += 3
                elif match(qt, path_t):
                    score += 1.5
                elif match(qt, sum_t):
                    score += 0.5
            if q_low and q_low in node.title.lower():
                score += 4
            if score <= 0:
                continue
            score += {"page": 0.6, "directory": 0.4, "section": 0.0}[node.kind]  # предпочитаем крупные узлы
            score -= 0.05 * max(node.level - 2, 0)
            scored.append((score, node))
        scored.sort(key=lambda x: (-x[0], x[1].node_id))
        limit = max(1, min(int(limit), 30))
        return {"query": query,
                "results": [dict(n.brief(), score=round(s, 2)) for s, n in scored[:limit]]}

    # ---------- 3. Полный контент ----------

    def get_file_content(self, file_path: str, max_lines: int = MAX_LINES) -> dict:
        rel = self.store.resolve_file(file_path)
        if rel is None:
            return self._file_not_found(file_path)
        total = len(self.store.files[rel])
        res = self._range(rel, 1, min(total, max(1, int(max_lines))))
        res["total_lines"] = total
        if res["end_line"] < total:
            res["note"] = (f"Показаны строки 1-{res['end_line']} из {total}. Остальное: "
                           f"get_content_by_lines или get_section_content для нужного раздела.")
            res["sections"] = [self.store.nodes[c].brief() for c in self.store.nodes[rel].children]
        return res

    def get_content_by_lines(self, file_path: str, start_line: int, end_line: int) -> dict:
        rel = self.store.resolve_file(file_path)
        if rel is None:
            return self._file_not_found(file_path)
        total = len(self.store.files[rel])
        try:
            start, end = int(start_line), int(end_line)
        except (TypeError, ValueError):
            return {"error": "start_line и end_line должны быть числами"}
        if start < 1 or start > total or end < start:
            return {"error": f"Неверный диапазон {start}-{end}: в файле {rel} строк {total}"}
        end = min(end, total, start + MAX_LINES - 1)
        res = self._range(rel, start, end)
        res["total_lines"] = total
        if end < int(end_line) and end < total:
            res["note"] = f"Обрезано до {MAX_LINES} строк за вызов; продолжение с {end + 1}."
        return res

    def get_section_content(self, section_id: str) -> dict:
        node = self.store.node(section_id)
        if node is None:
            return self._not_found(section_id)
        if node.kind in ("root", "directory"):
            return {"error": f"'{node.node_id}' — папка, а не раздел. Посмотрите детей через "
                             f"get_section_contents и запросите страницу или раздел.",
                    "children": [self.store.nodes[c].brief() for c in node.children]}
        res = self._range(node.file_path, node.start_line, node.end_line)
        res.update(section_id=node.node_id, title=node.title,
                   heading_path=" > ".join(node.heading_path), url=node.url)
        if res["truncated"]:
            res["note"] = "Раздел длинный и обрезан; запросите подразделы по отдельности."
            res["subsections"] = [self.store.nodes[c].brief() for c in node.children]
        return res

    # ---------- общее ----------

    def _range(self, rel: str, start: int, end: int) -> dict:
        lines = self.store.lines(rel, start, end)
        text = numbered(lines, start)
        truncated = False
        if len(text) > MAX_CONTENT_CHARS:
            kept, size = [], 0
            for ln in text.split("\n"):
                if size + len(ln) + 1 > MAX_CONTENT_CHARS:
                    break
                kept.append(ln)
                size += len(ln) + 1
            end = start + len(kept) - 1
            text, truncated = "\n".join(kept), True
        return {"file_path": rel, "start_line": start, "end_line": end,
                "truncated": truncated, "content": text}

    def _not_found(self, ident: str) -> dict:
        sug = self.search_documentation_sections(re.sub(r"[#/._-]", " ", ident), limit=5)
        return {"error": f"Узел '{ident}' не найден",
                "did_you_mean": [r["id"] for r in sug.get("results", [])]}

    def _file_not_found(self, file_path: str) -> dict:
        res = self._not_found(file_path)
        res["error"] = f"Файл '{file_path}' не найден (пути относительно src/, например guide/essentials/computed.md)"
        return res

    # ---------- диспетчер для агента ----------

    def call(self, name: str, arguments: dict | str | None) -> dict:
        if name not in TOOL_NAMES:
            return {"error": f"Неизвестный инструмент '{name}'. Доступны: {sorted(TOOL_NAMES)}"}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments or "{}")
            except json.JSONDecodeError as e:
                return {"error": f"Аргументы не JSON: {e}"}
        try:
            return getattr(self, name)(**(arguments or {}))
        except TypeError as e:
            return {"error": f"Неверные аргументы для {name}: {e}"}
        except Exception as e:   # инструмент не должен ронять агента
            return {"error": f"{type(e).__name__}: {e}"}


def _fn(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "properties": properties, "required": required},
    }}


TOOL_SCHEMAS = [
    _fn("search_documentation",
        "Поиск релевантных фрагментов документации Vue.js. Возвращает чанки с метаданными: "
        "file_path, start_line/end_line, section_id, путь заголовков, url. Начинай с этого инструмента. "
        "mode=hybrid (по умолчанию) = семантика + BM25; keyword лучше для точных имён API "
        "(defineModel, v-memo); документация на английском, для keyword формулируй запрос по-английски.",
        {"query": {"type": "string", "description": "Поисковый запрос"},
         "top_k": {"type": "integer", "description": "Сколько фрагментов вернуть (1-15)", "default": 5},
         "mode": {"type": "string", "enum": ["hybrid", "semantic", "keyword"], "default": "hybrid"}},
        ["query"]),
    _fn("get_documentation_tree",
        "Дерево документации (главы → страницы → разделы) с id узлов. Используй, чтобы понять, "
        "где лежит тема. root_id позволяет раскрыть поддерево, например 'guide/components/'.",
        {"max_depth": {"type": "integer", "default": 2, "description": "Глубина 1-6"},
         "root_id": {"type": "string", "default": "/", "description": "id узла-корня поддерева"}},
        []),
    _fn("get_section_contents",
        "Подразделы (дети) узла дерева: папки, страницы или разделы, с номерами строк и кратким описанием.",
        {"section_id": {"type": "string", "description": "id узла, например 'guide/essentials/' "
                                                         "или 'guide/essentials/computed.md'"}},
        ["section_id"]),
    _fn("search_documentation_sections",
        "Найти главы/страницы/разделы по названию или описанию (а не по тексту). "
        "Полезно, когда известна тема, но не путь.",
        {"query": {"type": "string"}, "limit": {"type": "integer", "default": 10}},
        ["query"]),
    _fn("get_file_content",
        "Содержимое файла документации с номерами строк (длинные файлы обрезаются, тогда "
        "возвращается список разделов).",
        {"file_path": {"type": "string", "description": "Путь относительно src/, например "
                                                        "'guide/essentials/computed.md'"},
         "max_lines": {"type": "integer", "default": MAX_LINES}},
        ["file_path"]),
    _fn("get_content_by_lines",
        "Строки start_line..end_line файла (включительно, с 1). Удобно, чтобы расширить контекст "
        "вокруг найденного чанка.",
        {"file_path": {"type": "string"}, "start_line": {"type": "integer"},
         "end_line": {"type": "integer"}},
        ["file_path", "start_line", "end_line"]),
    _fn("get_section_content",
        "Полный текст раздела вместе с подразделами по section_id (из результатов поиска или дерева).",
        {"section_id": {"type": "string"}},
        ["section_id"]),
]
TOOL_NAMES = {s["function"]["name"] for s in TOOL_SCHEMAS}
