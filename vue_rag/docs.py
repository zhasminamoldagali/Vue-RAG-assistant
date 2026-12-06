"""
Документация как структура: файлы → дерево разделов → чанки с метаданными.

Идентификаторы узлов дерева:
  "/"                                         — корень
  "guide/essentials/"                         — папка (глава)
  "guide/essentials/computed.md"              — страница (заголовок H1)
  "guide/essentials/computed.md#basic-example"— раздел (H2–H4), якорь из {#...}

Номера строк везде 1-based и включительные, как в редакторе.
"""
from __future__ import annotations

import pathlib
import re
from dataclasses import dataclass, field

from . import config

LOCALE_DIR = re.compile(r"^[a-z]{2}(-[a-z]{2,})?$")  # ru, ja, zh-cn и т.д.
HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
ANCHOR_RE = re.compile(r"\s*\{#([^}]+)\}\s*$")
FENCE_RE = re.compile(r"^\s*(```+|~~~+)")
MAX_HEADING_LEVEL = 4

ROOT_ID = "/"
ROOT_TITLE = "Vue.js Documentation"

# Понятные названия папок и порядок, близкий к сайдбару vuejs.org.
DIR_TITLES = {
    "guide": "Guide", "api": "API Reference", "tutorial": "Tutorial", "examples": "Examples",
    "style-guide": "Style Guide", "glossary": "Glossary", "error-reference": "Error Reference",
    "about": "About", "ecosystem": "Ecosystem", "partners": "Partners", "sponsor": "Sponsor",
    "translations": "Translations", "essentials": "Essentials", "components": "Components In-Depth",
    "reusability": "Reusability", "built-ins": "Built-in Components", "scaling-up": "Scaling Up",
    "best-practices": "Best Practices", "typescript": "TypeScript", "extras": "Extra Topics",
}
DIR_ORDER = {
    "": ["guide", "tutorial", "examples", "api", "glossary", "style-guide", "error-reference",
         "about", "ecosystem"],
    "guide": ["introduction.md", "quick-start.md", "essentials", "components", "reusability",
              "built-ins", "scaling-up", "best-practices", "typescript", "extras"],
    "guide/essentials": ["application.md", "template-syntax.md", "reactivity-fundamentals.md",
                         "computed.md", "class-and-style.md", "conditional.md", "list.md",
                         "event-handling.md", "forms.md", "lifecycle.md", "watchers.md",
                         "template-refs.md", "component-basics.md"],
    "guide/components": ["registration.md", "props.md", "events.md", "v-model.md", "attrs.md",
                         "slots.md", "provide-inject.md", "async.md"],
}


@dataclass
class Node:
    """Узел дерева документации: корень, папка, страница или раздел."""
    node_id: str
    kind: str                      # root | directory | page | section
    title: str
    parent_id: str | None
    children: list[str] = field(default_factory=list)
    file_path: str | None = None
    level: int = 0                 # уровень заголовка (1 = страница)
    start_line: int | None = None
    end_line: int | None = None    # включая подразделы
    own_end_line: int | None = None  # до первого подраздела
    heading_path: list[str] = field(default_factory=list)
    url: str | None = None
    summary: str = ""

    def brief(self) -> dict:
        d = {"id": self.node_id, "kind": self.kind, "title": self.title}
        if self.file_path:
            d.update(file_path=self.file_path, start_line=self.start_line, end_line=self.end_line)
        if self.heading_path:
            d["heading_path"] = " > ".join(self.heading_path)
        if self.url:
            d["url"] = self.url
        if self.children:
            d["children_count"] = len(self.children)
        if self.summary:
            d["summary"] = self.summary
        return d


@dataclass
class Chunk:
    chunk_id: str
    file_path: str
    start_line: int
    end_line: int
    section_id: str
    heading_path: list[str]
    url: str
    text: str

    @property
    def title(self) -> str:
        return self.heading_path[-1] if self.heading_path else self.file_path

    def search_text(self) -> str:
        """Текст для эмбеддинга и BM25: путь заголовков даёт контекст куску без заголовка."""
        text = re.sub(r"\(https?://[^)\s]{80,}\)", "(…)", self.text)  # длинные ссылки playground — шум
        return " > ".join(self.heading_path) + "\n" + text

    def payload(self) -> dict:
        return {
            "chunk_id": self.chunk_id, "file_path": self.file_path,
            "start_line": self.start_line, "end_line": self.end_line,
            "section_id": self.section_id, "heading_path": self.heading_path,
            "url": self.url, "text": self.text,
        }


# ---------- вспомогательные функции ----------

def natural_key(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def slugify(title: str) -> str:
    s = re.sub(r"[^\w\s-]", "", title.lower())
    return re.sub(r"[\s_]+", "-", s).strip("-") or "section"


def clean_heading(raw: str) -> tuple[str, str | None]:
    """'`ref()` <sup class="x">API</sup> {#ref}' -> ('ref()', 'ref')"""
    anchor = None
    m = ANCHOR_RE.search(raw)
    if m:
        anchor = m.group(1).strip()
        raw = raw[:m.start()]
    raw = raw.replace("\\<", "\x00")                   # экранированное \<script setup>
    raw = re.sub(r"<[^>]+>[^<]*</[^>]+>", "", raw)   # <sup>..</sup> и т.п.
    raw = re.sub(r"<[^>]+>", "", raw).replace("\x00", "<")
    raw = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", raw)  # [текст](ссылка)
    raw = raw.replace("`", "").replace("*", "").replace("\\", "")
    return re.sub(r"\s+", " ", raw).strip(), anchor


def page_url(rel: str) -> str:
    """guide/essentials/computed.md -> https://vuejs.org/guide/essentials/computed.html"""
    rel = rel[:-3] if rel.endswith(".md") else rel
    if rel == "index":
        return "https://vuejs.org/"
    if rel.endswith("/index"):
        return f"https://vuejs.org/{rel[:-5]}"
    return f"https://vuejs.org/{rel}.html"


def first_sentence(lines: list[str], limit: int = 200) -> str:
    """Краткое описание раздела: первый абзац обычного текста (без кода, HTML, списков-контейнеров)."""
    in_code = False
    for line in lines:
        s = line.strip()
        if FENCE_RE.match(s):
            in_code = not in_code
            continue
        if in_code or not s or s.startswith(("#", "<", ":::", "|", "---", "import ", "-->")):
            continue
        s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s).replace("**", "").replace("`", "")
        if len(re.findall(r"\w", s)) < 15:
            continue
        return s if len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "…"
    return ""


def strip_frontmatter_title(lines: list[str]) -> str | None:
    if lines and lines[0].strip() == "---":
        for line in lines[1:]:
            if line.strip() == "---":
                break
            m = re.match(r"^title:\s*(.+)$", line.strip())
            if m:
                return m.group(1).strip().strip("'\"")
    return None


def is_page(rel: str) -> bool:
    """Берём только страницы из src/, без переводов и служебных папок."""
    parts = rel.split("/")
    if any(p.startswith(".") for p in parts):
        return False
    return not (len(parts) > 1 and LOCALE_DIR.match(parts[0]))


# ---------- разбор одной страницы ----------

def parse_page(rel: str, text: str) -> tuple[list[Node], list[Chunk]]:
    """Строит узлы (страница + разделы) и чанки одного markdown-файла."""
    lines = text.lstrip("\ufeff").splitlines()
    n = len(lines)
    url = page_url(rel)

    # 1) заголовки вне блоков кода
    headings = []   # (line_no, level, title, anchor)
    in_code, fence = False, ""
    for i, line in enumerate(lines, 1):
        m = FENCE_RE.match(line)
        if m:
            mark = m.group(1)[0] * 3
            if not in_code:
                in_code, fence = True, mark
            elif mark == fence:
                in_code = False
            continue
        if in_code:
            continue
        h = HEADING_RE.match(line)
        if h and len(h.group(1)) <= MAX_HEADING_LEVEL:
            title, anchor = clean_heading(h.group(2))
            if title:
                headings.append((i, len(h.group(1)), title, anchor))

    # 2) страница = первый H1 (или title из frontmatter, или имя файла)
    page_title = None
    if headings and headings[0][1] == 1:
        page_title = headings.pop(0)[2]
    page_title = page_title or strip_frontmatter_title(lines) or pathlib.PurePosixPath(rel).stem
    page = Node(rel, "page", page_title, None, file_path=rel, level=1, start_line=1,
                end_line=max(n, 1), heading_path=[page_title], url=url)
    nodes = [page]

    # 3) разделы; повторные H1 считаем разделами второго уровня
    used = set()
    stack = [page]
    for idx, (line_no, level, title, anchor) in enumerate(headings):
        level = max(level, 2)
        anchor = anchor or slugify(title)
        base, k = anchor, 1
        while anchor in used:
            anchor, k = f"{base}-{k}", k + 1
        used.add(anchor)
        end = n
        for nxt_line, nxt_level, _, _ in headings[idx + 1:]:
            if max(nxt_level, 2) <= level:
                end = nxt_line - 1
                break
        while stack[-1].level >= level:
            stack.pop()
        parent = stack[-1]
        node = Node(f"{rel}#{anchor}", "section", title, parent.node_id, file_path=rel,
                    level=level, start_line=line_no, end_line=end,
                    heading_path=parent.heading_path + [title], url=f"{url}#{anchor}")
        parent.children.append(node.node_id)
        nodes.append(node)
        stack.append(node)

    # 4) «собственный» текст узла — до первого подраздела
    by_id = {nd.node_id: nd for nd in nodes}
    for nd in nodes:
        if nd.children:
            nd.own_end_line = by_id[nd.children[0]].start_line - 1
        else:
            nd.own_end_line = nd.end_line
        body = lines[nd.start_line - 1 + (nd.kind == "section"):nd.own_end_line]
        nd.summary = first_sentence(body)
    if not page.summary and page.children:
        page.summary = by_id[page.children[0]].summary

    fm_end = 0   # frontmatter (--- ... ---) — служебные поля, не контент
    if lines and lines[0].strip() == "---":
        fm_end = next((i for i in range(2, n + 1) if lines[i - 1].strip() == "---"), 0)
    chunks = []
    for nd in nodes:
        chunks += chunk_range(lines, nd, skip_until=fm_end if nd is page else 0)
    return nodes, chunks


def _has_content(lines: list[str], skip_heading: bool) -> bool:
    body = lines[1:] if skip_heading else lines
    for line in body:
        s = line.strip()
        if s and s != "---" and not re.fullmatch(r"</?[a-zA-Z][^>]*>", s) and re.search(r"\w", s):
            return True
    return False


def chunk_range(lines: list[str], node: Node, skip_until: int = 0) -> list[Chunk]:
    """Режет собственный текст узла на куски до MAX_CHARS.
    Длинный блок кода режем по строкам, закрывая и заново открывая ``` в каждом куске,
    чтобы Markdown оставался валидным. Номера строк указывают на исходный файл."""
    start, end = max(node.start_line, skip_until + 1), node.own_end_line or node.start_line
    out: list[Chunk] = []
    buf: list[tuple[int, str]] = []    # (номер строки, текст)
    extra_prefix: list[str] = []       # повторно открытый ``` для продолжения кода
    in_code, opener = False, ""

    def emit(closing: str | None = None):
        nonlocal buf
        while buf and not buf[0][1].strip():     # номера строк — по непустым краям
            buf = buf[1:]
        while buf and not buf[-1][1].strip():
            buf = buf[:-1]
        if not buf:
            return
        texts = extra_prefix + [t for _, t in buf] + ([closing] if closing else [])
        starts_with_heading = buf[0][0] == node.start_line and node.kind == "section"
        if not _has_content([t for _, t in buf], starts_with_heading):
            return
        body = "\n".join(texts).strip()
        out.append(Chunk(
            chunk_id=f"{node.node_id}::{len(out)}", file_path=node.file_path,
            start_line=buf[0][0], end_line=buf[-1][0], section_id=node.node_id,
            heading_path=list(node.heading_path), url=node.url, text=body,
        ))

    for no in range(start, end + 1):
        line = lines[no - 1] if no - 1 < len(lines) else ""
        stripped = line.strip()
        just_opened = False
        if FENCE_RE.match(line):
            if not in_code:
                in_code, opener, just_opened = True, stripped, True
            elif re.fullmatch(r"`{3,}|~{3,}", stripped) and stripped[0] == opener[0]:
                in_code = False
        buf.append((no, line))
        size = sum(len(t) + 1 for t in extra_prefix) + sum(len(t) + 1 for _, t in buf)
        if size > config.MAX_CHARS:
            if just_opened:            # не оставляем пустой ``` в конце куска
                buf.pop()
                emit()
                buf, extra_prefix = [(no, line)], []
            elif in_code:
                emit(closing=opener[:3])
                buf, extra_prefix = [], [opener]
            else:
                emit()
                buf, extra_prefix = [], []
    emit()
    return out


# ---------- вся документация ----------

class DocStore:
    """Хранит исходные файлы, дерево разделов и чанки. Источник правды для всех инструментов."""

    def __init__(self, files: dict[str, str]):
        self.files: dict[str, list[str]] = {}
        self.nodes: dict[str, Node] = {ROOT_ID: Node(ROOT_ID, "root", ROOT_TITLE, None)}
        self.chunks: list[Chunk] = []
        for rel in sorted(files, key=natural_key):
            if not is_page(rel):
                continue
            text = files[rel]
            self.files[rel] = text.lstrip("\ufeff").splitlines()
            nodes, chunks = parse_page(rel, text)
            for nd in nodes:
                self.nodes[nd.node_id] = nd
            self.chunks += chunks
        self._build_directories()
        self.chunk_by_id = {c.chunk_id: c for c in self.chunks}

    @classmethod
    def from_dir(cls, docs_dir: pathlib.Path | str = config.DOCS_DIR) -> "DocStore":
        root = find_src_root(pathlib.Path(docs_dir))
        files = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
                 for p in root.rglob("*.md")}
        return cls(files)

    def _build_directories(self):
        pages = [nd for nd in self.nodes.values() if nd.kind == "page"]
        for page in pages:
            parts = page.node_id.split("/")
            parent = ROOT_ID
            for depth in range(len(parts) - 1):
                dir_id = "/".join(parts[:depth + 1]) + "/"
                if dir_id not in self.nodes:
                    name = parts[depth]
                    title = DIR_TITLES.get(name) or name.replace("-", " ").title()
                    self.nodes[dir_id] = Node(dir_id, "directory", title, parent)
                    self.nodes[parent].children.append(dir_id)
                parent = dir_id
            page.parent_id = parent
            self.nodes[parent].children.append(page.node_id)
        # порядок детей у папок + heading_path для страниц/разделов с учётом глав
        for nd in self.nodes.values():
            if nd.kind in ("root", "directory"):
                key = "" if nd.kind == "root" else nd.node_id.rstrip("/")
                order = DIR_ORDER.get(key, [])

                def sort_key(child_id, order=order):
                    name = child_id.rstrip("/").rsplit("/", 1)[-1]
                    is_index = name == "index.md"
                    pos = order.index(name) if name in order else len(order)
                    return (not is_index, pos, natural_key(name))
                nd.children.sort(key=sort_key)
                if nd.kind == "directory":
                    nd.summary = ", ".join(self.nodes[c].title for c in nd.children[:6]) + \
                        (" …" if len(nd.children) > 6 else "")

    # --- доступ ---

    def node(self, node_id: str) -> Node | None:
        return self.nodes.get(self.resolve_id(node_id))

    def resolve_id(self, node_id: str) -> str:
        """Принимает разные формы ссылки на раздел/файл и приводит к id узла."""
        s = (node_id or "").strip()
        if s in self.nodes:
            return s
        s = re.sub(r"^https?://vuejs\.org/?", "", s)
        s = re.sub(r"^(\./)?(data/docs/docs-main/)?(src/)?", "", s).lstrip("/")
        path, _, anchor = s.partition("#")
        if path == "":
            path = "index.md" if anchor else ROOT_ID
        if path.endswith(".html"):
            path = path[:-5] + ".md"
        elif path and not path.endswith((".md", "/")) and path != ROOT_ID:
            if path + ".md" in self.nodes:
                path += ".md"
            elif path + "/" in self.nodes:
                path += "/"
            elif path + "/index.md" in self.nodes:
                path += "/index.md"
        if path.endswith("/") and path + "index.md" in self.nodes and anchor:
            path += "index.md"
        return f"{path}#{anchor}" if anchor else path

    def resolve_file(self, file_path: str) -> str | None:
        rid = self.resolve_id(file_path).partition("#")[0]
        if rid in self.files:
            return rid
        if rid.endswith("/") and rid + "index.md" in self.files:
            return rid + "index.md"
        return None

    def lines(self, file_path: str, start: int, end: int) -> list[str]:
        return self.files[file_path][start - 1:end]


def find_src_root(docs_dir: pathlib.Path) -> pathlib.Path:
    """data/docs/docs-main/src — ищем папку src внутри распакованного архива."""
    if docs_dir.name == "src" and docs_dir.is_dir():
        return docs_dir
    candidates = sorted(p for p in docs_dir.glob("*/src") if p.is_dir())
    if (docs_dir / "src").is_dir():
        candidates.insert(0, docs_dir / "src")
    if not candidates:
        raise FileNotFoundError(f"Не нашёл папку src в {docs_dir}. Сначала: python rag_vue.py fetch")
    return candidates[0]
