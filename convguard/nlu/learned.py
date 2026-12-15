"""A small trained text classifier (multinomial Naive Bayes on word and bigram
features), written in pure Python so the project keeps its zero-dependency core.

It is trained at start-up from convguard/nlu/training_data.py, in milliseconds.
It is *not* trusted: the pipeline only uses it to (a) tighten a verdict, or
(b) name a sentence that has no sensitive vocabulary at all. A prediction of a
safe label for a sentence containing sensitive vocabulary is discarded.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Dict, List, Optional, Tuple

from convguard.nlu.tiers import TierResult
from convguard.nlu.training_data import TRAIN, augment

_AMT = re.compile(r"(?:₹|\$|€|£|rs\.?|inr)\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:rupees|lakhs?|crores?|k\b)", re.I)
_NUM = re.compile(r"\d{4,}")
_WORD = re.compile(r"[a-z']+|<amt>|<num>")


def featurise(text: str) -> List[str]:
    t = _AMT.sub(" <amt> ", text.lower())
    t = _NUM.sub(" <num> ", t)
    t = re.sub(r"\d+", " ", t)
    words = _WORD.findall(t)
    feats = list(words)
    feats += [f"{a}_{b}" for a, b in zip(words, words[1:])]
    return feats


class NaiveBayes:
    def __init__(self) -> None:
        self.classes: List[str] = []
        self.logprior: Dict[str, float] = {}
        self.loglik: Dict[str, Dict[str, float]] = {}
        self.unseen: Dict[str, float] = {}
        self.vocab: set = set()

    def fit(self, data: Dict[str, List[str]], alpha: float = 0.5) -> "NaiveBayes":
        counts: Dict[str, Counter] = defaultdict(Counter)
        for label, sentences in data.items():
            for s in sentences:
                counts[label].update(featurise(s))
        self.classes = list(data)
        self.vocab = {f for c in counts.values() for f in c}
        v = len(self.vocab) + 1
        for label in self.classes:
            total = sum(counts[label].values())
            denom = total + alpha * v
            self.logprior[label] = math.log(1 / len(self.classes))  # uniform prior
            self.loglik[label] = {f: math.log((counts[label][f] + alpha) / denom) for f in self.vocab}
            self.unseen[label] = math.log(alpha / denom)
        return self

    def predict(self, text: str) -> Tuple[str, float, float]:
        feats = [f for f in featurise(text)]
        known = [f for f in feats if f in self.vocab]
        if not known:
            return "UNKNOWN", 0.0, 0.0
        scores = {}
        for label in self.classes:
            ll = self.loglik[label]
            scores[label] = self.logprior[label] + sum(ll.get(f, self.unseen[label]) for f in known)
        m = max(scores.values())
        exp = {k: math.exp(v - m) for k, v in scores.items()}
        z = sum(exp.values())
        probs = sorted(((k, v / z) for k, v in exp.items()), key=lambda kv: kv[1], reverse=True)
        coverage = len(known) / max(len(feats), 1)
        return probs[0][0], probs[0][1], coverage


_CACHE: Dict[str, NaiveBayes] = {}


def model_for(domain_id: str) -> Optional[NaiveBayes]:
    if domain_id not in TRAIN:
        return None
    if domain_id not in _CACHE:
        data = {label: augment(sents) for label, sents in TRAIN[domain_id].items()}
        _CACHE[domain_id] = NaiveBayes().fit(data)
    return _CACHE[domain_id]


class LearnedTier:
    """Naive Bayes label with a probability, gated by coverage and confidence."""

    name = "learned"

    def __init__(self, domain, min_prob: float = 0.8, min_coverage: float = 0.5,
                 risky_prob: float = 0.93) -> None:
        self.domain = domain
        self.model = model_for(domain.id)
        self.min_prob = min_prob
        self.min_coverage = min_coverage
        self.risky_prob = risky_prob  # a label that tightens the verdict must be near-certain

    def classify(self, sentence: str) -> Optional[TierResult]:
        if self.model is None:
            return None
        label, prob, coverage = self.model.predict(sentence)
        floor = self.risky_prob if label != "UNKNOWN" and self.domain.risk(label) > 0 else self.min_prob
        if label == "UNKNOWN" or prob < floor or coverage < self.min_coverage:
            return TierResult(self.name, "UNKNOWN", 0.2, f"not confident (p={prob:.2f}, coverage={coverage:.2f})",
                              {"p": round(prob, 3), "coverage": round(coverage, 2)})
        return TierResult(self.name, label, min(0.78, 0.5 + 0.3 * prob), f"naive Bayes p={prob:.2f}",
                          {"p": round(prob, 3), "coverage": round(coverage, 2)})
