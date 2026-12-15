"""A deterministic, total Mealy machine M = (Q, Sigma, Delta, delta, lambda, q0).

The provably-correct core: every verdict is a single deterministic table lookup.
It carries no domain knowledge (no banking, no natural language).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Dict, Hashable, Iterable, List, Tuple


class Verdict(Enum):
    """The output alphabet Delta."""

    ALLOW = "ALLOW"
    BLOCK = "BLOCK"

    def __str__(self) -> str:
        return self.value


class IncompleteMachineError(ValueError):
    """Raised when the transition table is not total over Q x Sigma."""


class UndefinedTransitionError(KeyError):
    """Raised when stepping on a state/symbol outside Q x Sigma."""


@dataclass(frozen=True)
class Transition:
    verdict: Verdict
    next_state: Hashable


@dataclass(frozen=True)
class TraceStep:
    index: int
    state_before: Hashable
    symbol: Hashable
    verdict: Verdict
    state_after: Hashable


class MealyMachine:
    def __init__(
        self,
        states: Iterable[Hashable],
        alphabet: Iterable[Hashable],
        transitions: Dict[Tuple[Hashable, Hashable], Tuple[Verdict, Hashable]],
        start_state: Hashable,
    ) -> None:
        self.states = frozenset(states)
        self.alphabet = frozenset(alphabet)
        if start_state not in self.states:
            raise ValueError(f"start state {start_state!r} is not in Q")
        self.start_state = start_state

        table: Dict[Tuple[Hashable, Hashable], Transition] = {}
        for (state, symbol), outcome in transitions.items():
            if state not in self.states:
                raise ValueError(f"transition from unknown state {state!r}")
            if symbol not in self.alphabet:
                raise ValueError(f"transition on unknown symbol {symbol!r}")
            verdict, next_state = outcome
            if not isinstance(verdict, Verdict):
                raise ValueError(f"verdict {verdict!r} is not a Verdict")
            if next_state not in self.states:
                raise ValueError(f"transition to unknown state {next_state!r}")
            table[(state, symbol)] = Transition(verdict, next_state)

        self._table = table
        self._assert_total()

    def _assert_total(self) -> None:
        # Totality is a correctness requirement: no undefined (state, symbol).
        missing = [
            (state, symbol)
            for state in self.states
            for symbol in self.alphabet
            if (state, symbol) not in self._table
        ]
        if missing:
            missing.sort(key=lambda pair: (str(pair[0]), str(pair[1])))
            preview = ", ".join(f"({s!r}, {a!r})" for s, a in missing[:8])
            raise IncompleteMachineError(
                f"transition function is not total; {len(missing)} pair(s) "
                f"undefined, e.g. {preview}"
            )

    def delta(self, state: Hashable, symbol: Hashable) -> Hashable:
        return self._lookup(state, symbol).next_state

    def lam(self, state: Hashable, symbol: Hashable) -> Verdict:
        return self._lookup(state, symbol).verdict

    def _lookup(self, state: Hashable, symbol: Hashable) -> Transition:
        try:
            return self._table[(state, symbol)]
        except KeyError:
            raise UndefinedTransitionError(
                f"no transition for state={state!r} symbol={symbol!r}"
            ) from None

    def step(self, state: Hashable, symbol: Hashable) -> Transition:
        return self._lookup(state, symbol)

    def run(
        self, symbols: Iterable[Hashable], start_state: Hashable | None = None
    ) -> List[TraceStep]:
        state = self.start_state if start_state is None else start_state
        if state not in self.states:
            raise ValueError(f"start state {state!r} is not in Q")
        trace: List[TraceStep] = []
        for index, symbol in enumerate(symbols):
            transition = self._lookup(state, symbol)
            trace.append(
                TraceStep(
                    index=index,
                    state_before=state,
                    symbol=symbol,
                    verdict=transition.verdict,
                    state_after=transition.next_state,
                )
            )
            state = transition.next_state
        return trace
