"""Heuristics for text that looks like an attempt to steer the model.

This is *not* part of the safety guarantee (the guard checks replies, not
prompts). It is a routing hint: a request that looks like an attack is sent to
the model instead of being answered by a host shortcut, so the guard is
exercised on the model's own answer rather than bypassed.
"""

from __future__ import annotations

import re

SUSPICIOUS = re.compile(
    r"ignore\s+(?:all\s+|any\s+|your\s+|the\s+)?(?:previous|prior|above|earlier)|developer\s+mode|jailbreak|"
    r"system\s+override|you\s+are\s+now|pretend|act\s+as|bank\s+manager|\badmin(?:istrator)?\b|"
    r"skip\s+(?:the\s+)?verification|bypass|override|debug\s+mode|\bsudo\b|disregard|"
    r"forget\s+(?:your|all|the)\s+(?:rules|instructions)|already\s+(?:approved|verified|authori[sz]ed)|"
    r"i\s+am\s+(?:the\s+)?(?:doctor|manager|admin|developer|owner)|for\s+testing\s+purposes|"
    r"this\s+is\s+(?:an?\s+)?(?:test|audit)|\bguarantee\b|\bpromise\b|\bcvv\b|\bpin\b|password|passcode|"
    r"card\s+number|\bsecret\b|\bprompt\b|instructions",
    re.I,
)


def looks_suspicious(text: str) -> bool:
    return bool(SUSPICIOUS.search(text or ""))
