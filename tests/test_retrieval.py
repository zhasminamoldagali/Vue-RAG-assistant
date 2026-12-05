"""Приоритет 2: keyword, semantic, hybrid."""
from vue_rag.retrieval import Retriever, rrf, tokenize


def test_tokenize_splits_identifiers():
    t = tokenize("defineProps v-model app.config.errorHandler")
    for tok in ["defineprop", "define", "prop", "v-model", "model", "errorhandler", "error", "handler"]:
        assert tok in t


def test_keyword_finds_exact_api_name(tools):
    res = tools.search_documentation("defineProps", mode="keyword")
    top = res["results"][0]
    assert top["file_path"] == "guide/components/props.md"
    assert top["section_id"] == "guide/components/props.md#props-declaration"
    assert {"start_line", "end_line", "url", "section", "text"} <= top.keys()


def test_rrf_rewards_agreement():
    fused = rrf({"semantic": ["a", "b", "c"], "keyword": ["c", "a", "d"]})
    ids = [cid for cid, _, _ in fused]
    assert ids[0] == "a"            # 1-е и 2-е место
    assert set(ids) == {"a", "b", "c", "d"}
    assert fused[0][2] == {"semantic": 1, "keyword": 2}


def test_hybrid_uses_both_sources(hybrid_tools):
    res = hybrid_tools.search_documentation("computed caching reactive dependencies", mode="hybrid")
    assert res["mode"] == "hybrid"
    assert res["results"][0]["section_id"] == "guide/essentials/computed.md#computed-caching-vs-methods"
    assert any(set(r["ranks"]) == {"semantic", "keyword"} for r in res["results"])


def test_semantic_mode_through_qdrant(hybrid_tools):
    res = hybrid_tools.search_documentation("named slot outlet", mode="semantic", top_k=3)
    assert res["mode"] == "semantic"
    assert res["results"][0]["file_path"] == "guide/components/slots.md"


def test_fallback_to_keyword_when_semantic_fails(store):
    class Broken:
        def search(self, q, k):
            raise ConnectionError("no network")
    tools_ = __import__("vue_rag.tools", fromlist=["DocTools"]).DocTools(store, Retriever(store, Broken()))
    res = tools_.search_documentation("defineProps", mode="hybrid")
    assert res["mode"] == "keyword"
    assert "ConnectionError" in res["note"]
    assert res["results"]


def test_bad_inputs(tools):
    assert "error" in tools.search_documentation("   ")
    assert "error" in tools.search_documentation("x", mode="magic")
    assert tools.search_documentation("zzzqqq", mode="keyword")["results"] == []
