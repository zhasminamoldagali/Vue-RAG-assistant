"""Проверки на настоящей документации Vue (если она скачана в data/docs). Без сети."""
import json
import pathlib

import pytest

from vue_rag.docs import DocStore
from vue_rag.retrieval import Retriever
from vue_rag.tools import DocTools

ROOT = pathlib.Path(__file__).resolve().parents[1]
DOCS = ROOT / "data" / "docs"

pytestmark = pytest.mark.skipif(not any(DOCS.glob("*/src")), reason="документация не скачана")


@pytest.fixture(scope="module")
def real():
    store = DocStore.from_dir(DOCS)
    return store, DocTools(store, Retriever(store))


def test_every_chunk_maps_to_its_lines(real):
    store, _ = real
    assert len(store.files) > 100 and len(store.chunks) > 1000
    for c in store.chunks:
        assert 1 <= c.start_line <= c.end_line <= len(store.files[c.file_path])
        assert c.section_id in store.nodes


def test_page_titles_parsed(real):
    store, _ = real
    assert store.nodes["api/sfc-script-setup.md"].title == "<script setup>"
    assert store.nodes["guide/reusability/plugins.md"].title == "Plugins"   # файл с BOM
    assert store.nodes["guide/essentials/"].title == "Essentials"


def test_real_navigation(real):
    _, tools = real
    kids = [c["id"] for c in tools.get_section_contents("guide/essentials/")["children"]]
    assert kids[:3] == ["guide/essentials/application.md", "guide/essentials/template-syntax.md",
                        "guide/essentials/reactivity-fundamentals.md"]
    top = tools.search_documentation_sections("Reactivity Fundamentals")["results"][0]
    assert top["id"] == "guide/essentials/reactivity-fundamentals.md"
    sec = tools.get_section_content("api/reactivity-core.md#ref")
    assert "## ref()" in sec["content"]


def test_keyword_hit_rate_on_eval_set(real):
    store, _ = real
    retriever = Retriever(store)
    questions = json.loads((ROOT / "eval" / "questions.json").read_text(encoding="utf-8"))
    english = [q for q in questions if not any("а" <= ch <= "я" for ch in q["question"].lower())]
    hits = 0
    for q in english:
        res, _ = retriever.search(q["question"], 5, "keyword")
        hits += any(h.chunk.file_path in q["expected_files"] for h in res)
    assert hits / len(english) >= 0.8, f"{hits}/{len(english)}"
