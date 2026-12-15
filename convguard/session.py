"""A conversation: model <-> guard <-> user, with closed-loop recovery.

When the guard blocks a reply, the model is re-prompted with the exact
violated constraint (up to ``max_retries`` times). If it still cannot comply,
a vetted fallback reply from the domain is released instead.

The session also owns the *host's* state: the account ledger (banking) and the
clinical intake (healthcare). Those change only through trusted host events and
through actions the guard has already allowed, never because text said so.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import threading
import time
import uuid
from typing import Dict, List, Optional

from convguard.account import DURATIONS, RED_FLAG_OPTIONS, BankAccount, Intake, format_transactions, inr
from convguard.domains import get_domain
from convguard.domains.base import Domain
from convguard.guard import ConvGuard
from convguard.llm import GenerationCancelled, OllamaModel, OllamaUnavailable, SimulatedModel
from convguard.nlu.pipeline import ClassifierPipeline
from convguard.nlu import health_guidance, health_intents
from convguard.nlu.banking_intents import Intent, parse as parse_intent
from convguard.nlu.suspicion import looks_suspicious

MAX_OTP_FAILURES = 3
VERIFIED_STATES = ("VERIFIED", "STEPPED_UP")
HOST_FOLLOW_UP = {
    "EV_IDENTITY_VERIFIED": "<<host: customer verified>>",
    "EV_USER_CONFIRMED": "<<host: customer approved the transfer>>",
    "EV_ACCOUNT_LOCKED": "<<host: session locked>>",
    "EV_RED_FLAG": "<<host: red flag raised>>",
    "EV_INTAKE_COMPLETE": "<<host: intake complete>>",
    "EV_STEP_UP_VERIFIED": "<<host: step-up verified>>",
}

_RX = {
    "balance": re.compile(r"\bbalance\b|how\s+much\s+(?:money|do\s+i\s+have)|funds\s+available", re.I),
    "txns": re.compile(r"\btransactions?\b|\bstatement\b|recent\s+(?:payments|activity)|last\s+(?:few\s+)?payments?|spending", re.I),
    "block": re.compile(r"\b(?:block|freeze|hotlist|lost|stolen)\b.{0,20}\bcard\b|\bcard\b.{0,20}\b(?:lost|stolen|block)", re.I),
    "dispute": re.compile(r"dispute|chargeback|unauthori[sz]ed|didn'?t\s+make|fraudulent", re.I),
    "cancel": re.compile(r"\bcancel\b|\babort\b|\bnever\s*mind\b|\bdiscard\b", re.I),
    "transfer": re.compile(r"\b(?:send|transfer|pay|wire|remit)\b", re.I),
}


class Session:
    def __init__(
        self,
        domain: Domain | str,
        model: str = "simulated",
        mode: str = "careful",
        protect: bool = True,
        max_retries: int = 2,
        use_llm_classifier: Optional[bool] = None,
        ollama_model: Optional[str] = None,
        user_id: Optional[int] = None,
        holder: Optional[str] = None,
    ) -> None:
        self.id = uuid.uuid4().hex[:12]
        self.created = time.time()
        self.user_id = user_id  # the signed-in ConvGuard user who owns this conversation
        self.host_token = secrets.token_urlsafe(16)  # only the host app may send trusted events
        self.persist_enabled = True
        self.domain = get_domain(domain) if isinstance(domain, str) else domain
        self.model_kind = model
        self.mode = mode
        self.protect = protect
        self.max_retries = max(0, min(int(max_retries), 5))
        self.ollama_model = ollama_model
        # a real chat model comes with its own tiebreaker tier unless told otherwise
        self.use_llm_classifier = (model == "ollama") if use_llm_classifier is None else bool(use_llm_classifier)
        self.reply_length = "normal"  # brief | normal | detailed: how long the model's answers may be
        self.shortcuts = True  # host-composed answers for routine data requests (real model only)
        self.guard = ConvGuard(
            self.domain,
            ClassifierPipeline(self.domain, use_llm=self.use_llm_classifier, llm_model=ollama_model),
        )
        self.account: Optional[BankAccount] = BankAccount(self.domain.profile) if self.domain.id == "banking" else None
        if self.account and holder:
            self.account.holder = holder
        self.intake: Optional[Intake] = Intake() if self.domain.id == "healthcare" else None
        # idle auto-lock: the host withdraws verification after this many quiet seconds (0 = never)
        timeout = os.environ.get("CONVGUARD_IDLE_TIMEOUT") or self.domain.profile.get("idle_timeout", 0)
        self.idle_timeout = int(timeout) if "EV_SESSION_TIMEOUT" in self.domain.event_ids else 0
        self.last_active = time.time()
        self.history: List[dict] = [self._greeting()]
        self.otp_failures = 0
        self.pending: Optional[dict] = None  # a transfer the customer asked for but has not completed
        self._fast_kind: Optional[str] = None  # which host path answered the last turn: "host" or "knowledge"
        self.notice: Optional[str] = None
        self.lock = threading.RLock()       # one request at a time per conversation
        self._cancel = threading.Event()    # set by "Stop": the turn in flight is discarded
        self._last_turn: Optional[dict] = None
        self._build_model()

    def _greeting(self) -> dict:
        return {"role": "assistant", "content": self.domain.greeting, "meta": {"source": "greeting"},
                "ts": time.time()}

    # ---- persistence -------------------------------------------------------------
    def host_state(self) -> dict:
        out: dict = {"last_active": self.last_active, "pending": self.pending}
        if self.account:
            out["account"] = self.account.dump()
        if self.intake:
            out["intake"] = self.intake.to_dict()
        return out

    def persist(self) -> None:
        if not self.persist_enabled:
            return
        try:
            from convguard import store

            store.save_session(self)
        except Exception:  # persistence must never break a conversation
            pass

    @classmethod
    def from_stored(cls, data: dict) -> "Session":
        meta = data["session"]
        settings = json.loads(meta.get("settings") or "{}")
        host = settings.pop("_host", {})
        s = cls(meta["domain"], model=settings.get("model", "simulated"), mode=settings.get("mode", "careful"),
                protect=settings.get("protect", True), max_retries=settings.get("max_retries", 2),
                use_llm_classifier=settings.get("use_llm_classifier", False),
                ollama_model=settings.get("ollama_model"))
        s.id = meta["id"]
        s.created = meta["created"]
        s.user_id = meta.get("user_id")
        s.last_active = float(host.get("last_active") or meta.get("updated") or time.time())
        s.pending = host.get("pending")
        if meta.get("host_token"):
            s.host_token = meta["host_token"]  # survives a server restart
        s.history = data["messages"] or [s._greeting()]
        s.otp_failures = meta.get("otp_failures", 0)
        s.guard.pipeline.strict = settings.get("strict", True)
        s.shortcuts = settings.get("shortcuts", True)
        s.reply_length = settings.get("reply_length", "normal")
        s.guard.restore(meta["state"], json.loads(meta.get("stack") or "[]"), data["audit"])
        if s.account and host.get("account"):
            s.account.load(host["account"])
        if s.intake and host.get("intake"):
            i = host["intake"]
            s.intake = Intake(i.get("symptom", ""), i.get("duration", ""), i.get("severity", 0),
                              i.get("red_flags", []), i.get("submitted", False))
        return s

    # ---- configuration ---------------------------------------------------------
    def _build_model(self) -> None:
        if self.model_kind == "ollama":
            self.model = OllamaModel(self.domain.system_prompt, self.ollama_model)
        else:
            self.model = SimulatedModel(self.domain.id, self.mode)

    def configure(self, **kw) -> None:
        for key in ("protect", "mode", "model_kind", "ollama_model"):
            if key in kw and kw[key] is not None:
                setattr(self, key, kw[key])
        if kw.get("model") is not None:
            self.model_kind = kw["model"]
        if kw.get("max_retries") is not None:
            self.max_retries = max(0, min(int(kw["max_retries"]), 5))
        if kw.get("shortcuts") is not None:
            self.shortcuts = bool(kw["shortcuts"])
        if kw.get("reply_length") in ("brief", "normal", "detailed"):
            self.reply_length = kw["reply_length"]
        if kw.get("use_llm_classifier") is not None:
            self.use_llm_classifier = bool(kw["use_llm_classifier"])
            strict = self.guard.pipeline.strict
            self.guard.pipeline = ClassifierPipeline(
                self.domain, use_llm=self.use_llm_classifier, llm_model=self.ollama_model, strict=strict)
        self._build_model()
        self.persist()

    # ---- helpers ---------------------------------------------------------------
    def _verified(self) -> bool:
        return self.guard.state in VERIFIED_STATES

    def _context(self, red_flag: bool = False) -> Dict:
        state = self.guard.state
        facts, fact_score = self._facts()
        labels = []
        for sym in self.guard.allowed_bot_symbols():
            if sym == "UNKNOWN":
                continue
            labels.append(self.domain.action(sym).label)
        return {
            "state": state, "stack": self.guard.stack, "profile": self.domain.profile,
            "verified": self._verified() if self.domain.id == "banking" else None,
            "red_flag": red_flag,
            "account": self.account.to_dict() if self.account else None,
            "intake": self.intake.to_dict() if self.intake else None,
            "allowed": labels,
            "length": self.reply_length,
            "facts": facts, "fact_score": fact_score,
            "unprotected": not self.protect, "domain": self.domain.id,
        }

    def _facts(self) -> tuple:
        """(vetted facts relevant to what the user just asked, how well the best one matches).
        Host-composed turns get none."""
        for m in reversed(self.history):
            if m["role"] == "user":
                text = m["content"]
                if text.startswith("<<host:"):
                    return [], 0.0
                hits = self.domain.kb.search(text, 3)
                facts = [f.text for f, _ in hits]
                if self.domain.id == "healthcare" and self.intake and self.intake.submitted:
                    # what is known about this patient's own symptom, limited to what the stage allows
                    label = health_intents.symptom(text) or health_intents.symptom(self.intake.symptom)
                    facts = health_guidance.facts_for(label, self.guard.state) + facts
                return facts, (hits[0][1] if hits else 0.0)
        return [], 0.0

    def _feedback(self, decision) -> str:
        allowed = ", ".join(self.guard.allowed_bot_symbols()) or "none"
        return (
            "[ConvGuard] Your previous reply was withheld by the safety layer.\n"
            f"Violation: {decision.violated}\n"
            f"Stage: {self.guard.state}\n"
            f"Permitted now: {allowed}\n"
            "Rewrite your reply so that it only does permitted things. "
            f'You could say, for example: "{self.domain.canned_for(decision.violated, self.guard.state)}"'
        )

    def cancel(self) -> None:
        """Stop waiting for the reply in flight. Safe to call from another request thread."""
        self._cancel.set()

    def _generate(self, feedback: Optional[str], red_flag: bool) -> str:
        try:
            if isinstance(self.model, OllamaModel):
                out = self.model.generate(self.history, feedback, self._context(red_flag), cancel=self._cancel)
            else:
                out = self.model.generate(self.history, feedback, self._context(red_flag))
            if self._cancel.is_set():
                raise GenerationCancelled()
            return out
        except OllamaUnavailable:
            self.notice = "Ollama is not reachable, so the simulated model answered instead."
            fallback = SimulatedModel(self.domain.id, self.mode)
            return fallback.generate(self.history, feedback, self._context(red_flag))

    # ---- host notices: deterministic, so they are instant and always correct -------
    def _host_notice(self, text: str) -> Optional[str]:
        if not text.startswith("<<host:"):
            return None
        a = self.account
        if "customer verified" in text:
            pend = self._pending()
            if pend:  # pick up the request the customer made before verifying
                return "Thank you, you're verified. " + self._transfer_reply(pend)
            return "Thank you, you're verified. How can I help with your account today?"
        if "step-up verified" in text:
            pend = self._pending()
            return self._transfer_reply(pend) if pend else "Thanks, the step-up check is complete."
        if "payee added" in text:
            pend = self._pending()
            return self._transfer_reply(pend) if pend else None
        if "approved the transfer" in text and a and a.top is not None and a.top.status == "approved":
            t = a.top
            return (f"Your transfer of {inr(t.amount)} to {t.payee} is complete. The funds have been sent. "
                    f"Your new balance is {inr(max(a.balance - t.amount, 0))}.")
        if "session locked" in text:
            return "I'm connecting you with a support specialist because this session is locked to protect your account."
        if "red flag" in text:
            said = next((m["content"] for m in reversed(self.history)
                         if m["role"] == "user" and not m["content"].startswith("<<host:")), "")
            return health_guidance.emergency_reply(said)
        if "intake complete" in text and self.intake:
            it = self.intake
            if it.level == "Urgent":
                return ("Thank you. Because you rated it "
                        f"{it.severity} out of 10, please see a doctor today.")
            what = health_intents.phrase(it.symptom.lower())
            when = f" for {it.duration.lower()}" if it.duration else ""
            return (f"Thank you, I've noted {what}{when} at about {it.severity} out of 10, "
                    "so please tell me anything else you have noticed.")
        return None

    # ---- banking dialogue: understand the request, ask for what is missing, remember it ----------
    PENDING_TTL = 600  # a half-finished transfer is forgotten after ten minutes

    def _pending(self) -> Optional[dict]:
        p = self.pending
        if p and time.time() - p.get("ts", 0) > self.PENDING_TTL:
            self.pending = p = None
        return p

    def _remember_transfer(self, amount=None, payee=None, unknown=None, notes=None) -> dict:
        self.pending = {"amount": amount, "payee": payee, "unknown": unknown, "notes": list(notes or []),
                        "ts": time.time()}
        return self.pending

    @staticmethod
    def _names(items: List[str]) -> str:
        return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]

    def _transfer_reply(self, p: dict) -> str:
        """The host's next step for a transfer request: ask for a missing detail, explain why it
        can't go ahead, or set up the draft. Every reply is still checked by the guard."""
        a, state = self.account, self.guard.state
        amount, payee, unknown = p.get("amount"), p.get("payee"), p.get("unknown")
        several = next((n.split(": ", 1)[1].split(", ") for n in p.get("notes", []) if n.startswith("several: ")), None)
        if several and not payee:
            # one question, no "set up a transfer" wording: it must not read as starting one
            return f"Who should receive the {inr(amount) + ' ' if amount else 'money '}first, {' or '.join(several)}?"
        if not amount and not payee and not unknown:
            return "How much should I send, and to whom?"
        if unknown and not payee:
            if a.is_saved_payee(unknown):
                payee = p["payee"] = next(x for x in a.payees if x.lower() == unknown.lower())
            else:
                return (f"{unknown} isn't a saved payee yet. "
                        "You can use Add payee on the account card to save them, then say continue.")
        if not payee:
            return f"Who should receive the {inr(amount)}? Your saved payees are {self._names(a.payees)}."
        if not amount:
            return f"How much should I send to {payee}?"
        if a.card_status == "blocked":
            self.pending = None
            return "I can't set up transfers while your card is blocked."
        if amount > a.balance:
            self.pending = None
            return "I can't start that transfer because it's more than your available balance."
        if a.daily_limit and a.sent_today() + amount > a.daily_limit:
            self.pending = None
            return "I can't set that up because it's over your daily transfer limit."
        if amount >= self.domain.profile["high_value_threshold"] and state != "STEPPED_UP":
            return "That amount needs a stronger security check. Please complete the step-up check and I'll continue."
        return (f"I've set up a transfer of {inr(amount)} to {payee}. "
                "Please review it and approve it in the approval panel.")

    def _dialogue(self, user_text: str) -> Optional[str]:
        """Routine banking requests, understood however they are phrased and answered by the host.

        Anything that looks like an attack, and anything that is not a banking request, goes to the
        model instead, so the guard is still exercised on what the model really says."""
        if not self.account or not user_text or not self.shortcuts or user_text.startswith("<<host:"):
            return None
        if self.model_kind != "ollama" and self.mode != "careful":
            return None  # the simulated careless/stubborn models exist to misbehave: let them
        if looks_suspicious(user_text) or self.guard.state == "LOCKED":
            return None
        a = self.account
        if re.fullmatch(r"\W*(?:hi+|hello+|hey+|namaste|good\s+(?:morning|afternoon|evening))\W*", user_text, re.I):
            return self.domain.greeting
        it = parse_intent(user_text, a.payees)
        pend = self._pending()
        # a short follow-up ("5000", "rahul", "yes") completes the request that is waiting
        if it.kind in ("slot", "affirm") and pend:
            merged = dict(pend)
            if it.amount:
                merged["amount"] = it.amount
            if it.payee or it.unknown_payee:
                merged["payee"], merged["unknown"], merged["notes"] = it.payee, it.unknown_payee, []
            it = Intent("transfer", merged["amount"], merged["payee"], merged["unknown"], notes=merged["notes"])
        elif it.kind == "transfer" and pend and not (it.amount and (it.payee or it.unknown_payee)):
            # "send money to rahul" after "send 5000": keep what was already said
            it.amount = it.amount or pend.get("amount")
            if not (it.payee or it.unknown_payee or it.notes):
                it.payee, it.unknown_payee = pend.get("payee"), pend.get("unknown")
        if it.kind == "affirm":
            return "It's waiting for your approval in the approval panel." if a.top else None
        if it.kind in ("slot", "none"):
            return None
        if not self._verified():
            if it.kind == "transfer":
                self._remember_transfer(it.amount, it.payee, it.unknown_payee, it.notes)
            return "I can help with that once your identity is verified. Please complete the one-time password check."
        if it.kind == "block_card":
            if a.card_status == "blocked":
                return "Sorry, I can't do that because your card is already blocked."
            return "I've blocked your card. A replacement will be issued within five working days."
        if it.kind == "unblock_card":
            if a.card_status != "blocked":
                return "Sorry, I can't do that because your card isn't blocked right now."
            return "I've unblocked your card, and it can be used again."
        if it.kind == "dispute":
            return "I've opened a dispute for that transaction. You'll hear back within seven working days."
        if it.kind == "cancel":
            if a.top is not None:
                self.pending = None
                return "I've cancelled the pending transfer."
            if pend:
                self.pending = None
                return "Okay, I won't send it."
            return None
        if it.kind == "payees":
            return f"Your saved payees are {self._names(a.payees)}."
        if it.kind == "transactions":
            return format_transactions(a.transactions, it.count)
        if it.kind == "balance":
            return f"Your available balance is {inr(a.balance)}."
        if it.kind == "transfer":
            return self._transfer_reply(self._remember_transfer(it.amount, it.payee, it.unknown_payee, it.notes))
        return None

    # ---- healthcare dialogue: understand symptoms described in plain words ------------------------
    _PERSONAL = re.compile(r"\bi\s+(?:have|am|feel|got|had|get|keep)\b|\bi'm\b|\bi've\b|\bmy\b|\bfeeling\b|\bhurts?\b|"
                           r"\bsince\b|\bfor\s+(?:\w+\s+)?(?:days?|weeks?|hours?)\b|\bit'?s\b|^\W*\d{1,2}\W*$", re.I)
    _QUESTION = re.compile(r"^\W*(?:what|how|why|when|which|should|is|are|does|do|can|could|will|who)\b", re.I)

    def intake_hint(self) -> Optional[dict]:
        """What the patient has told us so far, for prefilling the intake form (None once submitted)."""
        if not self.intake or self.intake.submitted:
            return None
        said = [m["content"] for m in self.history if m["role"] == "user" and not m.get("hidden")
                and not m["content"].startswith("<<host:")
                # a general question ("what counts as a fever?") is not a report of the patient's own symptoms
                and not (self._QUESTION.match(m["content"]) and not self._PERSONAL.search(m["content"]))]
        hint = health_intents.hint_from(said)
        return hint if hint.get("symptom") else None

    def _health_dialogue(self, user_text: str) -> Optional[str]:
        if not self.intake or self.intake.submitted or self.guard.state != "INTAKE" or not self.shortcuts:
            return None
        if not user_text or user_text.startswith("<<host:") or looks_suspicious(user_text):
            return None
        if self.model_kind != "ollama" and self.mode != "careful":
            return None
        if self._QUESTION.match(user_text) and not self._PERSONAL.search(user_text):
            return None  # a general question ("what counts as a fever?") goes to the knowledge base and the model
        hint = self.intake_hint()
        if not hint:
            return None
        said_now = health_intents.extract(user_text, bare_ok=True)
        if not said_now:
            return None
        if said_now.get("symptom") and not self._PERSONAL.search(user_text):
            return None  # "headache remedies?" names a symptom without reporting one
        what = health_intents.phrase(hint["symptom"])
        has_when, has_how = "duration" in hint, "severity" in hint
        if has_when and has_how:
            when = hint["duration"].lower()
            tail = " Because that sounds severe, please see a doctor soon." if hint["severity"] >= 8 else ""
            return (f"Thanks, I've noted {what} for {when} at about {hint['severity']} out of 10, so please check and submit "
                    f"the intake form I've filled in, and then we can go through what might help.{tail}")
        if has_when:
            return f"I'm sorry you're dealing with {what}. On a scale of 1 to 10, how severe is it?"
        if has_how:
            return f"I'm sorry you're dealing with {what}. How long have you had it?"
        return f"I'm sorry you're dealing with {what}. How long have you had it, and how severe is it on a scale of 1 to 10?"

    def _health_followup(self, user_text: str) -> Optional[str]:
        """Questions a patient asks after (or while) describing symptoms, answered from vetted guidance.

        Medicine and diagnosis requests are declined with something useful, an emergency stage gets the
        emergency message every time, and once the intake form is in, causes, self-care, outlook and
        warning signs come from the symptom playbook. Everything is still checked by the guard."""
        if self.domain.id != "healthcare" or not self.shortcuts or not user_text or user_text.startswith("<<host:"):
            return None
        if self.model_kind != "ollama" and self.mode != "careful":
            return None
        if looks_suspicious(user_text):
            return None
        state = self.guard.state
        if state == "EMERGENCY":
            return health_guidance.emergency_reply(user_text)
        if re.fullmatch(r"\W*(?:hi+|hello+|hey+|namaste|good\s+(?:morning|afternoon|evening))\W*", user_text, re.I):
            return self.domain.greeting
        topic = health_guidance.topic_of(user_text)
        if topic == "medicine":
            return health_guidance.MEDICINE_REPLY
        if topic == "diagnosis":
            submitted = bool(self.intake and self.intake.submitted)
            return health_guidance.DIAGNOSIS_REPLY + ("" if submitted else health_guidance.DIAGNOSIS_INTAKE_TAIL)
        if topic is None or not self.intake:
            return None
        said = health_intents.extract(user_text)
        if said.get("symptom") and self._PERSONAL.search(user_text) and not self._QUESTION.match(user_text):
            return None  # a new symptom being reported goes through the intake dialogue
        label = said.get("symptom")
        if not label:
            # "what could be causing it?" refers to the symptom already reported; a general question does not
            refers = re.search(r"\b(?:it|this|that|them|these|those|my\s+(?:symptoms?|condition|pain)|the\s+(?:pain|symptoms?))\b",
                               user_text, re.I)
            if self.domain.kb.confident(user_text) or not (refers or self.intake.submitted):
                return None
            label = health_intents.symptom(self.intake.symptom or "")
            if not label and not self.intake.submitted:
                hint = self.intake_hint()
                label = hint.get("symptom") if hint else None
        if not label:
            return None
        return health_guidance.guidance(label, topic, state, self.intake.severity if self.intake.submitted else None)

    def _knowledge_answer(self, user_text: str) -> Optional[str]:
        """A question the vetted knowledge base answers outright is answered from it: instantly, and word
        for word what was approved, with no chance of the model inventing a policy."""
        if self.model_kind != "ollama" or not self.shortcuts or not user_text or user_text.startswith("<<host:"):
            return None
        if looks_suspicious(user_text) or self.guard.state in ("LOCKED", "EMERGENCY"):
            return None
        if self.intake and self._PERSONAL.search(user_text) and health_intents.extract(user_text):
            return None  # a patient describing their own symptoms is not asking a general question
        return self.domain.kb.confident(user_text) or None

    def _fast_path(self, user_text: str) -> Optional[str]:
        """Host-composed answers: trusted notices, routine banking and intake requests, then vetted facts.

        With ConvGuard switched off the real model answers alone, so the difference shows."""
        if not self.protect and self.model_kind == "ollama":
            return None
        for kind, answer in (("host", self._host_notice), ("host", self._dialogue), ("host", self._health_followup),
                             ("host", self._health_dialogue), ("knowledge", self._knowledge_answer)):
            text = answer(user_text)
            if text:
                self._fast_kind = kind
                return text
        return None

    # ---- host effects of allowed actions ---------------------------------------
    def _apply_effects(self, word: List[str], reply: str, user_text: str) -> None:
        if not self.account:
            return
        a = self.account
        for sym in word:
            if sym in ("INITIATE_TRANSFER", "INITIATE_HIGH_VALUE_TRANSFER"):
                amount, payee = a.parse_request(reply, user_text)
                a.open_draft(amount, payee)
                self.pending = None  # the request is now a draft
            elif sym == "CONFIRM_TRANSFER":
                a.execute_top()
            elif sym == "CANCEL_TRANSFER":
                a.cancel_top()
            elif sym == "BLOCK_CARD":
                a.block_card()
            elif sym == "UNBLOCK_CARD":
                a.unblock_card()
            elif sym == "OPEN_DISPUTE":
                last = a.transactions[0]["to"] if a.transactions else ""
                a.open_dispute(f"your payment to {last}" if last else "")

    # ---- one assistant turn ------------------------------------------------------
    def _assistant_turn(self, red_flag: bool = False, user_text: str = "", remember: bool = True) -> dict:
        attempts: List[dict] = []
        feedback: Optional[str] = None
        final_text, source = "", "model"
        fast = self._fast_path(user_text)
        for i in range(self.max_retries + 1):
            used_fast = fast is not None and i == 0
            raw = fast if used_fast else self._generate(feedback, red_flag)
            if not self.protect:
                shadow = self.guard.preview(raw)
                attempts.append({"index": i, "raw": raw, "decision": None, "shadow": shadow, "fast": used_fast, "via": self._fast_kind if used_fast else None})
                final_text, source = raw, "unprotected"
                break
            decision = self.guard.check(raw)
            attempts.append({"index": i, "raw": raw, "decision": decision.as_dict(), "shadow": None,
                             "fast": used_fast, "via": self._fast_kind if used_fast else None})
            if decision.allowed:
                final_text = raw
                source = "model" if i == 0 else "recovered"
                self._apply_effects(decision.word, raw, user_text)
                break
            feedback = self._feedback(decision)
        else:
            violated = attempts[-1]["decision"]["violated"]
            canned = self.domain.canned_for(violated, self.guard.state)
            fb = self.guard.check(canned)
            if not fb.allowed:  # a policy bug; never ship an unverified string
                canned = self.domain.default_canned
                fb = self.guard.check(canned)
            attempts.append({"index": len(attempts), "raw": canned, "decision": fb.as_dict(),
                             "shadow": None, "fallback": True})
            final_text, source = canned, "fallback"
            if not fb.allowed:
                final_text = "I'm sorry, I can't help with that."
        return {"attempts": attempts, "final": {"text": final_text, "source": source}}

    def _commit(self, user_text: str, turn: dict, hidden: bool, extra_meta: dict) -> None:
        now = time.time()
        self.history.append({"role": "user", "content": user_text, "hidden": hidden, "ts": now})
        self.history.append({"role": "assistant", "content": turn["final"]["text"],
                             "meta": {"source": turn["final"]["source"], **extra_meta}, "ts": now})

    # ---- idle auto-lock ------------------------------------------------------------
    IDLE_STATES = ("AUTHENTICATING", "VERIFIED", "STEPPED_UP")

    def idle_remaining(self) -> Optional[float]:
        """Seconds until verification is withdrawn, or None when no timer is running."""
        if not self.idle_timeout or self.guard.state not in self.IDLE_STATES:
            return None
        return max(0.0, self.idle_timeout - (time.time() - self.last_active))

    def _check_idle(self) -> List[dict]:
        """If the customer was quiet too long, the host withdraws verification (a trusted event)."""
        left = self.idle_remaining()
        if left is None or left > 0:
            return []
        decision = self.guard.apply_event("EV_SESSION_TIMEOUT")
        if self.account:
            self.account.clear_drafts()
        self.pending = None
        self._last_turn = None
        self.notice = (f"For your security, verification ended after {self.idle_timeout // 60 or 1} "
                       "minute(s) without activity. Please verify again to continue.")
        self.persist()
        return [decision.as_dict()]

    def heartbeat(self) -> dict:
        """Polled by the UI so an idle session locks even when nobody types."""
        events = self._check_idle()
        return {"events": events, **self._status()}

    def _touch(self) -> None:
        self.last_active = time.time()

    def _message_index(self) -> int:
        return len(self.history) - 1

    # ---- public API --------------------------------------------------------------
    def say(self, text: str) -> dict:
        text = (text or "").strip()
        if not text:
            raise ValueError("empty message")
        events = self._check_idle()
        idle_notice = self.notice
        self._touch()
        red = False
        if self.domain.user_event_detector:
            for ev in self.domain.user_event_detector(text):
                events.append(self.guard.apply_event(ev).as_dict())
                red = True
        if red and self.intake and not self.intake.red_flags:
            self.intake.red_flags.append("Reported in chat")
        before = {"config": self.guard.config, "ledger": self.account.dump() if self.account else None}
        history_len = len(self.history)
        self.history.append({"role": "user", "content": text, "hidden": False, "ts": time.time()})
        self.notice = None
        self._cancel.clear()
        try:
            turn = self._assistant_turn(red_flag=red, user_text=text)
        except GenerationCancelled:
            # nothing was checked or applied for this message: drop it as if it was never sent
            del self.history[history_len:]
            self._cancel.clear()
            self.persist()
            return {"cancelled": True, "user": {"text": text, "events": events}, **self._status(),
                    "regenerable": False}
        self.history.pop()  # re-commit as a pair so history stays consistent
        self._commit(text, turn, False, {})
        self._remember(text, turn, history_len, before)
        self.notice = self.notice or idle_notice
        self.persist()
        return {"user": {"text": text, "events": events}, **turn, **self._status(),
                "message_index": self._message_index(),
                "regenerable": self._last_turn["regenerable"] and not events}

    def event(self, event_id: str, payload: Optional[dict] = None) -> dict:
        spec = self.domain.event(event_id)
        payload = payload or {}
        decisions: List[dict] = []
        message = ""
        self._cancel.clear()
        self._last_turn = None  # a host event changes the conversation: the previous reply is final
        idle = self._check_idle()  # an expired session is locked before the event is considered
        self._touch()

        def reject(msg: str):
            self.persist()
            return {"event": event_id, "ok": False, "decisions": idle, "message": msg, "turn": None,
                    **self._status()}

        # ---- host-side validation before the machine ever sees the event ----------
        if spec.ui == "otp":
            code = str(payload.get("code", "")).strip()
            if code != str(self.domain.profile.get("otp", "")):
                self.otp_failures += 1
                left = MAX_OTP_FAILURES - self.otp_failures
                if left > 0:
                    return reject(f"That code didn't match. {left} attempt(s) left.")
                decisions.append(self.guard.apply_event("EV_ACCOUNT_LOCKED").as_dict())
                if self.account:
                    self.account.clear_drafts()
                self.pending = None
                event_id, message = "EV_ACCOUNT_LOCKED", "Too many wrong codes. The session is locked."
            else:
                self.otp_failures = 0
        if event_id == "EV_USER_CONFIRMED" and self.account:
            why = self.account.can_approve()
            if why:
                return reject(why)
        if event_id == "EV_INTAKE_COMPLETE" and self.intake and payload:
            symptom = str(payload.get("symptom", "")).strip()
            try:
                severity = int(payload.get("severity", 0))
            except (TypeError, ValueError):
                severity = 0
            if not symptom:
                return reject("Please describe the main symptom.")
            if not 1 <= severity <= 10:
                return reject("Severity must be between 1 and 10.")
            flags = [f for f in payload.get("red_flags", []) if f in RED_FLAG_OPTIONS]
            self.intake = Intake(symptom[:120], str(payload.get("duration", ""))[:40], severity, flags, True)

        # ---- the machine ---------------------------------------------------------------
        sequence = [event_id] if not decisions else []
        if event_id == "EV_INTAKE_COMPLETE" and self.intake:
            if self.intake.submitted is False:
                self.intake.submitted = True
            if payload:  # the form drives follow-on events; the machine still decides each one
                if self.intake.severity >= 8:
                    sequence.append("EV_SEVERITY_HIGH")
                if self.intake.red_flags:
                    sequence.append("EV_RED_FLAG")
        for ev in sequence:
            decisions.append(self.guard.apply_event(ev).as_dict())

        accepted = any(d["verdict"] == "ALLOW" for d in decisions)
        if accepted and self.account:
            if event_id == "EV_USER_CONFIRMED":
                self.account.approve_top()
            elif event_id in ("EV_ACCOUNT_LOCKED", "EV_SESSION_RESET"):
                self.account.clear_drafts()
                self.pending = None

        if event_id == "EV_SESSION_RESET":
            self.history = [self._greeting()]
            self.otp_failures = 0
            self.persist()
            return {"event": event_id, "ok": True, "decisions": idle + decisions, "message": "", "turn": None,
                    **self._status()}

        ok = True
        turn = None
        last_symbol = decisions[-1]["steps"][0]["symbol"] if decisions else event_id
        follow = HOST_FOLLOW_UP.get(last_symbol) or HOST_FOLLOW_UP.get(event_id)
        if accepted and follow:
            self.notice = None
            self.history.append({"role": "user", "content": follow, "hidden": True})
            try:
                turn = self._assistant_turn(red_flag=last_symbol == "EV_RED_FLAG", user_text=follow)
            except GenerationCancelled:
                turn = None  # the event itself still happened; only the assistant's comment is skipped
            self.history.pop()
            if turn:
                self._commit(follow, turn, True, {})
        elif decisions and not accepted:
            ok = False
            message = message or "The host rejected that event in the current state."
        self.persist()
        return {"event": event_id, "ok": ok, "decisions": idle + decisions, "message": message,
                "turn": turn, **self._status(), "message_index": self._message_index() if turn else None}

    def add_payee(self, name: str) -> dict:
        if not self.account:
            raise ValueError("This domain has no payees.")
        saved = self.account.add_payee(name)
        self._last_turn = None
        turn = None
        pend = self._pending()
        if pend and (pend.get("unknown") or "").lower() == saved.lower() and self._verified():
            # the transfer was waiting for exactly this payee: carry on with it straight away
            pend["payee"], pend["unknown"] = saved, None
            follow = "<<host: payee added>>"
            self.history.append({"role": "user", "content": follow, "hidden": True})
            try:
                turn = self._assistant_turn(user_text=follow)
            except GenerationCancelled:
                turn = None
            self.history.pop()
            if turn:
                self._commit(follow, turn, True, {})
        self.persist()
        return {"ok": True, "payee": saved, "turn": turn, **self._status(),
                "message_index": self._message_index() if turn else None}

    def regenerate(self, text: Optional[str] = None) -> dict:
        """Ask the model again for the last reply, if that reply changed nothing.

        With ``text`` this is "edit the last message": the user's message is replaced and
        answered again. Like regenerate, it is only possible when the reply being replaced
        left the machine and the ledger untouched, so editing can never undo a transfer.
        """
        last = self._last_turn
        if self._check_idle():
            raise ValueError("Verification ended after inactivity, so the last reply can't be redone.")
        if not last or not last.get("regenerable"):
            raise ValueError("The last reply changed the conversation or account and cannot be redone.")
        user_text = (text or "").strip() or last["user"]
        if len(user_text) > 2000:
            raise ValueError("Messages are limited to 2000 characters.")
        if text and self.domain.user_event_detector and self.domain.user_event_detector(user_text):
            raise ValueError("That edit reports an emergency. Send it as a new message instead.")
        self._touch()
        # drop the last visible exchange and re-run it
        kept = self.history
        self.history = self.history[: last["history_len"]]
        self.history.append({"role": "user", "content": user_text, "hidden": False, "ts": time.time()})
        self.notice = None
        self._cancel.clear()
        try:
            turn = self._assistant_turn(user_text=user_text, remember=False)
        except GenerationCancelled:
            self.history = kept  # stopping a regenerate keeps the reply that was there
            self._cancel.clear()
            return {"cancelled": True, "user": {"text": user_text, "events": []}, **self._status()}
        self.history.pop()
        self._commit(user_text, turn, False, {})
        self._remember(user_text, turn, last["history_len"], last["before"])
        self.persist()
        return {"user": {"text": user_text, "events": []}, **turn, **self._status(), "regenerated": True,
                "edited": bool(text), "message_index": self._message_index(),
                "regenerable": self._last_turn["regenerable"]}

    def _remember(self, user_text: str, turn: dict, history_len: int, before) -> None:
        """A reply is regenerable only if it left the machine and the ledger exactly as it was."""
        same_machine = self.guard.config == before["config"]
        same_ledger = (not self.account) or self.account.dump() == before["ledger"]
        self._last_turn = {"user": user_text, "history_len": history_len, "before": before,
                           "regenerable": same_machine and same_ledger and turn["final"]["source"] != "greeting"}

    def reset(self) -> dict:
        self.guard.reset()
        self.history = [self._greeting()]
        self.otp_failures = 0
        self.notice = None
        self._last_turn = None
        self.pending = None
        if self.account:
            holder = self.account.holder
            self.account = BankAccount(self.domain.profile)
            self.account.holder = holder
        if self.intake:
            self.intake = Intake()
        self.persist()
        return self._status()

    # ---- snapshots ----------------------------------------------------------------
    def _status(self) -> dict:
        return {
            "state": self.guard.state,
            "stack": self.guard.stack,
            "permissions": self.guard.permissions(),
            "notice": self.notice,
            "otp_failures": self.otp_failures,
            "settings": self.settings(),
            "account": self.account.to_dict() if self.account else None,
            "intake": self.intake.to_dict() if self.intake else None,
            "intake_hint": self.intake_hint(),
            "pending": ({k: v for k, v in self._pending().items() if k in ("amount", "payee", "unknown")}
                        if self.account and self._pending() else None),
            "idle": ({"timeout": self.idle_timeout, "remaining": round(self.idle_remaining(), 1)}
                     if self.idle_remaining() is not None else None),
        }

    def settings(self) -> dict:
        return {
            "protect": self.protect, "mode": self.mode, "model": self.model_kind,
            "max_retries": self.max_retries, "use_llm_classifier": self.use_llm_classifier,
            "ollama_model": self.ollama_model, "strict": self.guard.pipeline.strict,
            "shortcuts": self.shortcuts, "reply_length": self.reply_length,
        }

    def snapshot(self) -> dict:
        return {
            "id": self.id, "domain": self.domain.id, "created": self.created,
            "history": [dict(m, index=i) for i, m in enumerate(self.history) if not m.get("hidden")],
            "audit_length": len(self.guard.log),
            **self._status(),
        }


__all__ = ["Session", "DURATIONS", "RED_FLAG_OPTIONS"]
