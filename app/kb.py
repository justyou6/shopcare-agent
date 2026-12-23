"""Small policy knowledge base with a pure-Python BM25 retriever (Chinese bigrams + words)."""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache
from typing import Any

from .seed_data import ARTICLES

_WORD_RE = re.compile(r"[a-zA-Z0-9_]+")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]+")


def tokenize(text: str) -> list[str]:
    """English words + overlapping character bigrams for Chinese text."""
    text = (text or "").lower()
    tokens = _WORD_RE.findall(text)
    for run in _CJK_RE.findall(text):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


class KnowledgeBase:
    def __init__(self, articles: list[dict[str, str]]):
        self.articles = articles
        self.by_id = {a["doc_id"]: a for a in articles}
        self.docs = [tokenize(a["title"] + "\n" + a["content"]) for a in articles]
        self.n = len(articles)
        self.tfs = [Counter(d) for d in self.docs]
        self.lens = [len(d) for d in self.docs]
        self.avgdl = (sum(self.lens) / self.n) if self.n else 1.0
        df: Counter[str] = Counter()
        for tf in self.tfs:
            df.update(tf.keys())
        self.df = df
        self.postings: dict[str, list[tuple[int, int]]] = {}
        for idx, tf in enumerate(self.tfs):
            for term, freq in tf.items():
                self.postings.setdefault(term, []).append((idx, freq))
        self.k1, self.b = 1.4, 0.75

    def search(self, query: str, top_k: int = 3) -> list[dict[str, Any]]:
        q = tokenize(query)
        scores: dict[int, float] = {}
        for term in set(q):
            postings = self.postings.get(term)
            if not postings:
                continue
            df = self.df[term]
            idf = math.log(1.0 + (self.n - df + 0.5) / (df + 0.5))
            for idx, tf in postings:
                denom = tf + self.k1 * (1 - self.b + self.b * self.lens[idx] / self.avgdl)
                scores[idx] = scores.get(idx, 0.0) + idf * tf * (self.k1 + 1) / denom
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[: max(1, min(top_k, 10))]
        maxs = ranked[0][1] if ranked else 1.0
        results: list[dict[str, Any]] = []
        for idx, score in ranked:
            art = self.articles[idx]
            results.append({
                "doc_id": art["doc_id"],
                "title": art["title"],
                "excerpt": art["content"][:320] + ("…" if len(art["content"]) > 320 else ""),
                "content": art["content"],
                "score": round(score / maxs, 4) if maxs else 0.0,
            })
        return results

    def get(self, doc_id: str) -> dict[str, Any] | None:
        a = self.by_id.get(doc_id)
        if not a:
            return None
        return {**a, "excerpt": a["content"][:320], "score": 1.0}


@lru_cache(maxsize=1)
def get_kb() -> KnowledgeBase:
    return KnowledgeBase(ARTICLES)


def kb_stats() -> dict[str, int]:
    return {"articles": len(get_kb().articles)}
