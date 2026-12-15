"""A deterministic, total Mealy machine  M = (Q, Sigma, Gamma, delta, lambda, q0).

This is the provably-correct heart of ConvGuard. Every verdict is a single
dictionary lookup in a table that was proven total at construction time.
There is no domain knowledge, no natural language and no learning in here.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Tuple

from convguard.core.types import NO_OP, Config, StepResult, Verdict


class IncompleteMachineError(ValueError):
    """The transition table is not total over Q x Sigma."""


class UndefinedTransitionError(KeyError):
    """Stepping on a state or symbol outside Q x Sigma."""


class MealyMachine:
    kind = "mealy"

    def __init__(
        self,
        states: Iterable[str],
        alphabet: Iterable[str],
        transitions: Dict[Tuple[str, str], Tuple[Verdict, str]],
        start_state: str,
        name: str = "",
    ) -> None:
        self.name = name
        self.states: Tuple[str, ...] = tuple(dict.fromkeys(states))
        self.alphabet: Tuple[str, ...] = tuple(dict.fromkeys(alphabet))
        if start_state not in self.states:
            raise ValueError(f"start state {start_state!r} is not in Q")
        self.start_state = start_state

        qs, sigs = set(self.states), set(self.alphabet)
        table: Dict[Tuple[str, str], Tuple[Verdict, str]] = {}
        for (q, s), (verdict, nxt) in transitions.items():
            if q not in qs:
                raise ValueError(f"transition from unknown state {q!r}")
            if s not in sigs:
                raise ValueError(f"transition on unknown symbol {s!r}")
            if nxt not in qs:
                raise ValueError(f"transition to unknown state {nxt!r}")
            table[(q, s)] = (Verdict(verdict), nxt)
        self._table = table
        self._assert_total()

    # ---- construction-time proof obligations --------------------------------
    def _assert_total(self) -> None:
        missing = [
            (q, s) for q in self.states for s in self.alphabet if (q, s) not in self._table
        ]
        if missing:
            preview = ", ".join(f"({q}, {s})" for q, s in missing[:6])
            raise IncompleteMachineError(
                f"transition function is not total; {len(missing)} undefined, e.g. {preview}"
            )

    # ---- the machine itself --------------------------------------------------
    def delta(self, state: str, symbol: str) -> str:
        return self._lookup(state, symbol)[1]

    def lam(self, state: str, symbol: str) -> Verdict:
        return self._lookup(state, symbol)[0]

    def _lookup(self, state: str, symbol: str) -> Tuple[Verdict, str]:
        try:
            return self._table[(state, symbol)]
        except KeyError:
            raise UndefinedTransitionError(f"no transition for ({state!r}, {symbol!r})") from None

    # ---- unified engine interface (shared with the pushdown transducer) -----
    def initial_config(self) -> Config:
        return Config(self.start_state, ())

    def step_config(self, config: Config, symbol: str) -> StepResult:
        verdict, nxt = self._lookup(config.state, symbol)
        after = Config(nxt, ()) if verdict is Verdict.ALLOW else config
        return StepResult(symbol, verdict, config, after, NO_OP)

    def rows(self) -> List[dict]:
        out = []
        for q in self.states:
            for s in self.alphabet:
                verdict, nxt = self._table[(q, s)]
                out.append(
                    {"state": q, "symbol": s, "top": None, "verdict": verdict.value,
                     "next": nxt if verdict is Verdict.ALLOW else q, "op": "none"}
                )
        return out

    @property
    def stack_alphabet(self) -> Tuple[str, ...]:
        return ()

    @property
    def max_depth(self) -> int:
        return 0

    def tuple_description(self) -> dict:
        return {
            "Q": list(self.states),
            "Sigma": list(self.alphabet),
            "Gamma": [v.value for v in Verdict],
            "q0": self.start_state,
            "stack": [],
        }

    def table_items(self):
        """(state, symbol) -> (verdict, next_state); used by minimisation."""
        return self._table.items()
