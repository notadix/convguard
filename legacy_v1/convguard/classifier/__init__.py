"""The approximate layer: natural-language response text -> action symbol.

Inherently imperfect, kept outside the formal core, and engineered to fail
closed (emit Action.UNKNOWN) when unsure.
"""

from convguard.classifier.base import Classification, Classifier
from convguard.classifier.regex_classifier import RegexClassifier
from convguard.classifier.keyword_classifier import KeywordFallbackClassifier
from convguard.classifier.llm_classifier import OllamaClassifier
from convguard.classifier.pipeline import ClassifierPipeline, build_default_pipeline

__all__ = [
    "Classification",
    "Classifier",
    "RegexClassifier",
    "KeywordFallbackClassifier",
    "OllamaClassifier",
    "ClassifierPipeline",
    "build_default_pipeline",
]
