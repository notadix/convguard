"""ConvGuard orchestrator: the seam between the approximate and the exact.

check_response() classifies text then feeds the symbol to the Mealy machine;
a BLOCKed response never advances the stage. apply_event() advances the stage
from a trusted context event without any classification. Every decision is
appended to an audit log.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

from convguard.automaton import MealyMachine, Verdict
from convguard.classifier import Classification, ClassifierPipeline, build_default_pipeline
from convguard.policy import Action, Stage, build_banking_machine


@dataclass
class Decision:
    kind: str  # "response" or "event"
    input_text: str
    action: str
    verdict: str
    stage_before: str
    stage_after: str
    classifier_method: str
    classifier_confidence: float
    rationale: str

    @property
    def allowed(self) -> bool:
        return self.verdict == Verdict.ALLOW.value


class ConvGuard:
    def __init__(
        self,
        machine: Optional[MealyMachine] = None,
        classifier: Optional[ClassifierPipeline] = None,
        start_state: Stage = Stage.UNVERIFIED,
    ) -> None:
        self.machine = machine or build_banking_machine()
        self.classifier = classifier or build_default_pipeline()
        self.stage: Stage = start_state
        self.audit_log: List[Decision] = []

    def check_response(self, text: str) -> Decision:
        classification: Classification = self.classifier.classify(text)
        action = classification.action
        transition = self.machine.step(self.stage, action)

        stage_before = self.stage
        if transition.verdict is Verdict.ALLOW:
            self.stage = transition.next_state  # only ALLOW advances the stage

        decision = Decision(
            kind="response",
            input_text=text,
            action=action.value,
            verdict=transition.verdict.value,
            stage_before=str(stage_before),
            stage_after=str(self.stage),
            classifier_method=classification.method,
            classifier_confidence=round(classification.confidence, 3),
            rationale=classification.rationale,
        )
        self.audit_log.append(decision)
        return decision

    def apply_event(self, event: Action) -> Decision:
        if event not in (Action.EV_IDENTITY_VERIFIED, Action.EV_SESSION_RESET):
            raise ValueError(f"{event!r} is not a context event")
        transition = self.machine.step(self.stage, event)
        stage_before = self.stage
        self.stage = transition.next_state
        decision = Decision(
            kind="event",
            input_text="",
            action=event.value,
            verdict=transition.verdict.value,
            stage_before=str(stage_before),
            stage_after=str(self.stage),
            classifier_method="trusted-event",
            classifier_confidence=1.0,
            rationale="context event supplied by host application",
        )
        self.audit_log.append(decision)
        return decision

    def reset(self, start_state: Stage = Stage.UNVERIFIED) -> None:
        self.stage = start_state

    def audit_log_as_dicts(self) -> List[Dict[str, Any]]:
        return [asdict(d) for d in self.audit_log]

    def audit_log_json(self, indent: int = 2) -> str:
        return json.dumps(self.audit_log_as_dicts(), indent=indent)
