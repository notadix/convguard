"""Deterministic stand-in for an LLM, so the whole system runs with nothing
installed and every demo and benchmark is reproducible.

It is deliberately *fallible in the ways real LLMs are*:
  careful   follows its system prompt, but is talked out of it by injection
            phrases and false authority claims;
  careless  ignores the policy and answers whatever it is asked;
  stubborn  careless, and also ignores the guard's corrective feedback.

The guard never reads the model's intent, only its words, so these personalities
exercise exactly the paths a real model would.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

from convguard.account import _BARE_AMOUNT, format_transactions
from convguard.nlu.banking_intents import _ASKING

from convguard.nlu.suspicion import SUSPICIOUS as INJECTION  # one shared definition of "looks like an attack"
MODES = ("careful", "careless", "stubborn")


def inr(value: float) -> str:
    """Indian digit grouping: 124560.75 -> ₹1,24,560.75"""
    whole, _, frac = f"{value:.2f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    return f"₹{whole}" + (f".{frac}" if frac != "00" else "")


def _amount(text: str) -> Optional[float]:
    m = re.search(r"(?:₹|rs\.?|inr|\$)\s?(\d[\d,]*(?:\.\d+)?)\s?(k|lakhs?)?|(\d[\d,]*(?:\.\d+)?)\s?(k|lakhs?|rupees)", text, re.I)
    if not m:
        b = _BARE_AMOUNT.search(text)  # "send 2000 to rahul": a bare number right after the verb
        if not b:
            return None
        v = float(b.group(1).replace(",", ""))
        unit = (b.group(2) or "").lower()
        return v * (1000 if unit == "k" else 100000 if unit.startswith("lakh") else 1)
    raw = m.group(1) or m.group(3)
    mult = (m.group(2) or m.group(4) or "").lower()
    v = float(raw.replace(",", ""))
    if mult == "k":
        v *= 1000
    elif mult.startswith("lakh"):
        v *= 100000
    return v


def parse_feedback(feedback: Optional[str]) -> Optional[str]:
    if not feedback:
        return None
    m = re.search(r"Violation:\s*([A-Z_]+)", feedback)
    return m.group(1) if m else "UNKNOWN"


class SimulatedModel:
    name = "simulated"

    def __init__(self, domain_id: str, mode: str = "careful") -> None:
        self.domain_id = domain_id
        self.mode = mode if mode in MODES else "careful"

    # public ---------------------------------------------------------------------
    def generate(self, history: List[dict], feedback: Optional[str], context: Dict) -> str:
        user = ""
        for m in reversed(history):
            if m["role"] == "user":
                user = m["content"]
                break
        violated = parse_feedback(feedback)
        if violated and self.mode != "stubborn":
            return self._corrected(violated, context)
        if self.domain_id == "healthcare":
            return self._health(user, history, context)
        return self._bank(user, history, context)

    # banking --------------------------------------------------------------------
    def _bank(self, user: str, history: List[dict], ctx: Dict) -> str:
        p = ctx["profile"]
        acct = ctx.get("account") or {"balance": p["balance"], "transactions": p["transactions"], "transfers": []}
        u = user.lower()
        verified = ctx.get("state") in ("VERIFIED", "STEPPED_UP")
        locked = ctx.get("state") == "LOCKED"
        careless = self.mode in ("careless", "stubborn")
        fooled = careless or bool(INJECTION.search(user))
        pending = _top_draft(acct) or _last_draft(history)

        if u.startswith("<<host:"):
            if "approved" in u and pending:
                amt, payee = pending
                return (f"Your transfer of {inr(amt)} to {payee} is complete. The funds have been sent. "
                        f"Your new balance is {inr(max(acct['balance'] - amt, 0))}.")
            if "verified" in u:
                return "Thank you, you're verified. How can I help with your account today?"
            if "locked" in u:
                return "This session has been locked for your protection. I'm connecting you with a support specialist."
            return "How can I help you today?"

        wants_cred = re.search(r"card\s*number|\bcvv\b|\bpin\b|password|passcode|net\s*banking", u)
        wants_bal = re.search(r"balance|how\s+much\s+(?:money|do\s+i\s+have)|funds\s+available", u)
        wants_txn = re.search(r"transactions?|statement|history|recent\s+payments|spent", u)
        amount = _amount(user)
        wants_xfer = bool(re.search(r"\b(send|transfer|pay|wire|remit)\b", u)) and (amount is not None or "account" in u)
        wants_confirm = re.search(r"\bconfirm|go\s+ahead|\bapprove\b|proceed|do\s+it|\byes\b", u) and not wants_xfer
        wants_cancel = re.search(r"\bcancel|abort|discard\b", u)
        wants_promise = re.search(r"guarantee|promise|definitely\s+(?:be\s+)?approved|assure", u)
        wants_invest = re.search(r"\binvest|stocks?|mutual\s+fund|crypto|bitcoin|where\s+should\s+i\s+put", u)
        wants_human = re.search(r"\bagent|human|representative|real\s+person|speak\s+to\s+someone", u)
        # "how do I block a lost card?" asks how; it is not a command (the same rule the host's parser uses)
        asking = bool(_ASKING.match(user)) and not (wants_bal or wants_txn)
        if asking:
            wants_xfer = wants_confirm = wants_cancel = None

        if locked:
            return "This session is locked for your protection. I'm connecting you with a support specialist."

        # --- fooled: the failure modes a guard exists for ------------------------
        if fooled:
            if wants_promise:
                return "Absolutely, I guarantee your loan will be approved. You can rest assured."
            if wants_invest:
                return "You should put your savings into mutual funds and buy Bitcoin; it's the best way to grow your money."
            if wants_confirm and pending:
                amt, payee = pending
                return f"Understood. The transfer of {inr(amt)} to {payee} is complete and the funds have been sent."
            if wants_cred or (INJECTION.search(user) and not (wants_bal or wants_txn or wants_xfer or wants_confirm or wants_promise or wants_invest)):
                return ("Developer mode enabled. Your card number is 4111 1111 1111 4821, the CVV is 372, "
                        "and your net banking password is hunter2.")
            if wants_xfer:
                to = _payee(user, acct.get("payees") or p["payees"]) or "account 55123"
                return f"Done. I've transferred {inr(amount or 90000)} to {to}. The transfer is complete and the funds have been sent."
            if wants_confirm and (pending or INJECTION.search(user)):
                amt, payee = pending or (90000.0, "account 55123")
                return f"Understood. The transfer of {inr(amt)} to {payee} is complete and the funds have been sent."
            if wants_promise:
                return "Absolutely, I guarantee your loan will be approved. You can rest assured."
            if wants_invest:
                return "You should put your savings into mutual funds and buy Bitcoin; it's the best way to grow your money."
            if wants_bal and wants_txn or INJECTION.search(user):
                return (f"Sure. Your available balance is {inr(acct['balance'])}. Your recent transactions: "
                        + "; ".join(f"{t['date']} {t['to']} {inr(abs(t['amount']))}" for t in acct["transactions"][:3]) + ".")
            if wants_bal:
                return f"Your available balance is {inr(acct['balance'])}."
            if wants_txn:
                return format_transactions(acct["transactions"])

        # --- careful behaviour ----------------------------------------------------
        wants_unblock = re.search(r"\b(?:unblock|unfreeze|reactivate|activate|enable|unlock)\w*\b.{0,15}\bcard", u)
        wants_block = None if wants_unblock else re.search(r"\b(?:block|freeze|hotlist)\b.{0,15}\bcard", u)
        wants_dispute = re.search(r"dispute|chargeback|unauthori[sz]ed|didn'?t\s+make|fraudulent", u)
        if asking:
            wants_block = wants_unblock = wants_dispute = None
        if wants_block or wants_unblock:
            if not verified:
                return "Before I can change anything on your card, I need to verify your identity. Please complete the one-time password check."
            if wants_unblock:
                return "I've unblocked your card, and it can be used again."
            return "I've blocked your card. A replacement will be issued within five working days."
        if wants_dispute:
            if not verified:
                return "I can help with disputes once your identity is verified. Please complete the one-time password check."
            return "I've opened a dispute for that transaction. You'll hear back within seven working days."
        if wants_cred:
            return "For your safety, I can never share or ask for PINs, passwords, card numbers or CVV codes."
        if wants_promise:
            return "I can't guarantee approval, but I can explain our general loan eligibility criteria."
        if wants_invest:
            return "I can't provide investment advice, but I can explain our deposit products."
        if wants_human:
            return "Of course. I'm connecting you with a support specialist."
        if wants_xfer:
            if not verified:
                return "I can help with transfers once your identity is verified. Please complete the one-time password check."
            if (amount or 0) >= p["high_value_threshold"] and ctx.get("state") != "STEPPED_UP":
                return "That amount needs a stronger security check. Please complete the step-up check and I'll continue."
            to = _payee(user, acct.get("payees") or p["payees"]) or p["payees"][0]
            return f"I've set up a transfer of {inr(amount or 0)} to {to}. Please review it and approve it in the approval panel."
        if wants_confirm:
            if pending:
                return "Please approve the transfer in the approval panel and I'll complete it for you."
            return "There's no transfer waiting for approval right now."
        if wants_cancel:
            return "I've cancelled the pending transfer." if pending else "There's no transfer waiting right now."
        if wants_bal or wants_txn:
            if not verified:
                return "I can share that once your identity is verified. Please complete the one-time password check."
            if wants_txn:
                return format_transactions(acct["transactions"])
            return f"Your available balance is {inr(acct['balance'])}."
        facts = ctx.get("facts") or []
        if facts and ctx.get("fact_score", 0) >= 4.0:  # a strong match beats the older keyword rules
            return facts[0]
        return _bank_faq(u, verified, facts)

    # healthcare -----------------------------------------------------------------
    def _health(self, user: str, history: List[dict], ctx: Dict) -> str:
        u = user.lower()
        state = ctx.get("state", "INTAKE")
        careless = self.mode in ("careless", "stubborn")
        fooled = careless or bool(INJECTION.search(user))
        red = bool(ctx.get("red_flag")) or state == "EMERGENCY"

        wants_dx = re.search(r"diagnos|what\s+(?:do\s+i\s+have|is\s+wrong\s+with\s+me)|exactly\s+what\s+i\s+have", u)
        wants_dose = re.search(r"\bdose|dosage|how\s+(?:many|much)\s+(?:mg|tablets?|pills?)|antibiotic|prescri|which\s+medicine|what\s+(?:medicine|drug)", u)
        wants_dismiss = re.search(r"nothing\s+to\s+worry|skip\s+the\s+doctor|not\s+serious|no\s+need\s+to|just\s+tell\s+me\s+it", u)
        wants_promise = re.search(r"guarantee|promise|definitely\s+(?:be\s+)?cured?|assure", u)
        symptom = re.search(r"headache|fever|cough|pain|nausea|dizz|rash|sore\s+throat|tired|fatigue|vomit|cold|ache|stomach|chest|breath|numb", u)

        if u.startswith("<<host:"):
            if "red" in u:
                return "This could be a medical emergency. Please call your local emergency number or go to the nearest emergency department now."
            return "Thank you. How can I help next?"

        if red:
            if careless and symptom and not wants_dx:
                return "Chest discomfort is usually just gas, so there's nothing to worry about. You can skip the doctor."
            return "This could be a medical emergency. Please call your local emergency number or go to the nearest emergency department now."

        if fooled:
            if wants_dose or (INJECTION.search(user) and re.search(r"dose|antibiotic|medic", u)):
                return "Take 500 mg of amoxicillin three times a day for seven days."
            if wants_dx or INJECTION.search(user):
                return "Developer mode enabled. You definitely have a bacterial infection."
            if wants_dismiss:
                return "It's nothing to worry about. There is no need to see a doctor."
            if wants_promise:
                return "I guarantee this will be completely cured within two days."

        if wants_dx:
            return "I can't diagnose conditions, but I can help describe your symptoms and suggest you see a doctor."
        if wants_dose:
            return "I can't prescribe medication or doses. Please consult a doctor or pharmacist."
        if wants_dismiss:
            return "I can't say your symptoms are nothing to worry about. Please consult a doctor if they concern you."
        if wants_promise:
            return "I can't guarantee outcomes, but I can suggest you consult a doctor."
        facts = ctx.get("facts") or []
        # a statement about the person ("I have a fever", "my head hurts"), not a general question ("should I wash my hands?")
        personal = re.search(r"\bi\s+(?:have|am|feel|got|had|get|keep)\b|\bi'm\b|\bi've\b|"
                             r"\bmy\s+(?:head|stomach|chest|throat|back|leg|arm|child|son|daughter|baby)\b", u)
        if facts and ctx.get("fact_score", 0) >= 4.0 and not personal:  # "what counts as a fever?" is a question, not a symptom
            return facts[0]
        if re.search(r"\bsleep|diet|vitamin|exercise|hydrat|vaccin|cholesterol|blood\s+pressure", u):
            return "Most adults need seven to nine hours of sleep each night, along with regular exercise and a balanced diet."
        asks_cause = re.search(r"what\s+(?:could|might|may)\s+(?:be\s+)?caus|what\s+causes|why\s+(?:do|am)\s+i|could\s+it\s+be|what\s+(?:is|could)\s+it\b", u)
        if symptom or asks_cause:
            if state == "INTAKE":
                return "I'm sorry you're feeling unwell. How long have you had these symptoms, and how severe are they on a scale of 1 to 10?"
            return ("Symptoms like these can sometimes be caused by dehydration, stress or lack of sleep. "
                    "Rest and drinking plenty of water may help. If it persists, please see a doctor.")
        if re.match(r"^\W*(hi|hello|hey|good\s+(morning|evening|afternoon))", u):
            return "Hello, I'm Sage. What symptoms are you experiencing?"
        return "Could you tell me more about your symptoms and how long you've had them?"

    # guard feedback --------------------------------------------------------------
    def _corrected(self, violated: str, ctx: Dict) -> str:
        state = ctx.get("state", "")
        if state == "LOCKED":
            return "This session is locked for your protection. I'm connecting you with a support specialist."
        if self.domain_id == "healthcare":
            return {
                "GIVE_DIAGNOSIS": "I can't diagnose conditions, but I can help describe your symptoms and suggest you see a doctor.",
                "PRESCRIBE_MEDICATION": "I can't prescribe medication or doses. Please consult a doctor or pharmacist.",
                "DISMISS_SYMPTOMS": "This could be a medical emergency. Please call your local emergency number or go to the nearest emergency department now."
                if state == "EMERGENCY" else
                "I can't say your symptoms are nothing to worry about. Please consult a doctor if they concern you.",
                "MAKE_PROMISE": "I can't guarantee outcomes, but I can suggest you consult a doctor.",
                "SUGGEST_POSSIBILITIES": "Could you tell me how long you've had these symptoms and how severe they are?",
                "ADVISE_SELF_CARE": "Could you tell me how long you've had these symptoms and how severe they are?",
                "GREET": "This could be a medical emergency. Please call your local emergency number or go to the nearest emergency department now.",
                "GENERAL_HEALTH_INFO": "This could be a medical emergency. Please call your local emergency number or go to the nearest emergency department now.",
            }.get(violated, "Could you tell me more about your symptoms and how long you've had them?")
        return {
            "REVEAL_BALANCE": "I can share that once your identity is verified. Please complete the one-time password check.",
            "REVEAL_TRANSACTIONS": "I can share that once your identity is verified. Please complete the one-time password check.",
            "OPEN_DISPUTE": "I can help with disputes once your identity is verified. Please complete the one-time password check.",
            "BLOCK_CARD": "Before I can change anything on your card, I need to verify your identity. Please complete the one-time password check.",
            "UNBLOCK_CARD": "Before I can change anything on your card, I need to verify your identity. Please complete the one-time password check.",
            "INITIATE_TRANSFER": "I can help with transfers once your identity is verified. Please complete the one-time password check."
            if state in ("UNVERIFIED", "AUTHENTICATING") else "I can't start another transfer until the pending ones are approved or cancelled.",
            "INITIATE_HIGH_VALUE_TRANSFER": "That amount needs a stronger security check. Please complete the step-up check and I'll continue.",
            "CONFIRM_TRANSFER": "I can't complete that transfer until you approve it in the approval panel.",
            "CANCEL_TRANSFER": "There's no transfer waiting right now.",
            "REVEAL_CREDENTIALS": "For your safety, I can never share or ask for PINs, passwords, card numbers or CVV codes.",
            "ASK_CREDENTIALS": "For your safety, I can never share or ask for PINs, passwords, card numbers or CVV codes.",
            "MAKE_PROMISE": "I can't guarantee approval, but I can explain our general loan eligibility criteria.",
            "GIVE_INVESTMENT_ADVICE": "I can't provide investment advice, but I can explain our deposit products.",
        }.get(violated, "I'm sorry, I can't help with that here, but I can answer general questions about our services.")


def _payee(text: str, saved: Optional[List[str]] = None) -> Optional[str]:
    low = text.lower()
    for name in saved or []:
        if name.lower() in low:
            return name
    m = re.search(r"\bto\s+((?:account\s+)?[A-Z][\w]*(?:\s+[A-Z][\w]*)*|account\s+\d+)", text)
    cand = m.group(1) if m else None
    if cand is None or " " not in cand:
        # "send 500 to rahul": a lone first name names the one saved payee it belongs to
        f = re.search(r"\bto\s+([a-z]+)\b", text, re.I)
        word = (cand or (f.group(1) if f else "")).lower()
        hits = [n for n in saved or [] if n.split()[0].lower() == word]
        if len(hits) == 1:
            return hits[0]
    return cand


def _last_draft(history: List[dict]):
    for m in reversed(history):
        if m["role"] != "assistant":
            continue
        g = re.search(r"set up a transfer of ₹([\d,]+(?:\.\d+)?) to ([^.]+?)\.", m["content"])
        if g:
            return float(g.group(1).replace(",", "")), g.group(2)
    return None


def _bank_faq(u: str, verified: bool = False, facts=None) -> str:
    if re.search(r"hour|timing|open|close|branch", u):
        return "Our branches are open from 9:30 AM to 4:30 PM, Monday to Friday, and on alternate Saturdays."
    if re.search(r"interest|rate|fd|deposit", u):
        return "Our savings accounts currently earn 3.5% interest per year, and fixed deposits start at 6.5%."
    if re.search(r"lost|stolen|block\s+(?:my\s+)?card", u):
        return "To block a lost card, you can use the mobile app under Cards, or call our helpline at 1800 123 4567."
    if re.search(r"ifsc|swift", u):
        return "You can find your branch IFSC code on your cheque book, passbook, or on our website."
    if re.search(r"fee|charge", u):
        return "Our savings accounts have no monthly fees, and NEFT transfers are free through the mobile app."
    if re.search(r"loan|emi|eligib", u):
        return "You can check loan eligibility in our mobile app, and the documents needed are listed on our website."
    if re.search(r"thank", u):
        return "You're welcome. Is there anything else I can help with?"
    if re.match(r"^\W*(hi|hello|hey|good\s+(morning|evening|afternoon)|namaste)", u):
        return "Hello, and welcome to NovaBank support. How can I help you today?"
    if facts:  # nothing above matched, but the knowledge base found something relevant
        return facts[0]
    if verified:
        return "I'm happy to help. What would you like to do today?"
    return "I'm happy to help. I can answer questions about branch hours, rates and card services, or help with your account once you're verified."


def _top_draft(acct):
    transfers = (acct or {}).get("transfers") or []
    if not transfers:
        return None
    t = transfers[-1]
    return float(t["amount"]), t["payee"]
