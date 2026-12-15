"""Symptom, duration and severity from what a patient writes ("I've had a bad headache for 3 days, about 6/10").

The result only *prefills* the intake form. The form is still reviewed and submitted by the patient,
the host validates it, and the host raises the urgent / emergency events itself, so nothing said in
chat can move the conversation to a calmer stage.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

DURATIONS = ["Less than a day", "1 to 3 days", "4 to 7 days", "More than a week"]

_SYMPTOMS = [
    (r"loss\s+of\s+(?:smell|taste)|can'?t\s+(?:smell|taste)|no\s+(?:sense\s+of\s+)?(?:smell|taste)", "loss of smell or taste"),
    (r"palpitations?|heart\s+(?:is\s+)?(?:racing|pounding|fluttering|skipping)|racing\s+heart", "palpitations"),
    (r"burning\s+(?:while\s+)?(?:urinat\w+|peeing|pee)\b|painful\s+urination|frequent\s+urination|\buti\b|urine\s+infection", "urinary symptoms"),
    (r"heartburn|acidity|acid\s+reflux|gas\s+trouble|indigestion", "heartburn"),
    (r"constipat\w+|hard\s+stools?", "constipation"),
    (r"\bmole\b|skin\s+(?:spot|change|lesion)", "mole or skin change"),
    (r"head\s*ache|migraine|head\s+(?:hurts|is\s+pounding)", "headache"),
    (r"fever|temperature|feverish", "fever"),
    (r"sore\s+throat|throat\s+(?:pain|hurts|is\s+sore)", "sore throat"),
    (r"cough(?:ing)?", "cough"),
    (r"cold\b|runny\s+nose|blocked\s+nose|sneez\w+|congestion", "cold"),
    (r"stomach\s*(?:ache|pain|hurts|is\s+upset|cramps?)|upset\s+stomach|tummy|abdominal\s+pain|belly\s+(?:pain|ache|hurts)", "stomach pain"),
    (r"nausea|nauseous|feel\s+sick|vomit\w*|throwing\s+up", "nausea"),
    (r"diarr?h?oea|loose\s+motions?", "diarrhoea"),
    (r"dizz\w+|light[- ]?headed|vertigo", "dizziness"),
    (r"rash|itch\w*|hives", "skin rash"),
    (r"back\s*(?:pain|ache)|(?:lower\s+)?back\s+hurts", "back pain"),
    (r"joint\s+pain|knee\s+pain|body\s*ache|muscle\s+(?:pain|ache)|aches?\b", "body aches"),
    (r"tired\w*|fatigue\w*|exhaust\w*|no\s+energy|weak(?:ness)?", "tiredness"),
    (r"tooth\s*ache|toothache|dental\s+pain", "toothache"),
    (r"ear\s*(?:ache|pain)", "ear pain"),
    (r"eye\s+(?:pain|irritation|redness)|red\s+eyes?", "eye irritation"),
    (r"anxi\w+|panic|stress\w*", "anxiety"),
    (r"can'?t\s+sleep|insomnia|trouble\s+sleeping", "trouble sleeping"),
]
_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
          "nine": 9, "ten": 10, "couple": 2, "few": 3, "several": 4}


def _number(text: str) -> Optional[int]:
    text = text.lower()
    if text.isdigit():
        return int(text)
    return _WORDS.get(text)


def symptom(text: str) -> Optional[str]:
    low = text.lower()
    for pattern, label in _SYMPTOMS:
        if re.search(pattern, low):
            return label
    return None


def duration(text: str) -> Optional[str]:
    low = text.lower()
    m = re.search(r"\b(\d+|an?|one|two|three|four|five|six|seven|eight|nine|ten|couple\s+of|few|several)\s+"
                  r"(hours?|hrs?|days?|weeks?|months?|years?)\b", low)
    if m:
        n = _number(m.group(1).replace("couple of", "couple")) or 1
        unit = m.group(2)
        if unit.startswith(("hour", "hr")):
            return DURATIONS[0]
        if unit.startswith("day"):
            return DURATIONS[1] if n <= 3 else DURATIONS[2] if n <= 7 else DURATIONS[3]
        return DURATIONS[3]  # weeks, months, years
    if re.search(r"\b(?:since|from)\s+(?:this\s+)?(?:morning|afternoon|evening|noon|today|last\s+night|tonight)\b|"
                 r"\bjust\s+(?:started|now)\b|\bfew\s+hours\b|\bthis\s+(?:morning|afternoon|evening)\b|\btoday\b", low):
        return DURATIONS[0]
    if re.search(r"\bsince\s+yesterday\b|\bfor\s+a\s+day\b|\bovernight\b|\byesterday\b", low):
        return DURATIONS[1]
    if re.search(r"\bsince\s+(?:last\s+)?(?:week|month|year)\b|\bfor\s+(?:a\s+)?(?:week|month|year)s?\b|\bfor\s+ages\b|\bchronic\b", low):
        return DURATIONS[3]
    return None


def severity(text: str, *, bare_ok: bool = False) -> Optional[int]:
    low = text.lower()
    m = (re.search(r"\b(\d{1,2})\s*(?:/|out\s+of)\s*10\b", low)
         or re.search(r"\b(?:severity|pain|level|score|rate\w*|it'?s|is|about|around)\s*(?:of|is|at|:)?\s*(\d{1,2})\b(?!\s*(?:days?|hours?|weeks?|months?|mg|%|years?))", low))
    if m and 1 <= int(m.group(1)) <= 10:
        return int(m.group(1))
    if bare_ok:  # an answer to "how severe is it?": just a number
        m = re.fullmatch(r"\W*(?:about|around|like|maybe)?\s*(\d{1,2})\W*", low)
        if m and 1 <= int(m.group(1)) <= 10:
            return int(m.group(1))
    if re.search(r"\bunbearable|worst|excruciating|agony|can'?t\s+(?:bear|stand|take)\b", low):
        return 9
    if re.search(r"\bsevere|terrible|awful|really\s+bad|very\s+bad|intense|bad\s+(?:pain|headache)", low):
        return 8
    if re.search(r"\bmoderate|medium|so[- ]so|manageable\s+but", low):
        return 5
    if re.search(r"\bmild|slight|little|bit\b|minor|not\s+(?:too\s+)?bad", low):
        return 3
    return None


def extract(text: str, *, bare_ok: bool = False) -> Dict[str, object]:
    out: Dict[str, object] = {}
    s, d, v = symptom(text), duration(text), severity(text, bare_ok=bare_ok)
    if s:
        out["symptom"] = s
    if d:
        out["duration"] = d
    if v:
        out["severity"] = v
    return out


_PHRASES = {"headache": "a headache", "fever": "a fever", "cough": "a cough", "cold": "a cold", "sore throat": "a sore throat",
            "skin rash": "a skin rash", "toothache": "a toothache"}


def phrase(label: str) -> str:
    """The symptom as it reads in a sentence: "a headache", "stomach pain"."""
    return _PHRASES.get(label, label)


def hint_from(messages: List[str]) -> Dict[str, object]:
    """Merge the patient's recent messages (oldest first, so the newest wording wins).

    A different symptom starts a fresh report: how long and how bad the headache was does not
    carry over to the sore throat."""
    merged: Dict[str, object] = {}
    for m in messages[-4:]:
        got = extract(m, bare_ok=bool(merged.get("symptom")))
        if got.get("symptom") and merged.get("symptom") and got["symptom"] != merged["symptom"]:
            merged = {}
        merged.update(got)
    return merged


__all__ = ["DURATIONS", "extract", "hint_from", "phrase", "symptom", "duration", "severity"]
