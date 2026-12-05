"""Приоритет 1: чанкинг и метаданные."""
from vue_rag.docs import clean_heading, page_url


def test_locale_dirs_are_skipped(store):
    assert "ru/guide/introduction.md" not in store.files
    assert "guide/essentials/computed.md" in store.files


def test_section_tree_and_lines(store):
    page = store.nodes["guide/essentials/computed.md"]
    assert page.title == "Computed Properties"
    assert page.children == ["guide/essentials/computed.md#basic-example",
                             "guide/essentials/computed.md#computed-caching-vs-methods"]
    caching = store.nodes["guide/essentials/computed.md#computed-caching-vs-methods"]
    writable = store.nodes["guide/essentials/computed.md#writable-computed"]
    assert writable.parent_id == caching.node_id
    assert writable.heading_path == ["Computed Properties", "Computed Caching vs. Methods",
                                     "Writable Computed"]
    lines = store.files["guide/essentials/computed.md"]
    assert lines[caching.start_line - 1].startswith("## Computed Caching")
    # раздел заканчивается последней строкой файла и включает подраздел
    assert caching.end_line == len(lines)
    assert caching.own_end_line == writable.start_line - 1


def test_heading_inside_code_is_ignored(store):
    titles = [n.title for n in store.nodes.values()]
    assert "this is not a heading, it is inside a code block" not in titles


def test_chunk_metadata_points_to_source(store):
    for c in store.chunks:
        src = store.files[c.file_path]
        assert 1 <= c.start_line <= c.end_line <= len(src)
        assert c.section_id in store.nodes
        assert c.url.startswith("https://vuejs.org/")
        assert c.heading_path[0] == store.nodes[c.file_path].title
        # первая строка чанка совпадает с исходной строкой start_line (или это продолжение кода)
        first = c.text.splitlines()[0]
        assert first.strip() in (src[c.start_line - 1].strip(), "```js")


def test_long_code_block_split_keeps_valid_fences(store):
    big = [c for c in store.chunks if c.section_id == "api/long.md#big"]
    assert len(big) > 1
    for c in big:
        assert c.text.count("```") % 2 == 0, c.text
        assert len(c.text) < 1200
    # строки покрывают раздел без дыр
    for a, b in zip(big, big[1:]):
        assert b.start_line == a.end_line + 1


def test_page_without_h1_uses_frontmatter_title(store):
    assert store.nodes["index.md"].title == "Vue.js"
    assert not [c for c in store.chunks if c.file_path == "index.md"]  # <Home /> — не контент


def test_clean_heading_and_urls():
    assert clean_heading("`ref()` <sup class='x'>API</sup> {#ref}") == ("ref()", "ref")
    assert clean_heading(r"\<script setup> {#script-setup}") == ("<script setup>", "script-setup")
    assert page_url("guide/essentials/computed.md") == "https://vuejs.org/guide/essentials/computed.html"
    assert page_url("glossary/index.md") == "https://vuejs.org/glossary/"
