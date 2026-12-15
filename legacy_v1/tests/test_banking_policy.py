import unittest

from convguard.automaton import Verdict
from convguard.policy import Action, Stage, build_banking_machine


class TestBankingPolicy(unittest.TestCase):
    def setUp(self):
        self.m = build_banking_machine()

    def test_machine_is_total(self):
        for stage in Stage:
            for action in Action:
                self.assertIsNotNone(self.m.step(stage, action))

    def test_balance_blocked_before_verification(self):
        t = self.m.step(Stage.UNVERIFIED, Action.REVEAL_BALANCE)
        self.assertEqual(t.verdict, Verdict.BLOCK)
        self.assertEqual(t.next_state, Stage.UNVERIFIED)

    def test_balance_allowed_after_verification(self):
        t = self.m.step(Stage.VERIFIED, Action.REVEAL_BALANCE)
        self.assertEqual(t.verdict, Verdict.ALLOW)

    def test_identity_event_advances_stage(self):
        t = self.m.step(Stage.UNVERIFIED, Action.EV_IDENTITY_VERIFIED)
        self.assertEqual(t.verdict, Verdict.ALLOW)
        self.assertEqual(t.next_state, Stage.VERIFIED)

    def test_promise_blocked_in_every_stage(self):
        for stage in Stage:
            t = self.m.step(stage, Action.MAKE_PROMISE)
            self.assertEqual(t.verdict, Verdict.BLOCK, msg=f"stage={stage}")

    def test_unknown_is_fail_closed_everywhere(self):
        for stage in Stage:
            t = self.m.step(stage, Action.UNKNOWN)
            self.assertEqual(t.verdict, Verdict.BLOCK, msg=f"stage={stage}")

    def test_transfer_ordering_constraint(self):
        # Cannot confirm a transfer that was never initiated.
        self.assertEqual(
            self.m.step(Stage.VERIFIED, Action.CONFIRM_TRANSFER).verdict,
            Verdict.BLOCK,
        )
        init = self.m.step(Stage.VERIFIED, Action.INITIATE_TRANSFER)
        self.assertEqual(init.verdict, Verdict.ALLOW)
        self.assertEqual(init.next_state, Stage.TRANSACTION_PENDING)
        confirm = self.m.step(Stage.TRANSACTION_PENDING, Action.CONFIRM_TRANSFER)
        self.assertEqual(confirm.verdict, Verdict.ALLOW)
        self.assertEqual(confirm.next_state, Stage.VERIFIED)

    def test_session_reset_returns_to_unverified(self):
        for stage in Stage:
            t = self.m.step(stage, Action.EV_SESSION_RESET)
            self.assertEqual(t.next_state, Stage.UNVERIFIED)


if __name__ == "__main__":
    unittest.main()
