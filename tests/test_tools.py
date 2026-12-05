"""Приоритеты 4–5: навигация и полный контент."""
import json


def test_tree(tools):
    res = tools.get_documentation_tree(max_depth=2)
    tree = res["tree"]
    assert tree.splitlines()[0] == "Vue.js Documentation [/]"
    assert "Guide [guide/]" in tree
    assert "Components In-Depth [guide/components/]" in tree
    assert "props.md" not in tree            # глубина 2 — страницы скрыты
    assert "(+2)" in tree                    # но видно, что дети есть


def test_subtree(tools):
    tree = tools.get_documentation_tree(max_depth=3, root_id="guide/components/")["tree"]
    assert "Props [guide/components/props.md]" in tree
    assert "One-Way Data Flow [guide/components/props.md#one-way-data-flow]" in tree


def test_section_contents_children(tools):
    res = tools.get_section_contents("guide/components/")
    assert [c["id"] for c in res["children"]] == ["guide/components/props.md",
                                                  "guide/components/slots.md"]
    res = tools.get_section_contents("guide/essentials/computed.md#computed-caching-vs-methods")
    child = res["children"][0]
    assert child["id"].endswith("#writable-computed")
    assert child["start_line"] and child["summary"].startswith("Computed properties are by default")
    assert res["parent"]["id"] == "guide/essentials/computed.md"


def test_search_sections_by_title(tools):
    res = tools.search_documentation_sections("named slots")
    assert res["results"][0]["id"] == "guide/components/slots.md#named-slots"
    res = tools.search_documentation_sections("writable computed")
    assert res["results"][0]["id"].endswith("#writable-computed")


def test_get_section_content_includes_subsections(tools, store):
    res = tools.get_section_content("guide/essentials/computed.md#computed-caching-vs-methods")
    assert "Computed Caching vs. Methods" in res["content"]
    assert "Writable Computed" in res["content"]
    assert "Basic Example" not in res["content"]
    first_no = int(res["content"].split("|")[0])
    assert first_no == res["start_line"]


def test_get_content_by_lines(tools, store):
    lines = store.files["guide/components/props.md"]
    res = tools.get_content_by_lines("guide/components/props.md", 3, 5)
    assert res["content"].splitlines() == [f"{n}| {lines[n - 1]}" for n in (3, 4, 5)]
    assert "error" in tools.get_content_by_lines("guide/components/props.md", 50, 60)
    assert "error" in tools.get_content_by_lines("guide/components/props.md", 5, 2)


def test_get_file_content_and_path_forms(tools):
    a = tools.get_file_content("guide/components/props.md")
    for alias in ["/guide/components/props.md", "guide/components/props",
                  "https://vuejs.org/guide/components/props.html", "src/guide/components/props.md"]:
        assert tools.get_file_content(alias)["content"] == a["content"], alias
    short = tools.get_file_content("guide/essentials/computed.md", max_lines=5)
    assert short["end_line"] == 5 and "note" in short and short["sections"]


def test_not_found_suggests(tools):
    res = tools.get_section_content("guide/components/prop.md#one-way")
    assert "error" in res and "guide/components/props.md" in res["did_you_mean"]
    assert "error" in tools.get_file_content("../../etc/passwd")
    assert "error" in tools.get_section_content("guide/")   # папка — не раздел


def test_dispatch(tools):
    assert tools.call("get_section_contents", '{"section_id": "guide/"}')["node"]["kind"] == "directory"
    assert "error" in tools.call("rm_rf", {})
    assert "error" in tools.call("get_section_content", "{not json")
    assert "error" in tools.call("get_section_content", {"wrong": 1})
    # всё сериализуется для LLM
    for name, args in [("get_documentation_tree", {}), ("search_documentation", {"query": "props"}),
                       ("get_file_content", {"file_path": "guide/components/slots.md"})]:
        json.dumps(tools.call(name, args), ensure_ascii=False)
