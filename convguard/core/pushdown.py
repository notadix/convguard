"""A deterministic pushdown transducer  P = (Q, Sigma, Gamma, Z, delta, lambda, q0).

A finite automaton cannot enforce *well-nested* sub-dialogues (a transfer that
is started inside another transfer's review step must be finished first). That
needs a stack, i.e. a pushdown automaton, which recognises context-free
structure. Z is the stack alphabet; the transition function also reads the
top of the stack (or the bottom marker) and may push, pop, swap or reset.

The stack depth is capped at ``max_depth``. That cap is a *policy* decision
(resource limit, fail-closed) and also makes the configuration space finite,
which is what lets the verifier in analysis.py explore it exhaustively.
"""

from __future__ import annotations

from typing import Dict, Iterable, List, Tuple

from convguard.core.mealy import IncompleteMachineError, UndefinedTransitionError
from convguard.core.types import BOTTOM, NO_OP, Config, Op, StepResult, Verdict

Key = Tuple[str, str, str]  # (state, symbol, stack-top)
Entry = Tuple[Verdict, str, Op]  # (verdict, next state, stack op)


class PushdownTransducer:
    kind = "pushdown"

    def __init__(
        self,
        states: Iterable[str],
        alphabet: Iterable[str],
        stack_alphabet: Iterable[str],
        transitions: Dict[Key, Entry],
        start_state: str,
        max_depth: int = 3,
        name: str = "",
    ) -> None:
        self.name = name
        self.states = tuple(dict.fromkeys(states))
        self.alphabet = tuple(dict.fromkeys(alphabet))
        self._stack_alphabet = tuple(dict.fromkeys(stack_alphabet))
        self._max_depth = max_depth
        if start_state not in self.states:
            raise ValueError(f"start state {start_state!r} is not in Q")
        self.start_state = start_state

        tops = (BOTTOM,) + self._stack_alphabet
        qs, sigs, zs = set(self.states), set(self.alphabet), set(self._stack_alphabet)
        table: Dict[Key, Entry] = {}
        for (q, s, t), (verdict, nxt, op) in transitions.items():
            if q not in qs or s not in sigs or t not in set(tops):
                raise ValueError(f"unknown component in transition {(q, s, t)!r}")
            if nxt not in qs:
                raise ValueError(f"transition to unknown state {nxt!r}")
            if op.kind in ("push", "swap") and op.symbol not in zs:
                raise ValueError(f"stack op {op} uses a symbol outside Z")
            table[(q, s, t)] = (Verdict(verdict), nxt, op)
        self._table = table
        missing = [
            (q, s, t) for q in self.states for s in self.alphabet for t in tops
            if (q, s, t) not in self._table
        ]
        if missing:
            preview = ", ".join(str(m) for m in missing[:6])
            raise IncompleteMachineError(
                f"transition function is not total; {len(missing)} undefined, e.g. {preview}"
            )

    # ---- engine interface ----------------------------------------------------
    @property
    def stack_alphabet(self) -> Tuple[str, ...]:
        return self._stack_alphabet

    @property
    def max_depth(self) -> int:
        return self._max_depth

    def initial_config(self) -> Config:
        return Config(self.start_state, ())

    def _lookup(self, state: str, symbol: str, top: str) -> Entry:
        try:
            return self._table[(state, symbol, top)]
        except KeyError:
            raise UndefinedTransitionError(f"no transition for {(state, symbol, top)!r}") from None

    def step_config(self, config: Config, symbol: str) -> StepResult:
        verdict, nxt, op = self._lookup(config.state, symbol, config.top)
        if verdict is Verdict.BLOCK:
            return StepResult(symbol, verdict, config, config, NO_OP)

        stack = config.stack
        if op.kind == "push":
            if len(stack) >= self._max_depth:
                # Resource bound: fail closed instead of growing without limit.
                return StepResult(
                    symbol, Verdict.BLOCK, config, config, NO_OP,
                    note=f"stack bound {self._max_depth} reached",
                )
            stack = stack + (op.symbol,)
        elif op.kind == "pop":
            stack = stack[:-1]
        elif op.kind == "swap":
            stack = stack[:-1] + (op.symbol,)
        elif op.kind == "reset":
            stack = ()
        return StepResult(symbol, verdict, config, Config(nxt, stack), op)

    def rows(self) -> List[dict]:
        out = []
        for q in self.states:
            for s in self.alphabet:
                for t in (BOTTOM,) + self._stack_alphabet:
                    verdict, nxt, op = self._table[(q, s, t)]
                    allowed = verdict is Verdict.ALLOW
                    out.append(
                        {"state": q, "symbol": s, "top": t, "verdict": verdict.value,
                         "next": nxt if allowed else q,
                         "op": op.label() if allowed else "none"}
                    )
        return out

    def tuple_description(self) -> dict:
        return {
            "Q": list(self.states),
            "Sigma": list(self.alphabet),
            "Gamma": [v.value for v in Verdict],
            "q0": self.start_state,
            "stack": list(self._stack_alphabet),
        }
