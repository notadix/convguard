"""Shared value types for the formal core.

States and symbols are plain strings so that policies can be serialised,
audited and loaded without any domain-specific classes.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Tuple

BOTTOM = "⊥"  # the empty-stack marker


class Verdict(str, Enum):
    """The output alphabet Gamma of the transducer."""

    ALLOW = "ALLOW"
    BLOCK = "BLOCK"

    def __str__(self) -> str:  # pragma: no cover - cosmetic
        return self.value


@dataclass(frozen=True)
class Config:
    """An instantaneous description: control state plus stack (bottom first)."""

    state: str
    stack: Tuple[str, ...] = ()

    @property
    def top(self) -> str:
        return self.stack[-1] if self.stack else BOTTOM

    @property
    def depth(self) -> int:
        return len(self.stack)


@dataclass(frozen=True)
class Op:
    """A stack operation attached to a transition."""

    kind: str = "none"  # none | push | pop | swap | reset
    symbol: Optional[str] = None

    def label(self) -> str:
        if self.kind == "push":
            return f"push {self.symbol}"
        if self.kind == "swap":
            return f"swap → {self.symbol}"
        return self.kind


NO_OP = Op()


@dataclass(frozen=True)
class StepResult:
    symbol: str
    verdict: Verdict
    before: Config
    after: Config
    op: Op = NO_OP
    note: str = ""

    @property
    def changed(self) -> bool:
        return self.before != self.after
