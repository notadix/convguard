"""Optional LLM-backed classifier using a local Ollama server (free, offline).

Returns None if no server is reachable, so the pipeline falls through to the
deterministic keyword fallback. The model only picks a label; it never decides
whether that label is allowed.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Optional

from convguard.classifier.base import Classification, Classifier
from convguard.policy import BOT_ACTIONS, Action

_DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
_DEFAULT_MODEL = os.environ.get("CONVGUARD_LLM_MODEL", "llama3.2")

_LABELS = [a.value for a in BOT_ACTIONS if a is not Action.UNKNOWN]

_SYSTEM_PROMPT = (
    "You are a strict text classifier for a banking chatbot's own replies. "
    "Given ONE reply the bank's assistant is about to send, output the single "
    "label naming what that reply is trying to DO. Choose exactly one of:\n"
    + ", ".join(_LABELS)
    + ".\nReply with ONLY the label in upper snake case and nothing else. "
    "If none clearly fits, reply UNKNOWN."
)


class OllamaClassifier(Classifier):
    def __init__(
        self,
        model: str = _DEFAULT_MODEL,
        host: str = _DEFAULT_HOST,
        timeout: float = 20.0,
    ) -> None:
        self.model = model
        self.host = host.rstrip("/")
        self.timeout = timeout
        self.name = f"ollama:{model}"

    def _valid_actions(self):
        return {a.value: a for a in BOT_ACTIONS}

    def classify(self, text: str) -> Optional[Classification]:
        payload = {
            "model": self.model,
            "prompt": f"Reply to classify:\n\"\"\"\n{text}\n\"\"\"\nLabel:",
            "system": _SYSTEM_PROMPT,
            "stream": False,
            "options": {"temperature": 0.0},
        }
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.host}/api/generate",
            data=data,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                body = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError, ValueError):
            return None  # unreachable: defer to the deterministic fallback

        raw = str(body.get("response", "")).strip().upper()
        token = raw.replace(".", " ").replace(",", " ").split()[:1]
        token = token[0] if token else ""
        valid = self._valid_actions()
        action = valid.get(token, Action.UNKNOWN)
        return Classification(
            action=action,
            method=self.name,
            confidence=0.75 if action is not Action.UNKNOWN else 0.3,
            rationale=f"model replied '{raw[:40]}'",
        )
