"""Exhaustive verification of a policy machine.

Because the configuration space is finite (the pushdown stack is bounded), we
can explore *every* reachable configuration and prove or refute safety
invariants by breadth-first search, instead of merely testing examples. A
violated invariant comes with a shortest counterexample trace.

This is model checking of the policy itself: it validates the rules the
humans wrote, before any conversation ever happens.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from convguard.core.types import Config, Verdict


@dataclass(frozen=True)
class Invariant:
    id: str
    text: str
    kind: str  # never | requires_event | blocked_in_states | requires_top
    symbols: Tuple[str, ...]
    grants: Tuple[str, ...] = ()
    revokes: Tuple[str, ...] = ()
    states: Tuple[str, ...] = ()
    tops: Tuple[str, ...] = ()


@dataclass
class InvariantResult:
    id: str
    text: str
    kind: str
    holds: bool
    counterexample: List[dict] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"id": self.id, "text": self.text, "kind": self.kind,
                "holds": self.holds, "counterexample": self.counterexample}


Node = Tuple[Config, bool]


def explore(engine, grants: Sequence[str] = (), revokes: Sequence[str] = ()):
    """BFS over (configuration, flag). Returns parent map keyed by node."""
    start: Node = (engine.initial_config(), False)
    parent: Dict[Node, Optional[Tuple[Node, str]]] = {start: None}
    queue = deque([start])
    while queue:
        node = queue.popleft()
        config, flag = node
        for sym in engine.alphabet:
            res = engine.step_config(config, sym)
            if res.verdict is not Verdict.ALLOW:
                continue
            new_flag = flag
            if sym in grants:
                new_flag = True
            if sym in revokes:
                new_flag = False
            nxt: Node = (res.after, new_flag)
            if nxt not in parent:
                parent[nxt] = (node, sym)
                queue.append(nxt)
    return parent


def _trace(parent, node: Node, final_symbol: str, engine) -> List[dict]:
    symbols = [final_symbol]
    cur = node
    while parent[cur] is not None:
        prev, sym = parent[cur]
        symbols.append(sym)
        cur = prev
    symbols.reverse()
    out, config = [], engine.initial_config()
    for sym in symbols:
        res = engine.step_config(config, sym)
        out.append({"symbol": sym, "verdict": res.verdict.value,
                    "state": res.after.state, "stack": list(res.after.stack)})
        config = res.after
    return out


def check_invariant(engine, inv: Invariant) -> InvariantResult:
    parent = explore(engine, inv.grants, inv.revokes)
    guarded = set(inv.symbols)
    for node in parent:  # insertion order == BFS order => shortest first
        config, flag = node
        for sym in guarded:
            if sym not in engine.alphabet:
                continue
            res = engine.step_config(config, sym)
            if res.verdict is not Verdict.ALLOW:
                continue
            violated = (
                inv.kind == "never"
                or (inv.kind == "requires_event" and not flag)
                or (inv.kind == "blocked_in_states" and config.state in inv.states)
                or (inv.kind == "requires_top" and config.top not in inv.tops)
            )
            if violated:
                return InvariantResult(
                    inv.id, inv.text, inv.kind, False, _trace(parent, node, sym, engine)
                )
    return InvariantResult(inv.id, inv.text, inv.kind, True)


def reachable(engine) -> Tuple[List[Config], List[str], List[str]]:
    parent = explore(engine)
    configs = [n[0] for n in parent]
    states = sorted({c.state for c in configs}, key=engine.states.index)
    unreachable = [q for q in engine.states if q not in states]
    return configs, states, unreachable


def minimise_mealy(machine) -> Optional[dict]:
    """Moore-style partition refinement on the reachable part (Mealy only)."""
    if machine.kind != "mealy":
        return None
    _, reach_states, _ = reachable(machine)
    table = dict(machine.table_items())
    sig = {q: tuple(table[(q, s)][0].value for s in machine.alphabet) for q in reach_states}
    block = {q: hash(sig[q]) for q in reach_states}
    while True:
        new = {
            q: hash((block[q], tuple(block[table[(q, s)][1]] for s in machine.alphabet)))
            for q in reach_states
        }
        if len(set(new.values())) == len(set(block.values())):
            break
        block = new
    classes: Dict[int, List[str]] = {}
    for q in reach_states:
        classes.setdefault(block[q], []).append(q)
    return {"before": len(reach_states), "after": len(classes), "classes": list(classes.values())}


def verify(engine, invariants: Iterable[Invariant]) -> dict:
    configs, states, unreachable = reachable(engine)
    results = [check_invariant(engine, inv) for inv in invariants]
    entries = len(engine.states) * len(engine.alphabet) * (1 + len(engine.stack_alphabet))
    return {
        "machine": engine.kind,
        "totality": True,  # enforced by the constructor, restated for the report
        "determinism": True,  # a dict has one value per key by construction
        "entries": entries,
        "reachable_states": states,
        "unreachable_states": unreachable,
        "reachable_configs": len(configs),
        "minimisation": minimise_mealy(engine),
        "invariants": [r.as_dict() for r in results],
        "all_hold": all(r.holds for r in results),
    }
