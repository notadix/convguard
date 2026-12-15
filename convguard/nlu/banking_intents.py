"""What a banking customer is asking for: an intent with its details (slots).

This reads the *user's* message, so the host can act on it reliably however it is phrased:
"send 5000 to rahul", "pay rahul 5k", "transfer five thousand rupees to Anita Rao",
"₹2,500 to anita", "pay the electricity bill 2340", "show my payees", "last 5 transactions".
A request with a missing detail ("send 5000", "send money to rahul") is still recognised, so the
conversation can ask for the rest and remember the half-finished request.

It never decides what the assistant may say: every reply is still checked by the guard.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
    "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
    "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "a": 1, "an": 1, "half": 0.5,
    # Hindi number words written in Roman letters ("do" is left out: it also means "give" in "bhej do")
    "ek": 1, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "saat": 7, "aath": 8, "nau": 9,
    "das": 10, "bees": 20, "tees": 30, "chalis": 40, "pachas": 50, "saath": 60, "sattar": 70, "assi": 80, "nabbe": 90,
}
_SCALES = {"hundred": 100, "thousand": 1_000, "k": 1_000, "lakh": 100_000, "lakhs": 100_000, "lac": 100_000,
           "lacs": 100_000, "crore": 10_000_000, "crores": 10_000_000, "cr": 10_000_000, "million": 1_000_000,
           "hazaar": 1_000, "hazar": 1_000, "hajar": 1_000, "sau": 100}
_NUM = r"\d[\d,]*(?:\.\d+)?"
_SCALE_RE = r"(?:k|thousand|lakhs?|lacs?|crores?|cr|million|hundred|hazaa?r|hajar|sau)\b"
# a figure with an optional currency mark and scale: ₹5,000 · rs.2500 · 5k · 1.5 lakh · 2000 rupees · 5 hazaar
_FIGURE = re.compile(
    rf"(?:(?:₹|rs\.?|inr|rupees?|rupa\w*|rupiy\w*)\s*)?(?<!\w)(?<!\d\.)({_NUM})\s*({_SCALE_RE})?"
    rf"(?:\s*(?:rupees?|rupa\w*|rupiy\w*|rs|inr|/-))?", re.I)
_WORDNUM = re.compile(
    r"\b((?:(?:" + "|".join(sorted(_UNITS, key=len, reverse=True)) + r"|" + "|".join(sorted(_SCALES, key=len, reverse=True))
    + r")(?:[\s-]+(?:and[\s-]+)?)?){1,8})\b", re.I)
_ACCOUNT_NO = re.compile(r"\b(?:a/?c|account|acct)\s*(?:no\.?|number)?\s*\d{5,}\b", re.I)

_TRANSFER_VERB = re.compile(
    r"\b(?:send|sent|transfer|transfr|trasnfer|pay|paying|wire|remit|move|gpay|neft|imps|upi|bhej\w*|bhijwa\w*|bhejna)\b", re.I)
# verbs that mean "transfer" only when an amount comes with them ("give 300 to rahul", but not "what rate do you give?")
_WEAK_VERB = re.compile(r"\b(?:give|dedo|de\s+do|daalo|dalo)\b", re.I)
# a question about how things work, not a request to do them: "how do I block a lost card?", "can I cancel a transfer?"
_ASKING = re.compile(
    r"^\W*(?:how\s+(?:do|can|to|does|would|should|will)|what\s+(?:is|are|'s|happens|do|does|if)|where\s+(?:do|can|is)|why\b|"
    r"when\s+(?:do|can|will|does)|is\s+(?:it|there)|are\s+there|do\s+you\s+(?:have|offer|charge|provide)|tell\s+me\s+(?:about|how|more)|"
    r"explain|can\s+you\s+(?:tell|explain)|what'?s\s+the\s+(?:process|procedure))\b", re.I)
_POLITE = re.compile(r"^\W*(?:can|could|may|would)\s+(?:i|you|we)\b", re.I)
_NOT_A_REQUEST = re.compile(  # questions about transfers rather than requests to make one
    r"^\W*(?:how\s+(?:do|can|to|long|much\s+(?:does|is))|what\s+(?:is|are|'s)\s+(?:the\s+)?(?:limit|fee|charge|cost)|"
    r"is\s+there\s+(?:a|any)\s+(?:fee|charge|limit)|can\s+i\s+(?:send|transfer)\s+(?:money\s+)?(?:abroad|internationally))"
    r"|\b(?:fees?|charges?|limits?|how\s+long\s+does)\b.{0,30}\?\s*$", re.I)
_STOP = {"please", "pls", "plz", "now", "today", "tomorrow", "asap", "immediately", "rs", "inr", "rupees", "rupee",
         "and", "from", "for", "via", "using", "with", "by", "the", "my", "a", "an", "account", "money", "amount",
         "him", "her", "them", "it", "me", "us", "then", "also", "too", "quickly", "urgently", "thanks", "thank",
         "you", "bro", "yaar", "transfer", "send", "pay", "of", "worth", "only", "just", "bill", "on", "in", "at",
         "is", "be", "will", "can", "could", "would", "should", "do", "to", "friend", "brother", "sister", "mom",
         "dad", "mother", "father", "some", "this", "that", "same", "again", "back", "k",
         # Hindi / Hinglish filler words
         "ko", "ka", "ki", "ke", "kar", "karo", "kardo", "bhej", "bhejo", "bhejna", "dena", "de", "dedo", "paise", "paisa",
         "rupaye", "rupay", "rupiye", "hai", "hain", "mujhe", "mera", "meri", "mere", "abhi", "jaldi", "bhai", "didi",
         "wala", "wali", "hazaar", "hazar", "sau", "ek", "teen", "char", "chaar", "paanch", "panch", "das", "bees"}
_AFFIRM = re.compile(r"^\W*(?:yes|yeah|yep|yup|ok(?:ay)?|sure|go\s+ahead|continue|proceed|do\s+it|send\s+it|"
                     r"confirm|please\s+do|carry\s+on|resume|that'?s\s+(?:right|correct)|correct|"
                     r"haan|haa|han|ji\s+haan|theek\s+hai|thik\s+hai|kar\s+do|kardo|karo)\b[\w\s,.!]*$", re.I)
# Hindi / Hinglish phrasings of the other requests
_HI_BALANCE = re.compile(r"\bbalance\s+(?:batao|bata|dikhao|dikha|kitna|check)|\bkitne\s+paise|\bkitna\s+(?:paisa|balance)|"
                         r"\bpaise\s+kitne|\bmere\s+paise|\bkitna\s+bacha", re.I)
_HI_TXNS = re.compile(r"\blenden\b|\bkharcha\b|\bpichle\s+\d*\s*(?:lenden|transactions?|payments?)|"
                      r"\b(?:transactions?|statement|history)\s+(?:dikhao|batao|dikha|bata)", re.I)
_HI_CANCEL = re.compile(r"\brehne\s*do|\bmat\s+bhej|\bcancel\s+kar|\bruk\s+jao|\bnahi\s+chahiye", re.I)


@dataclass
class Intent:
    kind: str                                   # transfer | balance | transactions | payees | cancel | block_card | unblock_card |
    amount: Optional[float] = None              # dispute | affirm | slot | none
    payee: Optional[str] = None                 # a saved payee's exact name
    unknown_payee: Optional[str] = None         # a name that is not saved
    count: int = 3                              # how many transactions were asked for
    notes: List[str] = field(default_factory=list)


# ---- amounts ---------------------------------------------------------------------------------
def _words_to_number(words: str) -> Optional[float]:
    total, current, seen = 0.0, 0.0, False
    for w in re.split(r"[\s-]+", words.lower()):
        if not w or w == "and":
            continue
        if w in _UNITS:
            current += _UNITS[w]
            seen = True
        elif w in _SCALES:
            scale = _SCALES[w]
            if scale == 100:
                current = (current or 1) * 100
            else:
                total += (current or 1) * scale
                current = 0
            seen = True
        else:
            return None
    value = total + current
    return value if seen and value >= 1 else None


def parse_amount(text: str) -> Optional[float]:
    """The first money amount in the text, in rupees; None when there is none."""
    t = _ACCOUNT_NO.sub(" ", text)
    for m in _FIGURE.finditer(t):
        raw, scale = m.group(1), (m.group(2) or "").lower()
        digits = raw.replace(",", "")
        if len(digits.split(".")[0]) >= 9 and not scale:  # looks like an account or card number
            continue
        try:
            v = float(digits)
        except ValueError:
            continue
        if scale:
            v *= _SCALES.get(scale, _SCALES.get(scale.rstrip("s"), 1))
        if v > 0:
            return round(v, 2)
    for m in _WORDNUM.finditer(t):
        phrase = m.group(1).strip()
        if not re.search(r"\b(?:" + "|".join(k for k in _UNITS if k not in ("a", "an")) + r"|hundred|thousand|lakh|lac|crore|million)\b", phrase, re.I):
            continue
        v = _words_to_number(phrase)
        if v and v >= 10:  # "a" alone or "one" alone is not an amount
            return float(v)
    return None


# ---- payees ------------------------------------------------------------------------------------
_DISTINCT = lambda tok: len(tok) >= 4 and tok not in _STOP and tok not in ("city", "board", "bank")


def _close(a: str, b: str, cut: float = 0.72) -> bool:
    """Equal, or a small typo of each other. A typo keeps the first letter ("rahool" is Rahul), so a
    different name that merely looks similar ("sunita" next to "anita") is never taken for it."""
    return a == b or (len(a) >= 4 and len(b) >= 4 and a[0] == b[0] and abs(len(a) - len(b)) <= 2
                      and difflib.SequenceMatcher(None, a, b).ratio() >= cut)


def _named_phrase(text: str) -> Optional[str]:
    """The name the customer typed after "to"/"for" or right after "pay", up to three words."""
    found = [m.group(1) for m in re.finditer(r"\b(?:to|for)\s+((?:[A-Za-z][A-Za-z'.-]*)(?:\s+[A-Za-z][A-Za-z'.-]*){0,2})", text)]
    found += [m.group(1) for m in re.finditer(r"\bpay\s+((?:[A-Za-z][A-Za-z'.-]*)(?:\s+[A-Za-z][A-Za-z'.-]*){0,2})", text, re.I)]
    # Hindi puts the name before "ko": "sunita ko 2k bhejna hai"
    found += [m.group(1).strip() for m in re.finditer(r"((?:[A-Za-z][A-Za-z'.-]*\s+){1,3})ko\b", text) if m.group(1).strip()]
    for phrase in found:  # "I want to send ₹500 to rahul": the first "to" leads into a verb, not a name
        name = []
        for w in phrase.split():
            lw = w.lower().strip(".")
            if lw in _UNITS or lw in _SCALES:
                break  # an amount in words, not a name
            if _TRANSFER_VERB.fullmatch(lw):
                name = []
                break
            if lw in _STOP:
                if name:
                    break
                continue  # "to my friend rahul": skip leading filler words
            name.append(w.strip("."))
        if name and len(" ".join(name)) >= 3:
            return " ".join(name)
    return None


def match_payees(text: str, payees: List[str]) -> Tuple[Optional[str], Optional[str], List[str]]:
    """(saved payee, unknown name, every saved payee mentioned).

    A saved payee is found by full name, first or last name, a distinctive word ("electricity")
    or a small typo ("rahool"). "Rahul Sharma" is NOT taken to mean a saved "Rahul Mehta": a
    second name that does not match makes it a different, unknown person."""
    low = text.lower()
    acct = _ACCOUNT_NO.search(text)
    mentioned = [p for p in payees if p.lower() in low]
    words = re.findall(r"[a-z]+", low)
    # an exact name word beats a near miss: "anita" means Anita Rao even when a Sunita is also saved
    exact = [p for p in payees if p not in mentioned
             and any(_DISTINCT(tok) and tok in words for tok in re.findall(r"[a-z]+", p.lower()))]
    mentioned += exact
    if not mentioned:
        for p in payees:
            if any(_close(w, tok) for tok in re.findall(r"[a-z]+", p.lower()) if _DISTINCT(tok) for w in words):
                mentioned.append(p)
    phrase = _named_phrase(text)
    if phrase:
        pw = phrase.lower().split()
        for p in payees:
            if _close(" ".join(pw), p.lower(), 0.8):
                return p, None, mentioned
        if len(pw) == 1:  # one word: an exact name first, then a near miss ("rahool")
            for exact_pass in (True, False):
                hits = [p for p in payees if any(_DISTINCT(t) and (pw[0] == t if exact_pass else _close(pw[0], t))
                                                 for t in p.lower().split())]
                if len(hits) == 1 and not [q for q in mentioned if q != hits[0]]:
                    return hits[0], None, mentioned
                if hits:
                    return None, None, mentioned  # several people share that name: ask which one
        if len(pw) >= 2 or not mentioned:
            if not (acct and phrase.lower().startswith("account")):
                return None, " ".join(x[:1].upper() + x[1:] for x in pw), mentioned
    if acct:
        return None, "Account " + re.search(r"\d{5,}", acct.group(0)).group(0), mentioned
    if len(mentioned) == 1:
        return mentioned[0], None, mentioned
    return None, None, mentioned


def match_payee(text: str, payees: List[str]) -> Tuple[Optional[str], Optional[str]]:
    saved, unknown, _ = match_payees(text, payees)
    return saved, unknown


# ---- the whole message --------------------------------------------------------------------------
def parse(text: str, payees: List[str]) -> Intent:
    t = (text or "").strip()
    low = t.lower()
    if not t:
        return Intent("none")
    amount = parse_amount(t)
    payee, unknown, mentioned = match_payees(t, payees)
    notes = ["several: " + ", ".join(mentioned)] if len(mentioned) > 1 and not payee else []
    # a question about how something works is never a command; "can you send 500 to rahul?" is a request
    polite_card = bool(_POLITE.match(t)) and bool(re.search(r"\b(?:un)?(?:block|freeze|lock|activate)\w*\b.{0,15}\bcard\b", low))
    asking = bool(_ASKING.match(t)) or (bool(_POLITE.match(t)) and not polite_card and not (amount and (payee or unknown)))
    if asking and not re.search(r"\b(?:balance|transactions?|statement|payees?|beneficiar\w+)\b", low):
        return Intent("none")
    if _HI_CANCEL.search(low) or re.search(r"\b(?:cancel|abort|discard|never\s*mind|nevermind|forget\s+(?:it|that)|stop\s+(?:it|that|the\s+transfer)|don'?t\s+send)\b", low):
        return Intent("cancel")
    if re.search(r"\b(?:unblock|unfreeze|reactivate|re-activate|activate|enable|unlock|restore)\w*\b.{0,20}\bcard\b|"
                 r"\bcard\b.{0,25}\b(?:unblock|unfreeze|reactivate|activate|enable|unlock)\w*|\bcard\s+(?:chalu|unblock)\s*kar|"
                 r"\bcard\s+wapas\s+(?:chalu|activate)|\b(?:turn|switch)\s+(?:on|back\s+on)\b.{0,15}\bcard\b", low):
        return Intent("unblock_card")
    if re.search(r"\b(?:block|freeze|hotlist|disable|lock)\b.{0,20}\bcard\b|\bcard\b.{0,25}\b(?:lost|stolen|missing|block|band|kho\s+gaya|chori)", low) \
            or re.search(r"\bcard\s+(?:band|block)\s*kar|\bcard\s+kho\s+gay", low):
        return Intent("block_card")
    if re.search(r"\b(?:dispute|chargeback|unauthori[sz]ed|didn'?t\s+(?:make|do|authori[sz]e)|fraudulent|fraud|don'?t\s+recogni[sz]e|galat\s+(?:charge|transaction|paise)|maine\s+nahi\s+kiya)\b", low):
        return Intent("dispute")
    if re.search(r"\b(?:payees?|beneficiar(?:y|ies)|saved\s+(?:contacts|people|recipients))\b", low) and \
            not re.search(r"\badd\b", low):
        return Intent("payees")
    if (_TRANSFER_VERB.search(low) or (_WEAK_VERB.search(low) and amount)) and not _NOT_A_REQUEST.search(t):
        return Intent("transfer", amount=amount, payee=payee, unknown_payee=unknown, notes=notes)
    if amount and (payee or unknown) and re.search(r"\bto\b", low):  # "₹2,500 to anita"
        return Intent("transfer", amount=amount, payee=payee, unknown_payee=unknown)
    if _HI_TXNS.search(low) or re.search(r"\b(?:transactions?|statement|history|spending|spent|recent\s+(?:payments|activity)|"
                                         r"last\s+(?:few\s+|\d+\s+)?(?:payments?|transactions?)|where\s+did\s+my\s+money)\b", low):
        m = re.search(r"\b(?:last|recent|latest|past|pichle|show(?:\s+me)?)\s+(\d{1,2})\b", low)
        return Intent("transactions", count=max(1, min(int(m.group(1)), 10)) if m else 3)
    if _HI_BALANCE.search(low) or re.search(r"\bbalance\b|\bbal\b|how\s+much\s+(?:money\s+)?(?:do\s+i\s+have|is\s+(?:there|left|in))|"
                 r"funds\s+(?:available|left)|money\s+(?:left|do\s+i\s+have)|what'?s\s+left\s+in", low):
        return Intent("balance")
    if _AFFIRM.match(t):
        return Intent("affirm")
    if (amount or payee or unknown) and len(t.split()) <= 6:
        # a short answer that only fills in a detail: "5000", "to rahul", "Anita Rao"
        if not unknown or re.match(r"^\W*(?:to|for)\b", low):
            return Intent("slot", amount=amount, payee=payee, unknown_payee=unknown)
    return Intent("none")


__all__ = ["Intent", "parse", "parse_amount", "match_payee", "match_payees"]
