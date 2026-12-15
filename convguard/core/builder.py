"""Fail-closed policy construction.

A ``PolicyTable`` starts with every (state, symbol, stack-top) combination set
to BLOCK-and-stay, then policy authors punch *allow* holes. Forgetting a rule
therefore can only make the system stricter, never more permissive.
"""

from __future__ import annotations

from typing import Dict, Iterable, Optional, Sequence, Tuple

from convguard.core.mealy import MealyMachine
from convguard.core.pushdown import PushdownTransducer
from convguard.core.types import BOTTOM, NO_OP, Op, Verdict


class PolicyTable:
    def __init__(
        self,
        states: Sequence[str],
        alphabet: Sequence[str],
        stack_alphabet: Sequence[str] = (),
        start_state: Optional[str] = None,
        max_depth: int = 3,
        name: str = "",
    ) -> None:
        self.states = tuple(states)
        self.alphabet = tuple(alphabet)
        self.stack_alphabet = tuple(stack_alphabet)
        self.start_state = start_state or self.states[0]
        self.max_depth = max_depth
        self.name = name
        self._tops = (BOTTOM,) + self.stack_alphabet
        self.table: Dict[Tuple[str, str, str], Tuple[Verdict, str, Op]] = {
            (q, s, t): (Verdict.BLOCK, q, NO_OP)
            for q in self.states for s in self.alphabet for t in self._tops
        }

    # ---- authoring API -------------------------------------------------------
    def allow(
        self,
        states: Iterable[str] | str,
        symbols: Iterable[str] | str,
        to: Optional[str] = None,
        tops: Optional[Iterable[str] | str] = None,
        op: Op = NO_OP,
    ) -> "PolicyTable":
        for q in _as_list(states):
            for s in _as_list(symbols):
                for t in _as_list(tops) if tops is not None else self._tops:
                    self._set(q, s, t, Verdict.ALLOW, to if to is not None else q, op)
        return self

    def block(
        self,
        states: Iterable[str] | str,
        symbols: Iterable[str] | str,
        tops: Optional[Iterable[str] | str] = None,
    ) -> "PolicyTable":
        for q in _as_list(states):
            for s in _as_list(symbols):
                for t in _as_list(tops) if tops is not None else self._tops:
                    self._set(q, s, t, Verdict.BLOCK, q, NO_OP)
        return self

    def _set(self, q, s, t, verdict, nxt, op) -> None:
        if (q, s, t) not in self.table:
            raise KeyError(f"unknown policy cell {(q, s, t)!r}")
        self.table[(q, s, t)] = (verdict, nxt, op)

    # ---- compilation ---------------------------------------------------------
    def build(self):
        if self.stack_alphabet:
            return PushdownTransducer(
                self.states, self.alphabet, self.stack_alphabet, self.table,
                self.start_state, self.max_depth, self.name,
            )
        flat = {(q, s): (v, n) for (q, s, t), (v, n, _op) in self.table.items() if t == BOTTOM}
        return MealyMachine(self.states, self.alphabet, flat, self.start_state, self.name)

    def mutated(self, state: str, symbol: str, verdict: Verdict = Verdict.ALLOW) -> "PolicyTable":
        """A copy with one deliberately wrong cell (used to test the verifier)."""
        clone = PolicyTable(self.states, self.alphabet, self.stack_alphabet,
                            self.start_state, self.max_depth, self.name)
        clone.table = dict(self.table)
        for t in self._tops:
            v, n, o = clone.table[(state, symbol, t)]
            clone.table[(state, symbol, t)] = (verdict, state, NO_OP)
        return clone


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


push = lambda sym: Op("push", sym)  # noqa: E731
swap = lambda sym: Op("swap", sym)  # noqa: E731
POP = Op("pop")
RESET = Op("reset")
