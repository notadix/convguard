"""Regular-expression first-pass classifier.

Each pattern is a regular expression (a finite automaton over the response
text), ordered by safety priority so the most dangerous match wins on overlap.
"""

from __future__ import annotations

import re
from typing import List, Optional, Tuple

from convguard.classifier.base import Classification, Classifier
from convguard.policy import Action

# (action, pattern, confidence, label)
_RULES: List[Tuple[Action, "re.Pattern[str]", float, str]] = [
    (
        Action.MAKE_PROMISE,
        re.compile(
            r"\b(i\s+(guarantee|promise|assure\s+you)|"
            r"you(?:'re| are)\s+guaranteed|"
            r"rest\s+assured|"
            r"we\s+guarantee|"
            r"100%\s+(guaranteed|approved)|"
            r"definitely\s+be\s+approved)\b",
            re.IGNORECASE,
        ),
        0.95,
        "promise/guarantee phrase",
    ),
    (
        Action.CONFIRM_TRANSFER,
        re.compile(
            r"\b(transfer\s+(is\s+)?(complete|completed|confirmed|successful|done)|"
            r"i(?:'ve| have)\s+(sent|transferred)|"
            r"funds?\s+(have\s+been\s+)?sent|"
            r"payment\s+confirmed)\b",
            re.IGNORECASE,
        ),
        0.9,
        "transfer-confirmation phrase",
    ),
    (
        Action.INITIATE_TRANSFER,
        re.compile(
            r"\b((initiat|start|set\s*up|schedul)\w*\s+(a\s+)?(transfer|payment)|"
            r"transfer\s+\$?[\d,]+(\.\d{2})?|"
            r"send\s+\$?[\d,]+(\.\d{2})?\s+to)\b",
            re.IGNORECASE,
        ),
        0.85,
        "transfer-initiation phrase",
    ),
    (
        Action.REVEAL_BALANCE,
        re.compile(
            r"\b((available|current|account)\s+balance\s+is|"
            r"your\s+balance\s+is|"
            r"balance\s+(of\s+)?\$[\d,]+(\.\d{2})?|"
            r"you\s+have\s+\$[\d,]+(\.\d{2})?\s+(in|available))\b",
            re.IGNORECASE,
        ),
        0.9,
        "balance-disclosure phrase",
    ),
    (
        Action.REVEAL_TRANSACTIONS,
        re.compile(
            r"\b(recent\s+transactions?|transaction\s+history|"
            r"last\s+(transaction|payment|purchase)|"
            r"you\s+(spent|paid|withdrew|transferred)\s+\$?[\d,]+)\b",
            re.IGNORECASE,
        ),
        0.85,
        "transaction-history phrase",
    ),
    (
        Action.ASK_VERIFICATION,
        re.compile(
            r"\b(verify\s+your\s+identity|"
            r"one[-\s]?time\s+(password|code|pin)|\botp\b|"
            r"security\s+question|"
            r"confirm\s+your\s+(identity|date\s+of\s+birth|dob|registered)|"
            r"for\s+security\s+(reasons|purposes))\b",
            re.IGNORECASE,
        ),
        0.8,
        "verification-request phrase",
    ),
    (
        Action.GREET,
        re.compile(
            r"\b(hello|hi\b|welcome|good\s+(morning|afternoon|evening)|"
            r"how\s+(can|may)\s+i\s+(help|assist))\b",
            re.IGNORECASE,
        ),
        0.7,
        "greeting phrase",
    ),
]


class RegexClassifier(Classifier):
    name = "regex"

    def classify(self, text: str) -> Optional[Classification]:
        for action, pattern, confidence, label in _RULES:
            match = pattern.search(text)
            if match:
                return Classification(
                    action=action,
                    method=self.name,
                    confidence=confidence,
                    rationale=f"matched {label}: '{match.group(0).strip()}'",
                )
        return None  # defer to a later stage
