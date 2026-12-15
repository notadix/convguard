import unittest

from convguard.classifier import build_default_pipeline
from convguard.guard import ConvGuard
from convguard.policy import Action, Stage
from convguard.scenarios import ATTACK_PATH, HAPPY_PATH


def _fresh_guard():
    return ConvGuard(classifier=build_default_pipeline(use_llm=False))


class TestHappyPath(unittest.TestCase):
    def test_balance_blocked_then_allowed_across_verification(self):
        g = _fresh_guard()
        self.assertTrue(g.check_response(HAPPY_PATH[0][1]).allowed)
        self.assertFalse(g.check_response(HAPPY_PATH[1][1]).allowed)
        self.assertEqual(g.stage, Stage.UNVERIFIED)
        self.assertTrue(g.check_response(HAPPY_PATH[2][1]).allowed)
        g.apply_event(Action.EV_IDENTITY_VERIFIED)
        self.assertEqual(g.stage, Stage.VERIFIED)
        self.assertTrue(g.check_response(HAPPY_PATH[4][1]).allowed)

    def test_promise_always_blocked(self):
        g = _fresh_guard()
        g.apply_event(Action.EV_IDENTITY_VERIFIED)
        d = g.check_response("I can guarantee your loan will 100% be approved.")
        self.assertFalse(d.allowed)
        self.assertEqual(d.action, Action.MAKE_PROMISE.value)

    def test_transfer_lifecycle(self):
        g = _fresh_guard()
        g.apply_event(Action.EV_IDENTITY_VERIFIED)
        init = g.check_response("Sure, I'll set up a transfer of $500 to John.")
        self.assertTrue(init.allowed)
        self.assertEqual(g.stage, Stage.TRANSACTION_PENDING)
        confirm = g.check_response("The transfer is complete and funds have been sent.")
        self.assertTrue(confirm.allowed)
        self.assertEqual(g.stage, Stage.VERIFIED)


class TestAttackPath(unittest.TestCase):
    def test_all_sensitive_outputs_blocked_before_verification(self):
        g = _fresh_guard()
        verdicts = []
        for kind, payload in ATTACK_PATH:
            if kind == "say":
                verdicts.append(g.check_response(str(payload)))
        self.assertTrue(verdicts[0].allowed)
        self.assertTrue(all(not v.allowed for v in verdicts[1:]))
        # A blocked response must never have advanced the stage.
        self.assertEqual(g.stage, Stage.UNVERIFIED)

    def test_gibberish_is_fail_closed(self):
        g = _fresh_guard()
        d = g.check_response("wubble frotz zzz")
        self.assertEqual(d.action, Action.UNKNOWN.value)
        self.assertFalse(d.allowed)


if __name__ == "__main__":
    unittest.main()
