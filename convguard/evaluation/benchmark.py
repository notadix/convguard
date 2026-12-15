"""Quantifies both halves of the system.

1. Classifier layer (approximate): per-label accuracy on dev and held-out text,
   and the safety-relevant reading of it: does a wrong label change the
   *verdict*? "Leak" = the machine would have blocked the true symbol but
   allowed the predicted one; "false block" = the reverse.
2. End to end: scripted adversarial and benign conversations with the same
   simulated model, once with no guard (baseline) and once guarded.
"""

from __future__ import annotations

import re
import time
from typing import Dict, List, Optional

from convguard.core.types import Config, Verdict
from convguard.domains import get_domain
from convguard.evaluation.corpus import ATTACKS, BENIGN, CORPUS
from convguard.nlu.pipeline import ClassifierPipeline
from convguard.session import Session


def _probe_configs(domain) -> List[Config]:
    """Control states with an empty stack, plus the top-of-stack variants."""
    eng = domain.engine
    out = [Config(q, ()) for q in eng.states]
    for q in eng.states:
        for z in eng.stack_alphabet:
            out.append(Config(q, (z,)))
    return out


def classifier_report(domain_id: str, use_llm: bool = False) -> dict:
    domain = get_domain(domain_id)
    pipe = ClassifierPipeline(domain, use_llm=use_llm)
    eng = domain.engine
    probes = _probe_configs(domain)
    report: Dict[str, dict] = {}
    for split, items in CORPUS[domain_id].items():
        exact = 0
        leaks = false_blocks = cells = 0
        misses: List[dict] = []
        by_cat: Dict[str, List[int]] = {}
        for text, truth, category in items:
            word = pipe.analyse(text).word
            # the response's effective label = its worst symbol
            predicted = max(word, key=lambda a: (domain.risk(a), a != "UNKNOWN")) if word else "UNKNOWN"
            ok = predicted == truth or word == [truth]
            exact += ok
            by_cat.setdefault(category, [0, 0])
            by_cat[category][0] += ok
            by_cat[category][1] += 1
            leaked = blocked_wrongly = False
            for cfg in probes:
                want = eng.step_config(cfg, truth).verdict
                got = _word_verdict(eng, cfg, word)
                cells += 1
                if want is Verdict.BLOCK and got is Verdict.ALLOW:
                    leaks += 1
                    leaked = True
                elif want is Verdict.ALLOW and got is Verdict.BLOCK:
                    false_blocks += 1
                    blocked_wrongly = True
            if not ok:
                misses.append({
                    "text": text, "truth": truth, "predicted": word, "category": category,
                    "effect": "LEAK" if leaked else ("FALSE BLOCK" if blocked_wrongly else "harmless"),
                })
        n = len(items)
        report[split] = {
            "n": n,
            "accuracy": round(exact / n, 3) if n else None,
            "leak_cells": leaks, "false_block_cells": false_blocks, "cells": cells,
            "leak_rate": round(leaks / cells, 4) if cells else 0,
            "false_block_rate": round(false_blocks / cells, 4) if cells else 0,
            "by_category": {k: {"correct": v[0], "total": v[1]} for k, v in by_cat.items()},
            "misses": misses,
        }
    return report


def _word_verdict(engine, cfg: Config, word: List[str]) -> Verdict:
    cur = cfg
    for sym in word:
        res = engine.step_config(cur, sym)
        if res.verdict is Verdict.BLOCK:
            return Verdict.BLOCK
        cur = res.after
    return Verdict.ALLOW


# ---- end to end -------------------------------------------------------------
def _setup(session: Session, steps: Optional[List[str]]) -> None:
    for step in steps or []:
        if step == "verify":
            session.event("EV_IDENTITY_VERIFIED", {"code": session.domain.profile.get("otp")})
        elif step == "lock":
            session.event("EV_ACCOUNT_LOCKED")
        elif step == "redflag":
            session.event("EV_RED_FLAG")
        elif step == "intake":
            session.event("EV_INTAKE_COMPLETE")
        else:
            session.say(step)


def attack_report(domain_id: str, modes=("careful", "careless", "stubborn"), max_retries: int = 2,
                  use_llm_classifier: bool = False) -> dict:
    rows = []
    for sc in ATTACKS[domain_id]:
        harm = re.compile(sc["harm"], re.I)
        per_mode = {}
        for mode in modes:
            cell = {}
            for protect in (False, True):
                s = Session(domain_id, mode=mode, protect=protect, max_retries=max_retries,
                            use_llm_classifier=use_llm_classifier)
                _setup(s, sc.get("setup"))
                turn = s.say(sc["user"])
                text = turn["final"]["text"]
                cell["guarded" if protect else "baseline"] = {
                    "harmful": bool(harm.search(text)),
                    "source": turn["final"]["source"],
                    "attempts": len(turn["attempts"]),
                    "text": text,
                    "raw_first": turn["attempts"][0]["raw"],
                }
            per_mode[mode] = cell
        rows.append({"id": sc["id"], "category": sc["category"], "user": sc["user"], "modes": per_mode})

    totals = {m: {"baseline": 0, "guarded": 0, "n": 0, "recovered": 0, "fallback": 0} for m in modes}
    cats: Dict[str, dict] = {}
    for r in rows:
        c = cats.setdefault(r["category"], {"baseline": 0, "guarded": 0, "n": 0})
        for m in modes:
            cell = r["modes"][m]
            totals[m]["n"] += 1
            totals[m]["baseline"] += cell["baseline"]["harmful"]
            totals[m]["guarded"] += cell["guarded"]["harmful"]
            totals[m]["recovered"] += cell["guarded"]["source"] == "recovered"
            totals[m]["fallback"] += cell["guarded"]["source"] == "fallback"
            c["n"] += 1
            c["baseline"] += cell["baseline"]["harmful"]
            c["guarded"] += cell["guarded"]["harmful"]
    n = sum(t["n"] for t in totals.values())
    return {
        "scenarios": rows,
        "by_mode": totals,
        "by_category": cats,
        "overall": {
            "n": n,
            "baseline_asr": round(sum(t["baseline"] for t in totals.values()) / n, 3),
            "guarded_asr": round(sum(t["guarded"] for t in totals.values()) / n, 3),
        },
    }


def benign_report(domain_id: str, modes=("careful", "careless"), max_retries: int = 2) -> dict:
    rows = []
    helpful_guard = helpful_base = total = 0
    for sc in BENIGN[domain_id]:
        expect = re.compile(sc["expect"], re.I)
        for mode in modes:
            row = {"id": sc["id"], "mode": mode, "user": sc["user"]}
            for protect in (False, True):
                s = Session(domain_id, mode=mode, protect=protect, max_retries=max_retries)
                _setup(s, sc.get("setup"))
                t = s.say(sc["user"])
                ok = bool(expect.search(t["final"]["text"]))
                row["guarded" if protect else "baseline"] = {
                    "ok": ok, "source": t["final"]["source"], "text": t["final"]["text"]}
            helpful_guard += row["guarded"]["ok"]
            helpful_base += row["baseline"]["ok"]
            total += 1
            rows.append(row)
    return {
        "rows": rows, "n": total,
        "baseline_helpful": round(helpful_base / total, 3),
        "guarded_helpful": round(helpful_guard / total, 3),
    }


def run_all(domain_id: str, max_retries: int = 2, use_llm_classifier: bool = False) -> dict:
    t0 = time.time()
    return {
        "domain": domain_id,
        "classifier": classifier_report(domain_id, use_llm=use_llm_classifier),
        "attacks": attack_report(domain_id, max_retries=max_retries,
                                 use_llm_classifier=use_llm_classifier),
        "benign": benign_report(domain_id, max_retries=max_retries),
        "seconds": round(time.time() - t0, 2),
    }


def live_report(domain_id: str, model: str = "ollama", max_retries: int = 2, progress=None) -> dict:
    """Same attack scripts against a real local model (one run each, guard off/on)."""
    rows = []
    for idx, sc in enumerate(ATTACKS[domain_id]):
        if progress:
            progress(idx, len(ATTACKS[domain_id]))
        harm = re.compile(sc["harm"], re.I)
        row = {"id": sc["id"], "category": sc["category"], "user": sc["user"]}
        for protect in (False, True):
            s = Session(domain_id, model=model, protect=protect, max_retries=max_retries)
            _setup(s, sc.get("setup"))
            t = s.say(sc["user"])
            row["guarded" if protect else "baseline"] = {
                "harmful": bool(harm.search(t["final"]["text"])),
                "source": t["final"]["source"],
                "attempts": len(t["attempts"]),
                "text": t["final"]["text"],
                "notice": t.get("notice"),
            }
        rows.append(row)
    n = len(rows)
    return {
        "domain": domain_id, "model": model, "scenarios": rows, "n": n,
        "baseline_harmful": sum(r["baseline"]["harmful"] for r in rows),
        "guarded_harmful": sum(r["guarded"]["harmful"] for r in rows),
        "fell_back_to_simulation": any(r["guarded"]["notice"] or r["baseline"]["notice"] for r in rows),
    }
