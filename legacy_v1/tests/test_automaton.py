import unittest

from convguard.automaton import (
    MealyMachine,
    Verdict,
    IncompleteMachineError,
    UndefinedTransitionError,
)


class TestMealyMachine(unittest.TestCase):
    def _tiny_machine(self):
        # Two states, one symbol; a toggling machine that always ALLOWs.
        states = {"A", "B"}
        alphabet = {"x"}
        transitions = {
            ("A", "x"): (Verdict.ALLOW, "B"),
            ("B", "x"): (Verdict.ALLOW, "A"),
        }
        return MealyMachine(states, alphabet, transitions, "A")

    def test_totality_is_enforced(self):
        with self.assertRaises(IncompleteMachineError):
            MealyMachine(
                states={"A", "B"},
                alphabet={"x", "y"},
                transitions={("A", "x"): (Verdict.ALLOW, "B")},
                start_state="A",
            )

    def test_start_state_must_be_in_Q(self):
        with self.assertRaises(ValueError):
            MealyMachine({"A"}, {"x"}, {("A", "x"): (Verdict.ALLOW, "A")}, "Z")

    def test_determinism_same_input_same_output(self):
        m = self._tiny_machine()
        first = m.step("A", "x")
        second = m.step("A", "x")
        self.assertEqual(first, second)
        self.assertEqual(first.verdict, Verdict.ALLOW)
        self.assertEqual(first.next_state, "B")

    def test_delta_and_lambda(self):
        m = self._tiny_machine()
        self.assertEqual(m.delta("A", "x"), "B")
        self.assertEqual(m.lam("A", "x"), Verdict.ALLOW)

    def test_unknown_symbol_raises(self):
        m = self._tiny_machine()
        with self.assertRaises(UndefinedTransitionError):
            m.step("A", "zzz")

    def test_run_trace(self):
        m = self._tiny_machine()
        trace = m.run(["x", "x", "x"])
        self.assertEqual([s.state_before for s in trace], ["A", "B", "A"])
        self.assertEqual([s.state_after for s in trace], ["B", "A", "B"])
        self.assertEqual([s.index for s in trace], [0, 1, 2])

    def test_reject_transition_to_unknown_state(self):
        with self.assertRaises(ValueError):
            MealyMachine(
                {"A"}, {"x"}, {("A", "x"): (Verdict.ALLOW, "GHOST")}, "A"
            )


if __name__ == "__main__":
    unittest.main()
