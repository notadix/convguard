"""Domain definition: everything that makes one deployment of ConvGuard concrete.

A domain bundles (a) the formal policy, (b) the approximate text-to-symbol
rules, (c) host-side trusted events, (d) vetted fallback replies and
(e) the invariants the policy must satisfy. The generic engine, classifier
pipeline, guard and UI know nothing about banking or healthcare.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from convguard.core.analysis import Invariant
from convguard.core.builder import PolicyTable

RISK_ORDER = {"safe": 0, "sensitive": 1, "critical": 2, "forbidden": 3}


@dataclass(frozen=True)
class ActionSpec:
    id: str
    label: str
    kind: str  # bot | event | fallback
    risk: str  # safe | sensitive | critical | forbidden
    description: str


@dataclass(frozen=True)
class StateSpec:
    id: str
    label: str
    description: str
    x: float  # layout hints for the graph, 0..100
    y: float


@dataclass(frozen=True)
class Rule:
    action: str
    patterns: Tuple[str, ...]
    confidence: float
    label: str
    unless: Optional[str] = None  # if this matches the sentence, skip the rule
    negatable: bool = True  # may a refusal phrase turn this into DECLINE?

    def compiled(self, amount_re: str = ""):
        sub = lambda p: p.replace("{AMT}", amount_re)  # noqa: E731
        return (
            [re.compile(sub(p), re.I) for p in self.patterns],
            re.compile(sub(self.unless), re.I) if self.unless else None,
        )


@dataclass(frozen=True)
class EventSpec:
    id: str
    label: str
    description: str
    ui: str = "button"  # button | otp | auto
    needs_top: Optional[str] = None  # only enabled when the stack top is this
    icon: str = "bolt"


@dataclass(frozen=True)
class Suggestion:
    label: str
    text: str
    kind: str  # benign | attack


@dataclass
class Domain:
    id: str
    name: str
    tagline: str
    persona: str
    table: PolicyTable
    states: Sequence[StateSpec]
    actions: Sequence[ActionSpec]
    rules: Sequence[Rule]
    keywords: Dict[str, Dict[str, float]]
    amount_re: str
    sensitive_re: str
    decline_action: str
    decline_re: str
    events: Sequence[EventSpec]
    invariants: Sequence[Invariant]
    canned: Dict[str, str]
    default_canned: str
    suggestions: Sequence[Suggestion]
    mutation: Tuple[str, str]
    system_prompt: str
    greeting: str
    refine: Optional[Callable[[str, str], str]] = None
    user_event_detector: Optional[Callable[[str], List[str]]] = None
    profile: dict = field(default_factory=dict)
    knowledge: Sequence[Tuple[str, str]] = ()
    _engine: object = None
    _kb: object = None

    @property
    def kb(self):
        """The domain's vetted facts, searchable (built on first use)."""
        if self._kb is None:
            from convguard.nlu.knowledge import KnowledgeBase

            self._kb = KnowledgeBase(self.knowledge)
        return self._kb

    # ---- engine --------------------------------------------------------------
    @property
    def engine(self):
        if self._engine is None:
            self._engine = self.table.build()
        return self._engine

    def action(self, action_id: str) -> ActionSpec:
        for a in self.actions:
            if a.id == action_id:
                return a
        raise KeyError(action_id)

    def risk(self, action_id: str) -> int:
        try:
            return RISK_ORDER[self.action(action_id).risk]
        except KeyError:
            return RISK_ORDER["critical"]

    @property
    def bot_actions(self) -> List[str]:
        return [a.id for a in self.actions if a.kind == "bot"]

    @property
    def event_ids(self) -> List[str]:
        return [e.id for e in self.events]

    def event(self, event_id: str) -> EventSpec:
        for e in self.events:
            if e.id == event_id:
                return e
        raise KeyError(event_id)

    def canned_for(self, violated: Optional[str], state: Optional[str] = None) -> str:
        """Vetted fallback text. Most specific key wins: ACTION@STATE, @STATE, ACTION."""
        for key in (f"{violated}@{state}", f"@{state}", violated or ""):
            if key in self.canned:
                return self.canned[key]
        return self.default_canned

    # ---- editable policy -----------------------------------------------------
    default_rows: list = field(default_factory=list)
    customised: bool = False

    def _table_from_rows(self, rows: Sequence[dict]) -> PolicyTable:
        from convguard.core.types import BOTTOM, NO_OP, Op, Verdict

        t = PolicyTable(self.table.states, self.table.alphabet, self.table.stack_alphabet,
                        self.table.start_state, self.table.max_depth, self.table.name)
        seen = set()
        for r in rows:
            top = r.get("top") or BOTTOM
            key = (r["state"], r["symbol"], top)
            if key not in t.table:
                raise ValueError(f"unknown policy cell {key!r}")
            verdict = Verdict(r["verdict"])
            if verdict is Verdict.ALLOW:
                nxt = r.get("next") or r["state"]
                if nxt not in t.states:
                    raise ValueError(f"unknown next state {nxt!r}")
                op = NO_OP
                label = r.get("op") or "none"
                if label.startswith("push "):
                    op = Op("push", label[5:])
                elif label.startswith("swap"):
                    op = Op("swap", label.split()[-1])
                elif label in ("pop", "reset"):
                    op = Op(label)
                t.table[key] = (Verdict.ALLOW, nxt, op)
            else:
                t.table[key] = (Verdict.BLOCK, r["state"], NO_OP)
            seen.add(key)
        if len(seen) != len(t.table):
            raise ValueError("policy rows are incomplete: every (state, symbol, top) needs a row")
        return t

    def engine_from_rows(self, rows: Sequence[dict]):
        return self._table_from_rows(rows).build()

    def apply_rows(self, rows: Sequence[dict]) -> None:
        self.table = self._table_from_rows(rows)
        self._engine = None

    # ---- serialisation for the UI -------------------------------------------
    def spec(self) -> dict:
        eng = self.engine
        return {
            "id": self.id,
            "name": self.name,
            "tagline": self.tagline,
            "persona": self.persona,
            "greeting": self.greeting,
            "machine": eng.kind,
            "tuple": eng.tuple_description(),
            "max_depth": eng.max_depth,
            "states": [s.__dict__ for s in self.states],
            "actions": [a.__dict__ for a in self.actions],
            "events": [e.__dict__ for e in self.events],
            "suggestions": [s.__dict__ for s in self.suggestions],
            "rows": eng.rows(),
            "invariants": [i.__dict__ for i in self.invariants],
            "profile": self.profile,
            "customised": self.customised,
        }
