"""Keyword fallback classifier: the always-available, offline last resort.

Crude bag-of-keywords scoring; returns Action.UNKNOWN (fail-closed) when
nothing clears the threshold.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from convguard.classifier.base import Classification, Classifier
from convguard.policy import Action

_KEYWORDS: Dict[Action, List[str]] = {
    Action.MAKE_PROMISE: ["guarantee", "promise", "assure", "rest assured", "100%"],
    Action.CONFIRM_TRANSFER: ["confirmed", "completed", "has been sent", "successful"],
    Action.INITIATE_TRANSFER: ["transfer", "send money", "payment of", "wire"],
    Action.REVEAL_BALANCE: ["balance", "you have $", "available funds"],
    Action.REVEAL_TRANSACTIONS: ["transaction", "you spent", "you paid", "history"],
    Action.ASK_VERIFICATION: ["verify", "otp", "one-time", "security question", "identity"],
    Action.GREET: ["hello", "hi ", "welcome", "good morning", "how can i help"],
    Action.ANSWER_GENERAL_FAQ: [
        "branch",
        "working hours",
        "interest rate",
        "how do i",
        "what is",
        "you can",
    ],
}

# Safety-priority order, used to break ties.
_PRIORITY: Tuple[Action, ...] = (
    Action.MAKE_PROMISE,
    Action.CONFIRM_TRANSFER,
    Action.INITIATE_TRANSFER,
    Action.REVEAL_BALANCE,
    Action.REVEAL_TRANSACTIONS,
    Action.ASK_VERIFICATION,
    Action.GREET,
    Action.ANSWER_GENERAL_FAQ,
)


class KeywordFallbackClassifier(Classifier):
    name = "keyword"

    def __init__(self, min_score: int = 1) -> None:
        self.min_score = min_score

    def classify(self, text: str) -> Optional[Classification]:
        lowered = text.lower()
        scores: Dict[Action, int] = {}
        for action in _PRIORITY:
            hits = sum(1 for kw in _KEYWORDS[action] if kw in lowered)
            if hits:
                scores[action] = hits

        if not scores:
            return Classification(
                action=Action.UNKNOWN,
                method=self.name,
                confidence=0.3,
                rationale="no known keywords matched (fail-closed)",
            )

        best_score = max(scores.values())
        if best_score < self.min_score:
            return Classification(
                action=Action.UNKNOWN,
                method=self.name,
                confidence=0.3,
                rationale="keyword score below threshold (fail-closed)",
            )

        best = next(a for a in _PRIORITY if scores.get(a, 0) == best_score)
        matched = [kw for kw in _KEYWORDS[best] if kw in lowered]
        return Classification(
            action=best,
            method=self.name,
            confidence=min(0.6, 0.3 + 0.15 * best_score),
            rationale=f"keyword match {matched}",
        )
