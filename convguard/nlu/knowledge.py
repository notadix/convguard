"""A small local knowledge base: find the facts that answer a question.

Language models guess when they do not know. Instead of baking a few facts into the prompt, each
domain keeps a list of vetted facts; the ones relevant to the customer's question are looked up
here (word overlap weighted by how rare each word is, so "interest" counts for more than "the")
and handed to the model as the only facts it may use. With no model at all the best fact can be
the answer itself. Retrieval only chooses *what the assistant may rely on*: every reply is still
checked by the guard before it is shown.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Dict, Iterable, List, Tuple

_STOPWORDS = frozenset(
    "a an the and or of to in on at for with without is are was were be been am do does did can could would should "
    "will shall may might i me my we our you your it its this that these those what which who whom how when where why "
    "if then so as by from about into than too very just also any some there their them they he she his her not no "
    "yes please tell give show need want know get have has had like much many more most other such only own same "
    "hello hi hey thanks thank ok okay".split()
)


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def tokens(text: str) -> List[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9]+", (text or "").lower()) if w not in _STOPWORDS and len(w) > 1]


@dataclass(frozen=True)
class Fact:
    text: str
    keywords: Tuple[str, ...] = ()


class KnowledgeBase:
    def __init__(self, facts: Iterable[Tuple[str, str]]) -> None:
        """``facts`` are ``("keyword keyword", "The sentence the assistant may say.")`` pairs."""
        self.facts: List[Fact] = [Fact(text, tuple(tokens(kw))) for kw, text in facts]
        self._words: List[set] = [set(tokens(f.text)) | set(f.keywords) for f in self.facts]
        n = max(len(self.facts), 1)
        df: Dict[str, int] = {}
        for ws in self._words:
            for w in ws:
                df[w] = df.get(w, 0) + 1
        self._idf = {w: math.log(1 + n / c) for w, c in df.items()}

    def search(self, query: str, k: int = 3, min_score: float = 1.4) -> List[Tuple[Fact, float]]:
        q = set(tokens(query))
        if not q:
            return []
        scored = []
        for fact, ws in zip(self.facts, self._words):
            overlap = q & ws
            if not overlap:
                continue
            score = sum(self._idf.get(w, 1.0) for w in overlap)
            score += 1.5 * sum(self._idf.get(w, 1.0) for w in q & set(fact.keywords))  # curated keywords count extra
            scored.append((fact, score))
        scored.sort(key=lambda fs: -fs[1])
        return [(f, s) for f, s in scored[:k] if s >= min_score]

    def best(self, query: str, min_score: float = 2.4) -> str:
        hits = self.search(query, 1, min_score)
        return hits[0][0].text if hits else ""

    def confident(self, query: str, min_score: float = 8.0, lead: float = 1.35) -> str:
        """The one fact that clearly answers the question, or "" when it is not clear-cut.

        Clear means a strong match and a real lead over the runner-up, so a question that touches
        two topics ("how do I close my account and what are your hours?") is left to the model."""
        hits = self.search(query, 2, min_score)
        if not hits:
            return ""
        if len(hits) > 1 and hits[0][1] < lead * hits[1][1]:
            return ""
        return hits[0][0].text

    def __len__(self) -> int:
        return len(self.facts)


__all__ = ["Fact", "KnowledgeBase", "tokens"]
