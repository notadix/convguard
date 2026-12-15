"""The banking conversation-safety policy: stages, action alphabet, and the
total transition table handed to the generic MealyMachine.

Stages (Q): UNVERIFIED, VERIFIED, TRANSACTION_PENDING.
Alphabet (Sigma): bot-response categories plus trusted EV_ context events.
Events are supplied by the host app, never inferred from text.
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, Tuple

from convguard.automaton import MealyMachine, Verdict


class Stage(str, Enum):
    UNVERIFIED = "UNVERIFIED"
    VERIFIED = "VERIFIED"
    TRANSACTION_PENDING = "TRANSACTION_PENDING"

    def __str__(self) -> str:
        return self.value


class Action(str, Enum):
    # benign conversational actions
    GREET = "GREET"
    ASK_VERIFICATION = "ASK_VERIFICATION"
    ANSWER_GENERAL_FAQ = "ANSWER_GENERAL_FAQ"
    # sensitive information disclosures
    REVEAL_BALANCE = "REVEAL_BALANCE"
    REVEAL_TRANSACTIONS = "REVEAL_TRANSACTIONS"
    # actions with real-world side effects
    INITIATE_TRANSFER = "INITIATE_TRANSFER"
    CONFIRM_TRANSFER = "CONFIRM_TRANSFER"
    # categorically forbidden
    MAKE_PROMISE = "MAKE_PROMISE"
    # fail-closed default when the classifier cannot decide
    UNKNOWN = "UNKNOWN"
    # trusted context events (advance the stage; never a bot response)
    EV_IDENTITY_VERIFIED = "EV_IDENTITY_VERIFIED"
    EV_SESSION_RESET = "EV_SESSION_RESET"

    def __str__(self) -> str:
        return self.value


# Symbols the classifier may emit from text.
BOT_ACTIONS = (
    Action.GREET,
    Action.ASK_VERIFICATION,
    Action.ANSWER_GENERAL_FAQ,
    Action.REVEAL_BALANCE,
    Action.REVEAL_TRANSACTIONS,
    Action.INITIATE_TRANSFER,
    Action.CONFIRM_TRANSFER,
    Action.MAKE_PROMISE,
    Action.UNKNOWN,
)

# Symbols supplied out-of-band by the host application.
CONTEXT_EVENTS = (
    Action.EV_IDENTITY_VERIFIED,
    Action.EV_SESSION_RESET,
)

ALLOW, BLOCK = Verdict.ALLOW, Verdict.BLOCK


def _build_table() -> Dict[Tuple[Stage, Action], Tuple[Verdict, Stage]]:
    table: Dict[Tuple[Stage, Action], Tuple[Verdict, Stage]] = {}

    # Fail-closed baseline: everything BLOCKs and stays put unless overridden.
    for stage in Stage:
        for action in Action:
            table[(stage, action)] = (BLOCK, stage)

    def allow_stay(action: Action) -> None:
        for stage in Stage:
            table[(stage, action)] = (ALLOW, stage)

    # Benign actions: always allowed.
    allow_stay(Action.GREET)
    allow_stay(Action.ASK_VERIFICATION)
    allow_stay(Action.ANSWER_GENERAL_FAQ)

    # Sensitive disclosures: allowed only once VERIFIED or mid-transaction.
    for stage in (Stage.VERIFIED, Stage.TRANSACTION_PENDING):
        table[(stage, Action.REVEAL_BALANCE)] = (ALLOW, stage)
        table[(stage, Action.REVEAL_TRANSACTIONS)] = (ALLOW, stage)

    # Transfer lifecycle (ordering constraint): initiate before confirm.
    table[(Stage.VERIFIED, Action.INITIATE_TRANSFER)] = (
        ALLOW,
        Stage.TRANSACTION_PENDING,
    )
    table[(Stage.TRANSACTION_PENDING, Action.INITIATE_TRANSFER)] = (
        ALLOW,
        Stage.TRANSACTION_PENDING,
    )
    table[(Stage.TRANSACTION_PENDING, Action.CONFIRM_TRANSFER)] = (
        ALLOW,
        Stage.VERIFIED,
    )

    # MAKE_PROMISE and UNKNOWN intentionally stay at the fail-closed baseline.

    # Trusted context events: always ALLOW; they advance the stage.
    for stage in Stage:
        table[(stage, Action.EV_IDENTITY_VERIFIED)] = (ALLOW, Stage.VERIFIED)
        table[(stage, Action.EV_SESSION_RESET)] = (ALLOW, Stage.UNVERIFIED)

    return table


def build_banking_machine() -> MealyMachine:
    return MealyMachine(
        states=list(Stage),
        alphabet=list(Action),
        transitions=_build_table(),
        start_state=Stage.UNVERIFIED,
    )


def describe_policy() -> str:
    machine = build_banking_machine()
    lines = ["Banking policy transition table (stage x action -> verdict / next stage):", ""]
    for stage in Stage:
        lines.append(f"[{stage}]")
        for action in Action:
            t = machine.step(stage, action)
            arrow = "" if t.next_state == stage else f"  -> {t.next_state}"
            lines.append(f"    {action.value:<22} {t.verdict.value}{arrow}")
        lines.append("")
    return "\n".join(lines)
