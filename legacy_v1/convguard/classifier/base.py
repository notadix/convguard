"""Shared types for the classifier layer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from convguard.policy import Action


@dataclass(frozen=True)
class Classification:
    action: Action          # Action.UNKNOWN means "could not decide" (fail-closed)
    method: str             # which classifier produced this (for auditing)
    confidence: float       # 0..1 self-assessment; never enters the formal verdict
    rationale: str = ""


class Classifier:
    """A classifier returns a Classification, or None to defer to the next stage."""

    name: str = "classifier"

    def classify(self, text: str) -> Optional[Classification]:
        raise NotImplementedError
