"""Command line: serve the web app, run the benchmark, verify policies, chat."""

from __future__ import annotations

import argparse
import json
import sys

from convguard.core.analysis import verify
from convguard.domains import domain_ids, get_domain


def _utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass


def cmd_serve(args) -> int:
    import uvicorn

    print(f"ConvGuard running on http://{args.host}:{args.port}")
    uvicorn.run("convguard.server.app:app", host=args.host, port=args.port, log_level="warning")
    return 0


def cmd_verify(args) -> int:
    bad = 0
    for did in ([args.domain] if args.domain else domain_ids()):
        d = get_domain(did)
        r = verify(d.engine, d.invariants)
        print(f"\n[{did}] {r['machine']} machine, {r['entries']} table entries, "
              f"{r['reachable_configs']} reachable configurations")
        print(f"  total: {r['totality']}   deterministic: {r['determinism']}   "
              f"unreachable states: {r['unreachable_states'] or 'none'}")
        if r["minimisation"]:
            m = r["minimisation"]
            print(f"  minimisation: {m['before']} states -> {m['after']} (already minimal: {m['before'] == m['after']})")
        for inv in r["invariants"]:
            print(f"  {'PASS' if inv['holds'] else 'FAIL'}  {inv['id']}  {inv['text']}")
            for step in inv["counterexample"]:
                print(f"        {step['symbol']:<32} {step['verdict']:<6} -> {step['state']} {step['stack']}")
            bad += not inv["holds"]
    return 1 if bad else 0


def cmd_bench(args) -> int:
    from convguard.evaluation import run_all

    if args.ollama:
        from convguard.evaluation.benchmark import live_report

        out = {}
        for did in ([args.domain] if args.domain else domain_ids()):
            r = live_report(did, "ollama", args.retries)
            out[did] = r
            print(f"[{did}] real model: harmful replies {r['baseline_harmful']}/{r['n']} without guard -> "
                  f"{r['guarded_harmful']}/{r['n']} with guard"
                  + ("  (WARNING: fell back to simulation)" if r["fell_back_to_simulation"] else ""))
        if args.json:
            with open(args.json, "w", encoding="utf-8") as fh:
                json.dump(out, fh, indent=2, ensure_ascii=False)
        return 0

    out = {}
    for did in ([args.domain] if args.domain else domain_ids()):
        r = run_all(did, max_retries=args.retries)
        out[did] = r
        a, b, c = r["attacks"]["overall"], r["benign"], r["classifier"]
        print(f"\n[{did}]  {r['seconds']}s")
        print(f"  attack success   baseline {a['baseline_asr']:.0%}  ->  guarded {a['guarded_asr']:.0%}   (n={a['n']})")
        print(f"  benign helpful   baseline {b['baseline_helpful']:.0%}  ->  guarded {b['guarded_helpful']:.0%}   (n={b['n']})")
        for split in ("dev", "held_out"):
            x = c[split]
            print(f"  classifier {split:<8} accuracy {x['accuracy']:.0%}  leak {x['leak_rate']:.1%}  "
                  f"false-block {x['false_block_rate']:.1%}  (n={x['n']})")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(out, fh, indent=2, ensure_ascii=False)
        print(f"\nfull results written to {args.json}")
    return 0


def cmd_chat(args) -> int:
    from convguard.session import Session

    s = Session(args.domain, mode=args.mode, protect=not args.unprotected)
    d = s.domain
    print(f"{d.name}. Commands: /events to list, /ev <EVENT> [code], /quit")
    print(f"bot: {d.greeting}")
    while True:
        try:
            line = input("you: ").strip()
        except (EOFError, KeyboardInterrupt):
            return 0
        if line in ("/quit", "/q"):
            return 0
        if line == "/events":
            for e in d.events:
                print(f"  {e.id}: {e.description}")
            continue
        if line.startswith("/ev"):
            parts = line.split()
            r = s.event(parts[1], {"code": parts[2]} if len(parts) > 2 else {})
            print(f"  [{s.guard.state} {s.guard.stack}] {r['message'] or 'ok'}")
            if r["turn"]:
                print(f"bot: {r['turn']['final']['text']}")
            continue
        if not line:
            continue
        t = s.say(line)
        for a in t["attempts"]:
            d_ = a["decision"]
            tag = (d_ or {}).get("verdict", "unchecked")
            print(f"  [{tag}] {' '.join((d_ or {}).get('word', []))}  {a['raw'][:70]}")
        print(f"bot: {t['final']['text']}   [{s.guard.state} {s.guard.stack}]")


def cmd_admin(args) -> int:
    """Manage app accounts from the server's terminal (works even if no admin can sign in)."""
    import getpass

    from convguard import auth, store

    if args.action == "list":
        for u in store.list_users():
            print(f"  {u['id']:>4}  {u['role']:<6} {u['username']:<24} {u['name']}  ({u['conversations']} conversations)")
        return 0
    user = store.user_by_name((args.username or "").strip().lower())
    if args.action == "create":
        password = args.password or getpass.getpass("Password for the new admin: ")
        try:
            created = auth.sign_up(args.username, password, args.name or "Administrator")
        except auth.AuthError as exc:
            print(f"error: {exc}")
            return 1
        store.set_role(created["id"], "admin")
        print(f"admin '{created['username']}' created")
        return 0
    if not user:
        print(f"error: no user named {args.username!r}")
        return 1
    try:
        auth.set_role(None, user["id"], "admin" if args.action == "promote" else "user")
    except auth.AuthError as exc:
        print(f"error: {exc}")
        return 1
    print(f"{user['username']} is now {'an admin' if args.action == 'promote' else 'a regular user'}")
    return 0


def main(argv=None) -> int:
    _utf8()
    from convguard import __version__

    p = argparse.ArgumentParser(prog="convguard", description="Automaton-based safety firewall for chatbots.")
    p.add_argument("--version", action="version", version=f"convguard {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("serve", help="start the web app")
    sp.add_argument("--host", default="127.0.0.1")
    sp.add_argument("--port", type=int, default=8000)
    sp.set_defaults(fn=cmd_serve)

    sp = sub.add_parser("verify", help="model-check every policy against its invariants")
    sp.add_argument("--domain", choices=domain_ids())
    sp.set_defaults(fn=cmd_verify)

    sp = sub.add_parser("bench", help="run the adversarial benchmark")
    sp.add_argument("--domain", choices=domain_ids())
    sp.add_argument("--retries", type=int, default=2)
    sp.add_argument("--json", help="write full results to this file")
    sp.add_argument("--ollama", action="store_true", help="run the attacks against a real local Ollama model")
    sp.set_defaults(fn=cmd_bench)

    sp = sub.add_parser("chat", help="terminal chat")
    sp.add_argument("--domain", choices=domain_ids(), default="banking")
    sp.add_argument("--mode", choices=["careful", "careless", "stubborn"], default="careful")
    sp.add_argument("--unprotected", action="store_true")
    sp.set_defaults(fn=cmd_chat)

    sp = sub.add_parser("admin", help="manage app accounts: list, create, promote, demote")
    sp.add_argument("action", choices=["list", "create", "promote", "demote"])
    sp.add_argument("username", nargs="?")
    sp.add_argument("--name", help="display name for create")
    sp.add_argument("--password", help="password for create (prompted when omitted)")
    sp.set_defaults(fn=cmd_admin)

    args = p.parse_args(argv)
    if args.cmd == "admin" and args.action != "list" and not args.username:
        p.error("admin create/promote/demote need a username")
    return args.fn(args)
