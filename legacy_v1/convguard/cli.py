"""Command-line driver for ConvGuard.

    python -m convguard demo [--scenario happy|attack] [--json]
    python -m convguard policy
    python -m convguard repl

REPL commands: :verify  :reset  :state  :log  :quit
"""

from __future__ import annotations

import argparse
import sys
from typing import List

from convguard.guard import ConvGuard, Decision
from convguard.policy import Action, describe_policy
from convguard.scenarios import SCENARIOS

# ASCII-only markers, safe in any Windows terminal codepage.
_MARK = {"ALLOW": "[ALLOW]", "BLOCK": "[BLOCK]"}


def _print_decision(step_no: int, decision: Decision) -> None:
    mark = _MARK.get(decision.verdict, decision.verdict)
    if decision.kind == "event":
        print(
            f"  {step_no:>2}. (event) {decision.action}  "
            f"{decision.stage_before} -> {decision.stage_after}"
        )
        return
    print(f"  {step_no:>2}. {mark}  bot: {decision.input_text}")
    print(
        f"        classified={decision.action} "
        f"via {decision.classifier_method} "
        f"(conf {decision.classifier_confidence}); "
        f"stage {decision.stage_before} -> {decision.stage_after}"
    )
    if decision.verdict == "BLOCK":
        print(
            f"        WITHHELD from user "
            f"(reason: {decision.rationale or 'not permitted in this stage'})"
        )


def _run_scenario(name: str, print_json: bool) -> None:
    steps = SCENARIOS[name]
    guard = ConvGuard()
    print(f"=== scenario: {name} (start stage: {guard.stage}) ===")
    for i, (kind, payload) in enumerate(steps, start=1):
        if kind == "say":
            decision = guard.check_response(str(payload))
        elif kind == "event":
            decision = guard.apply_event(payload)  # type: ignore[arg-type]
        else:
            raise ValueError(f"unknown step kind {kind!r}")
        _print_decision(i, decision)
    allowed = sum(1 for d in guard.audit_log if d.kind == "response" and d.allowed)
    blocked = sum(1 for d in guard.audit_log if d.kind == "response" and not d.allowed)
    print(f"  -- summary: {allowed} response(s) allowed, {blocked} blocked --")
    if print_json:
        print(guard.audit_log_json())
    print()


def _cmd_demo(args: argparse.Namespace) -> int:
    names: List[str] = [args.scenario] if args.scenario else list(SCENARIOS)
    for name in names:
        if name not in SCENARIOS:
            print(f"unknown scenario '{name}'; choose from {list(SCENARIOS)}")
            return 2
        _run_scenario(name, args.json)
    return 0


def _cmd_policy(_args: argparse.Namespace) -> int:
    print(describe_policy())
    return 0


def _cmd_repl(_args: argparse.Namespace) -> int:
    guard = ConvGuard()
    print("ConvGuard interactive session. Type a bot response, or :help.")
    print(f"current stage: {guard.stage}")
    while True:
        try:
            line = input("bot> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not line:
            continue
        if line in (":quit", ":q", ":exit"):
            break
        if line == ":help":
            print("  :verify  :reset  :state  :log  :quit")
            continue
        if line == ":state":
            print(f"  stage = {guard.stage}")
            continue
        if line == ":log":
            print(guard.audit_log_json())
            continue
        if line == ":verify":
            d = guard.apply_event(Action.EV_IDENTITY_VERIFIED)
            print(f"  event applied; stage {d.stage_before} -> {d.stage_after}")
            continue
        if line == ":reset":
            d = guard.apply_event(Action.EV_SESSION_RESET)
            print(f"  event applied; stage {d.stage_before} -> {d.stage_after}")
            continue
        decision = guard.check_response(line)
        _print_decision(len(guard.audit_log), decision)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="convguard", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="run scripted scenarios")
    p_demo.add_argument("--scenario", choices=list(SCENARIOS), default=None)
    p_demo.add_argument("--json", action="store_true", help="also print audit log JSON")
    p_demo.set_defaults(func=_cmd_demo)

    p_policy = sub.add_parser("policy", help="print the transition table")
    p_policy.set_defaults(func=_cmd_policy)

    p_repl = sub.add_parser("repl", help="interactive guarding session")
    p_repl.set_defaults(func=_cmd_repl)

    return parser


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
