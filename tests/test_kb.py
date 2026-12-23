from __future__ import annotations

from app.kb import KnowledgeBase, get_kb, tokenize
from app.seed_data import ARTICLES, POLICY_EVAL


def test_kb_search_hits_all_policy_eval_questions():
    kb = get_kb()
    hits = 0
    for query, expected in POLICY_EVAL:
        ids = [d["doc_id"] for d in kb.search(query, top_k=3)]
        hits += expected in ids
        assert expected in ids, (query, expected, ids)
    assert hits == len(POLICY_EVAL)


def test_tokenize_chinese_bigrams():
    toks = tokenize("七天无理由退货")
    assert "七天" in toks and "理由" in toks


def test_unknown_query_returns_empty():
    kb = get_kb()
    assert kb.search("zzzqqqxxxx", top_k=3) == []
