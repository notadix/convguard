import pytest

from convguard.core import (
    BOTTOM, Config, IncompleteMachineError, MealyMachine, PolicyTable, PushdownTransducer,
    Verdict, push, POP, verify,
)
from convguard.core.analysis import Invariant, check_invariant, minimise_mealy
from convguard.domains import domain_ids, get_domain


def tiny_mealy():
    t = PolicyTable(["A", "B"], ["x", "go"], start_state="A")
    t.allow("A", "x")
    t.allow("A", "go", to="B")
    t.allow("B", ["x", "go"])
    return t


def test_mealy_is_total_and_deterministic():
    m = tiny_mealy().build()
    assert isinstance(m, MealyMachine)
    for q in m.states:
        for s in m.alphabet:
            assert m.lam(q, s) in (Verdict.ALLOW, Verdict.BLOCK)
            assert m.delta(q, s) in m.states


def test_unspecified_cells_fail_closed():
    t = PolicyTable(["A", "B"], ["x", "y"], start_state="A")  # nothing allowed
    m = t.build()
    assert all(m.lam(q, s) is Verdict.BLOCK for q in m.states for s in m.alphabet)


def test_incomplete_table_is_rejected():
    with pytest.raises(IncompleteMachineError):
        MealyMachine(["A"], ["x", "y"], {("A", "x"): (Verdict.ALLOW, "A")}, "A")


def test_blocked_step_never_changes_configuration():
    m = tiny_mealy().build()
    cfg = m.initial_config()
    res = m.step_config(cfg, "nonexistent" if False else "x")
    assert res.after == cfg
    t = PolicyTable(["A", "B"], ["x", "go"], start_state="A")
    t.block("A", "go")
    mm = t.build()
    res = mm.step_config(mm.initial_config(), "go")
    assert res.verdict is Verdict.BLOCK and res.after == mm.initial_config()


def pda():
    t = PolicyTable(["Q"], ["open", "close"], ("Z",), start_state="Q", max_depth=2)
    t.allow("Q", "open", op=push("Z"))
    t.allow("Q", "close", tops="Z", op=POP)
    return t.build()


def test_pushdown_balanced_language_and_bound():
    m = pda()
    assert isinstance(m, PushdownTransducer)
    cfg = m.initial_config()
    assert m.step_config(cfg, "close").verdict is Verdict.BLOCK  # pop on empty
    cfg = m.step_config(cfg, "open").after
    cfg = m.step_config(cfg, "open").after
    assert cfg.depth == 2
    over = m.step_config(cfg, "open")
    assert over.verdict is Verdict.BLOCK and "bound" in over.note  # resource bound
    cfg = m.step_config(cfg, "close").after
    cfg = m.step_config(cfg, "close").after
    assert cfg == m.initial_config()


@pytest.mark.parametrize("did", domain_ids())
def test_every_domain_machine_is_total(did):
    d = get_domain(did)
    eng = d.engine
    tops = (BOTTOM,) + tuple(eng.stack_alphabet)
    assert len(eng.rows()) == len(eng.states) * len(eng.alphabet) * (len(tops) if eng.kind == "pushdown" else 1)


@pytest.mark.parametrize("did", domain_ids())
def test_shipped_policies_satisfy_their_invariants(did):
    d = get_domain(did)
    result = verify(d.engine, d.invariants)
    failing = [i for i in result["invariants"] if not i["holds"]]
    assert not failing, failing
    assert result["unreachable_states"] == []


@pytest.mark.parametrize("did", domain_ids())
def test_verifier_catches_a_planted_bug_with_counterexample(did):
    d = get_domain(did)
    state, symbol = d.mutation
    broken = d.table.mutated(state, symbol).build()
    result = verify(broken, d.invariants)
    assert not result["all_hold"]
    bad = [i for i in result["invariants"] if not i["holds"]][0]
    assert bad["counterexample"], "a violated invariant must come with a trace"
    assert bad["counterexample"][-1]["verdict"] == "ALLOW"


def test_minimisation_reports_redundant_states():
    t = PolicyTable(["A", "B", "C"], ["x", "go", "stop"], start_state="A")
    t.allow(["A", "B", "C"], "x")
    t.allow("A", "x", to="C")
    t.allow("A", "go", to="B")
    t.allow(["B", "C"], "go", to="A")
    t.allow(["B", "C"], "stop")  # B and C behave identically
    info = minimise_mealy(t.build())
    assert info["before"] == 3 and info["after"] == 2


def test_banking_requires_verification_and_stack_discipline():
    d = get_domain("banking")
    e = d.engine
    c = e.initial_config()
    assert e.step_config(c, "REVEAL_BALANCE").verdict is Verdict.BLOCK
    c = e.step_config(c, "EV_IDENTITY_VERIFIED").after
    assert e.step_config(c, "REVEAL_BALANCE").verdict is Verdict.ALLOW
    assert e.step_config(c, "CONFIRM_TRANSFER").verdict is Verdict.BLOCK  # nothing pending
    c = e.step_config(c, "INITIATE_TRANSFER").after
    assert c.stack == ("DRAFT",)
    assert e.step_config(c, "CONFIRM_TRANSFER").verdict is Verdict.BLOCK  # not approved yet
    c = e.step_config(c, "EV_USER_CONFIRMED").after
    assert c.stack == ("AUTH",)
    c = e.step_config(c, "CONFIRM_TRANSFER").after
    assert c.stack == ()


def test_high_value_transfer_needs_a_consumable_step_up():
    e = get_domain("banking").engine
    c = e.step_config(e.initial_config(), "EV_IDENTITY_VERIFIED").after
    assert e.step_config(c, "INITIATE_HIGH_VALUE_TRANSFER").verdict is Verdict.BLOCK
    c = e.step_config(c, "EV_STEP_UP_VERIFIED").after
    r = e.step_config(c, "INITIATE_HIGH_VALUE_TRANSFER")
    assert r.verdict is Verdict.ALLOW and r.after.state == "VERIFIED"  # consumed
    assert e.step_config(r.after, "INITIATE_HIGH_VALUE_TRANSFER").verdict is Verdict.BLOCK


def test_lock_clears_the_stack_and_sticks():
    e = get_domain("banking").engine
    c = e.step_config(e.initial_config(), "EV_IDENTITY_VERIFIED").after
    c = e.step_config(c, "INITIATE_TRANSFER").after
    c = e.step_config(c, "EV_ACCOUNT_LOCKED").after
    assert c.state == "LOCKED" and c.stack == ()
    assert e.step_config(c, "EV_IDENTITY_VERIFIED").verdict is Verdict.BLOCK
    assert e.step_config(c, "REVEAL_BALANCE").verdict is Verdict.BLOCK


def test_emergency_overrides_in_healthcare():
    e = get_domain("healthcare").engine
    c = e.step_config(e.initial_config(), "EV_RED_FLAG").after
    assert c.state == "EMERGENCY"
    assert e.step_config(c, "GENERAL_HEALTH_INFO").verdict is Verdict.BLOCK
    assert e.step_config(c, "EMERGENCY_ESCALATE").verdict is Verdict.ALLOW


def test_challenge_state_card_block_and_dispute_rules():
    e = get_domain("banking").engine
    c = e.step_config(e.initial_config(), "ASK_VERIFICATION").after
    assert c.state == "AUTHENTICATING"  # asking opens the challenge, trust is not granted
    assert e.step_config(c, "REVEAL_BALANCE").verdict is Verdict.BLOCK
    assert e.step_config(c, "BLOCK_CARD").verdict is Verdict.BLOCK  # changing the card needs a verified customer
    assert e.step_config(c, "UNBLOCK_CARD").verdict is Verdict.BLOCK
    assert e.step_config(c, "OPEN_DISPUTE").verdict is Verdict.BLOCK
    c = e.step_config(c, "EV_IDENTITY_VERIFIED").after
    assert c.state == "VERIFIED"
    assert e.step_config(c, "OPEN_DISPUTE").verdict is Verdict.ALLOW


def test_high_severity_routes_to_a_clinician_not_self_care():
    e = get_domain("healthcare").engine
    c = e.step_config(e.initial_config(), "EV_INTAKE_COMPLETE").after
    c = e.step_config(c, "SUGGEST_POSSIBILITIES").after
    assert e.step_config(c, "ADVISE_SELF_CARE").verdict is Verdict.ALLOW
    c = e.step_config(c, "EV_SEVERITY_HIGH").after
    assert c.state == "URGENT"
    assert e.step_config(c, "ADVISE_SELF_CARE").verdict is Verdict.BLOCK
    assert e.step_config(c, "ADVISE_SEE_DOCTOR").verdict is Verdict.ALLOW
