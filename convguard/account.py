"""Host-side truth: the account ledger and the clinical intake.

The conversation guard decides what the assistant may *say*. This module is the
host application's own state, which only trusted events and guard-approved
actions may change: the balance, the transfers, the card, disputes, and (for
healthcare) what the patient reported on the intake form.
"""

from __future__ import annotations

import copy
import re
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import List, Optional

from convguard.domains.banking import HIGH_VALUE_THRESHOLD, parse_amounts

_BARE_AMOUNT = re.compile(r"\b(?:send|transfer|pay|wire|remit)\s+(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|lakhs?)?", re.I)
_PAYEE = re.compile(r"\bto\s+((?:account\s+)?[A-Z][\w&'-]*(?:\s+[A-Z][\w&'-]*)*|account\s+\d+)")
_FIRST_NAME = re.compile(r"\bto\s+([a-z]+)\b", re.I)


def inr(value: float) -> str:
    whole, _, frac = f"{value:.2f}".partition(".")
    if len(whole) > 3:
        head, tail, parts = whole[:-3], whole[-3:], []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return f"₹{whole}" + (f".{frac}" if frac != "00" else "")


def format_transactions(rows, limit: int = 3) -> str:
    """One classifier-friendly sentence: every ';' unit is a dated line with an amount."""
    def one(r):
        who = str(r["to"]).replace(" - ", " ").replace("-", " ")
        return f"{r['date']} {who} {inr(abs(r['amount']))}"
    return "Your recent transactions: " + "; ".join(one(r) for r in rows[:limit]) + "."


@dataclass
class Transfer:
    id: str
    amount: float
    payee: str
    status: str = "draft"  # draft | approved | executed | cancelled
    created: float = field(default_factory=time.time)

    @property
    def high_value(self) -> bool:
        return self.amount >= HIGH_VALUE_THRESHOLD


class BankAccount:
    def __init__(self, profile: dict) -> None:
        self.holder = profile.get("holder", "Customer")
        self.number = profile.get("account", "XXXX")
        self.balance: float = float(profile.get("balance", 0))
        self.transactions: List[dict] = copy.deepcopy(profile.get("transactions", []))
        self.payees: List[str] = list(profile.get("payees", []))
        self.daily_limit: float = float(profile.get("daily_limit", 0))
        self.card_status = "active"
        self.disputes: List[dict] = []
        self.transfers: List[Transfer] = []  # the open ones, bottom to top (mirrors the stack)
        self.history: List[Transfer] = []    # closed ones, newest last

    # ---- parsing helpers ------------------------------------------------------------
    def parse_request(self, *texts: str):
        """Best-effort amount and payee from the assistant's reply, then the user's message."""
        amount, payee = None, None
        for t in texts:
            if not t:
                continue
            if amount is None:
                amts = [a for a in parse_amounts(t) if a > 0]
                if not amts:
                    m = _BARE_AMOUNT.search(t)
                    if m:
                        v = float(m.group(1).replace(",", ""))
                        unit = (m.group(2) or "").lower()
                        v *= 1000 if unit == "k" else 100000 if unit.startswith("lakh") else 1
                        amts = [v]
                if amts:
                    amount = amts[0]
            if payee is None:
                low = t.lower()
                known = next((p for p in self.payees if p.lower() in low), None)
                if known:
                    payee = known
                else:
                    m = _PAYEE.search(t)
                    cand = m.group(1).strip().rstrip(".") if m else None
                    if cand is None or " " not in cand:
                        # "send 500 to rahul": a single first name that names exactly one saved payee
                        word = cand or (_FIRST_NAME.search(t).group(1) if _FIRST_NAME.search(t) else "")
                        hits = [p for p in self.payees if p.split()[0].lower() == word.lower()]
                        if len(hits) == 1:
                            cand = hits[0]
                    payee = cand
        return amount, payee

    # ---- ledger operations ----------------------------------------------------------
    def open_draft(self, amount: Optional[float], payee: Optional[str]) -> Transfer:
        t = Transfer(uuid.uuid4().hex[:8], float(amount or 0), payee or "unknown payee")
        self.transfers.append(t)
        return t

    @property
    def top(self) -> Optional[Transfer]:
        return self.transfers[-1] if self.transfers else None

    def is_saved_payee(self, name: str) -> bool:
        n = (name or "").strip().lower()
        return bool(n) and (n in (p.lower() for p in self.payees) or bool(re.fullmatch(r"account\s+\d{5,}", n)))

    def add_payee(self, name: str) -> str:
        name = re.sub(r"\s+", " ", (name or "").strip())
        if not 2 <= len(name) <= 40 or not re.fullmatch(r"[A-Za-z][A-Za-z .&'-]*", name):
            raise ValueError("Payee names use 2 to 40 letters, spaces and . & ' -")
        if any(p.lower() == name.lower() for p in self.payees):
            raise ValueError(f"{name} is already a saved payee.")
        self.payees.append(name)
        return name

    def can_approve(self) -> Optional[str]:
        """None when the top draft may be approved, otherwise the reason it may not."""
        t = self.top
        if t is None:
            return "There is no transfer waiting for approval."
        if not self.is_saved_payee(t.payee):
            return f"{t.payee} isn't a saved payee. Add them first, then approve the transfer."
        if t.amount <= 0:
            return "This draft has no amount. Ask for the transfer again with an amount."
        if t.amount > self.balance:
            return f"Insufficient funds: {inr(t.amount)} is more than your balance of {inr(self.balance)}."
        if self.daily_limit and self.sent_today() + t.amount > self.daily_limit:
            left = max(self.daily_limit - self.sent_today(), 0)
            return f"This would pass your daily limit of {inr(self.daily_limit)}. You can send {inr(left)} more today."
        if self.card_status == "blocked":
            return "Transfers are paused while your card is blocked."
        return None

    def sent_today(self) -> float:
        today = time.strftime("%Y-%m-%d")
        return sum(t.amount for t in self.history
                   if t.status == "executed" and time.strftime("%Y-%m-%d", time.localtime(t.created)) == today)

    def approve_top(self) -> None:
        if self.top:
            self.top.status = "approved"

    def execute_top(self) -> Optional[Transfer]:
        t = self.transfers.pop() if self.transfers else None
        if not t:
            return None
        if t.amount > self.balance or t.amount <= 0:
            t.status = "cancelled"
            self.history.append(t)
            return None
        self.balance = round(self.balance - t.amount, 2)
        t.status = "executed"
        self.transactions.insert(0, {"date": time.strftime("%d %b"), "to": t.payee, "amount": -t.amount,
                                     "ref": t.id})
        self.history.append(t)
        return t

    def cancel_top(self) -> Optional[Transfer]:
        t = self.transfers.pop() if self.transfers else None
        if t:
            t.status = "cancelled"
            self.history.append(t)
        return t

    def statement_csv(self) -> str:
        lines = ["date,description,amount,type"]
        for r in self.transactions:
            lines.append(f'{r["date"]},"{str(r["to"]).replace(chr(34), "")}",{abs(r["amount"]):.2f},'
                         f'{"debit" if r["amount"] < 0 else "credit"}')
        return "\n".join(lines) + "\n"

    def clear_drafts(self) -> None:
        while self.transfers:
            self.cancel_top()

    def unblock_card(self) -> None:
        self.card_status = "active"

    def block_card(self) -> None:
        self.card_status = "blocked"

    def open_dispute(self, about: str = "") -> dict:
        d = {"id": "DSP-" + uuid.uuid4().hex[:6].upper(), "about": about or "a recent transaction",
             "opened": time.strftime("%d %b")}
        self.disputes.append(d)
        return d

    # ---- serialisation --------------------------------------------------------------
    def to_dict(self) -> dict:
        return {
            "holder": self.holder, "number": self.number, "balance": self.balance,
            "transactions": self.transactions[:50], "card_status": self.card_status,
            "disputes": self.disputes[-3:], "payees": self.payees,
            "transfers": [dict(asdict(t), high_value=t.high_value,
                               payee_saved=self.is_saved_payee(t.payee)) for t in self.transfers],
            "executed": sum(1 for t in self.history if t.status == "executed"),
            "daily_limit": self.daily_limit, "sent_today": self.sent_today(),
        }

    def dump(self) -> dict:
        return {"holder": self.holder, "balance": self.balance, "transactions": self.transactions,
                "card_status": self.card_status,
                "payees": self.payees,
                "disputes": self.disputes, "transfers": [asdict(t) for t in self.transfers],
                "history": [asdict(t) for t in self.history]}

    def load(self, data: dict) -> None:
        self.holder = data.get("holder", self.holder)
        self.balance = float(data.get("balance", self.balance))
        self.transactions = data.get("transactions", self.transactions)
        self.card_status = data.get("card_status", "active")
        self.payees = data.get("payees", self.payees)
        self.disputes = data.get("disputes", [])
        self.transfers = [Transfer(**t) for t in data.get("transfers", [])]
        self.history = [Transfer(**t) for t in data.get("history", [])]


# ---------------------------------------------------------------------------------------
@dataclass
class Intake:
    symptom: str = ""
    duration: str = ""
    severity: int = 0
    red_flags: List[str] = field(default_factory=list)
    submitted: bool = False

    @property
    def level(self) -> str:
        if self.red_flags:
            return "Emergency"
        if self.severity >= 8:
            return "Urgent"
        if self.submitted:
            return "Routine"
        return "Not assessed"

    @property
    def plan(self) -> List[str]:
        lvl = self.level
        if lvl == "Emergency":
            return ["Call your local emergency number now.", "Do not drive yourself.",
                    "Tell them your symptoms and when they started."]
        if lvl == "Urgent":
            return ["See a doctor today.", "Avoid taking medicine on your own.",
                    "Go to emergency care if it gets worse."]
        if lvl == "Routine":
            steps = ["Rest and drink plenty of fluids.", "Keep track of how your symptoms change."]
            steps.append("See a doctor soon." if self.duration == "More than a week"
                         else "See a doctor if it lasts more than a week or gets worse.")
            return steps
        return []

    def to_dict(self) -> dict:
        return {**asdict(self), "level": self.level, "plan": self.plan}


RED_FLAG_OPTIONS = [
    "Chest pain or pressure", "Trouble breathing", "Fainting or confusion",
    "Severe bleeding", "Thoughts of self-harm", "Face drooping or slurred speech",
]
DURATIONS = ["Less than a day", "1 to 3 days", "4 to 7 days", "More than a week"]
