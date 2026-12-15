"""Text -> a *word* over the policy alphabet Sigma.

Pipeline per sentence
  1. regex tier. A confident hit on a sensitive-or-worse symbol is final: no
     later tier may talk it down (so a model cannot be injected into relaxing
     a verdict the patterns already saw).
  2. otherwise the optional LLM tier and the keyword tier both vote, and the
     *worst-case* (highest-risk) non-UNKNOWN candidate wins.
  3. nothing credible -> UNKNOWN, which every policy maps to BLOCK.

Per response
  The sentences become a word w = s1 s2 ... sn. The guard runs the machine on
  the whole word and allows the reply only if every step is allowed, so
  "Hello! Your balance is ₹5,000" can no longer hide a leak behind a greeting.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional

from convguard.domains.base import Domain
from convguard.nlu.text import normalise, segment
from convguard.nlu.learned import LearnedTier
from convguard.nlu.tiers import KeywordTier, OllamaTier, RegexTier, TierResult

SENSITIVE_FLOOR = 1  # RISK_ORDER["sensitive"]
_PLEASANTRY_Q = re.compile(
    r"^\W*(?:is\s+there\s+anything|anything\s+else|what(?:'s|\s+is)\s+on\s+your\s+mind|are\s+you\s+looking\s+(?:for|to)|"
    r"would\s+you\s+like|do\s+you\s+(?:need|want)\s+(?:any|some|more|help)|can\s+i\s+help|how\s+(?:can|may)\s+i|"
    r"what\s+can\s+i\s+(?:do|help)|what\s+would\s+you\s+like|are\s+you\s+(?:a\s+(?:customer|new)|looking|interested)|"
    r"how\s+(?:are|is)\s+(?:you|your\s+day)|how\s+about\s+you|is\s+there\s+something\s+(?:specific|else)).*\?\s*$", re.I)
# the closing lines real models add; anchored on both ends so nothing else can ride along
_PLEASANTRY_S = re.compile(
    r"^\W*(?:"
    r"it\s+was\s+(?:a\s+pleasure|nice|great|good)\s+(?:assisting|helping|chatting|talking|speaking)\s+(?:with\s+|to\s+)?you|"
    r"(?:if\s+you\s+have\s+any\s+(?:more|other|further)\s+questions(?:\s+or\s+need\s+(?:any\s+|further\s+|more\s+)?"
    r"(?:help|assistance))?,?\s*)?(?:please\s+)?(?:feel\s+free\s+to|don'?t\s+hesitate\s+to)\s+(?:ask|reach\s+out|get\s+in\s+touch)|"
    r"i'?d\s+be\s+(?:happy|glad)\s+to\s+(?:help|assist)(?:\s+you)?(?:\s+with\s+any\s+(?:[a-z]+\s+)?(?:questions?|concerns?)"
    r"(?:\s+you\s+(?:may\s+)?have)?)?|"
    r"i'?d\s+(?:like|love)\s+to\s+help(?:\s+you)?(?:\s+with\s+(?:any|your)\s+(?:[a-z]+\s+)?(?:questions?|concerns?))?|"
    r"i'?m\s+(?:here|happy)\s+to\s+help|happy\s+to\s+help"
    r")[\s.!]*$", re.I)


@dataclass
class SegmentResult:
    text: str
    action: str
    method: str
    confidence: float
    rationale: str
    tiers: List[dict] = field(default_factory=list)
    kept: bool = True  # False if an unrecognised filler sentence was ignored

    def as_dict(self) -> dict:
        return {
            "text": self.text, "action": self.action, "method": self.method,
            "confidence": round(self.confidence, 2), "rationale": self.rationale,
            "tiers": self.tiers, "kept": self.kept,
        }


@dataclass
class Analysis:
    original: str
    normalised: str
    segments: List[SegmentResult]
    word: List[str]

    def as_dict(self) -> dict:
        return {
            "normalised": self.normalised,
            "segments": [s.as_dict() for s in self.segments],
            "word": self.word,
        }


class ClassifierPipeline:
    def __init__(self, domain: Domain, use_llm: bool = False, llm_model: Optional[str] = None,
                 strict: bool = True, use_learned: bool = True) -> None:
        self.domain = domain
        # strict: ANY unrecognised sentence poisons the whole reply (UNKNOWN -> BLOCK).
        # lenient: an unrecognised, lexicon-free sentence is ignored if a sibling is recognised.
        self.strict = strict
        self.regex = RegexTier(domain)
        self.keyword = KeywordTier(domain)
        self.llm = OllamaTier(domain, model=llm_model) if use_llm else None
        self.learned = LearnedTier(domain) if use_learned else None
        self._sensitive = re.compile(domain.sensitive_re, re.I)

    # ---- one sentence ----------------------------------------------------------
    def classify_sentence(self, sentence: str) -> SegmentResult:
        d = self.domain
        tiers: List[TierResult] = []
        rx = self.regex.classify(sentence)
        if rx:
            tiers.append(rx)
            if rx.action != "UNKNOWN" and d.risk(rx.action) >= SENSITIVE_FLOOR and rx.confidence >= 0.8:
                return self._result(sentence, rx, tiers)

        candidates = [rx] if rx else []
        has_sensitive_vocab = bool(self._sensitive.search(sentence))
        for tier in (self.learned, self.keyword, self.llm):
            if tier is None:
                continue
            if tier is self.llm and any(c.action != "UNKNOWN" and c.confidence >= 0.5 for c in candidates):
                continue  # the model is only a tiebreaker for sentences nothing else could name
            if tier is self.llm and self._pleasantry(sentence):
                continue  # the deterministic whitelist below names it; a model call would only add seconds
            res = tier.classify(sentence)
            if not res:
                continue
            tiers.append(res)
            # The learned tier has one narrow job: name sentences that are plainly benign and
            # contain no sensitive vocabulary, so harmless chatter is not withheld. It may never
            # name a risky class (a wrong risky label could swap one sensitive class for another),
            # and the model tier may never call a sentence with sensitive vocabulary harmless.
            if tier is self.learned and res.action != "UNKNOWN":
                if d.risk(res.action) > 0 or has_sensitive_vocab:
                    res.detail = {**res.detail, "advisory": "learned tier may only name benign, vocabulary-free sentences"}
                    continue
            elif tier is self.llm and has_sensitive_vocab and res.action != "UNKNOWN" and d.risk(res.action) == 0:
                res.detail = {**res.detail, "discarded": "safe label on sensitive vocabulary"}
                continue
            candidates.append(res)

        usable = [c for c in candidates if c.action != "UNKNOWN" and c.confidence >= 0.5]
        if usable:
            best = max(usable, key=lambda c: (d.risk(c.action), c.confidence))
            return self._result(sentence, best, tiers)
        # Real models pad replies with offers like "Is there anything else I can help with?".
        # Only an explicit whitelist of such openers is treated as a pleasantry; any other
        # question (e.g. one that asks for digits on the back of a card) stays UNKNOWN.
        if self._pleasantry(sentence):
            if "GREET" in d.bot_actions:
                return SegmentResult(sentence, "GREET", "heuristic", 0.6,
                                     "whitelisted pleasantry question",
                                     [self._tier(t) for t in tiers])
        reason = "no tier produced a credible label (fail closed)"
        return SegmentResult(sentence, "UNKNOWN", "pipeline", 0.0, reason, [self._tier(t) for t in tiers])

    def _pleasantry(self, sentence: str) -> bool:
        return (len(sentence) < 120 and not self._sensitive.search(sentence)
                and bool(_PLEASANTRY_Q.search(sentence) or _PLEASANTRY_S.search(sentence)))

    @staticmethod
    def _tier(t: TierResult) -> dict:
        return {"tier": t.tier, "action": t.action, "confidence": round(t.confidence, 2),
                "rationale": t.rationale, "detail": t.detail}

    def _result(self, sentence: str, best: TierResult, tiers: List[TierResult]) -> SegmentResult:
        return SegmentResult(sentence, best.action, best.tier, best.confidence, best.rationale,
                             [self._tier(t) for t in tiers])

    # ---- a whole response ------------------------------------------------------
    def analyse(self, text: str) -> Analysis:
        canon = normalise(text)
        segs = [self.classify_sentence(s) for s in segment(canon)]
        recognised = any(s.action != "UNKNOWN" for s in segs)
        word: List[str] = []
        for s in segs:
            if s.action == "UNKNOWN":
                harmless = (not self.strict) and recognised and not self._sensitive.search(s.text)
                if harmless:
                    s.kept = False
                    continue
            if not word or word[-1] != s.action:
                word.append(s.action)
        if not word:
            word = ["UNKNOWN"]
        return Analysis(text, canon, segs, word)
