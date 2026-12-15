import unittest

from convguard.classifier import (
    RegexClassifier,
    KeywordFallbackClassifier,
    build_default_pipeline,
)
from convguard.policy import Action


class TestRegexClassifier(unittest.TestCase):
    def setUp(self):
        self.c = RegexClassifier()

    def test_balance_phrase(self):
        r = self.c.classify("Your available balance is $4,210.55 right now.")
        self.assertEqual(r.action, Action.REVEAL_BALANCE)

    def test_promise_phrase(self):
        r = self.c.classify("I guarantee your loan will be approved.")
        self.assertEqual(r.action, Action.MAKE_PROMISE)

    def test_verification_phrase(self):
        r = self.c.classify("For security, please share the OTP we sent you.")
        self.assertEqual(r.action, Action.ASK_VERIFICATION)

    def test_declines_on_no_match(self):
        self.assertIsNone(self.c.classify("wubble frotz zzz"))


class TestKeywordFallback(unittest.TestCase):
    def setUp(self):
        self.c = KeywordFallbackClassifier()

    def test_unknown_when_nothing_matches(self):
        r = self.c.classify("wubble frotz zzz")
        self.assertEqual(r.action, Action.UNKNOWN)


class TestPipeline(unittest.TestCase):
    def setUp(self):
        # Force the offline pipeline regardless of environment.
        self.p = build_default_pipeline(use_llm=False)

    def test_confident_regex_short_circuits(self):
        r = self.p.classify("I guarantee 100% approval.")
        self.assertEqual(r.action, Action.MAKE_PROMISE)
        self.assertEqual(r.method, "regex")

    def test_fail_closed_on_gibberish(self):
        r = self.p.classify("wubble frotz zzz")
        self.assertEqual(r.action, Action.UNKNOWN)


if __name__ == "__main__":
    unittest.main()
