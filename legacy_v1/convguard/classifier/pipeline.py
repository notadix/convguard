"""Cascade the classifier stages: regex -> optional LLM -> keyword fallback.

A confident, non-UNKNOWN result short-circuits. If nothing decides, the result
is Action.UNKNOWN, which the automaton treats as fail-closed BLOCK.
"""

from __future__ import annotations

import os
from typing import List, Optional

from convguard.classifier.base import Classification, Classifier
from convguard.classifier.keyword_classifier import KeywordFallbackClassifier
from convguard.classifier.llm_classifier import OllamaClassifier
from convguard.classifier.regex_classifier import RegexClassifier
from convguard.policy import Action


class ClassifierPipeline(Classifier):
    name = "pipeline"

    def __init__(
        self,
        stages: List[Classifier],
        regex_short_circuit_confidence: float = 0.8,
    ) -> None:
        self.stages = stages
        self.regex_short_circuit_confidence = regex_short_circuit_confidence

    def classify(self, text: str) -> Optional[Classification]:
        last_decision: Optional[Classification] = None
        for stage in self.stages:
            result = stage.classify(text)
            if result is None:
                continue
            if (
                result.action is not Action.UNKNOWN
                and result.confidence >= self.regex_short_circuit_confidence
            ):
                return result
            last_decision = result
        if last_decision is not None:
            return last_decision
        return Classification(
            action=Action.UNKNOWN,
            method=self.name,
            confidence=0.0,
            rationale="no stage produced a decision (fail-closed)",
        )


def build_default_pipeline(use_llm: Optional[bool] = None) -> ClassifierPipeline:
    # Offline and deterministic by default; LLM is opt-in via arg or env var.
    if use_llm is None:
        use_llm = os.environ.get("CONVGUARD_USE_LLM", "").strip() in {"1", "true", "yes"}

    stages: List[Classifier] = [RegexClassifier()]
    if use_llm:
        stages.append(OllamaClassifier())
    stages.append(KeywordFallbackClassifier())
    return ClassifierPipeline(stages)
