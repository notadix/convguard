"""Domain registry, with optional on-disk policy overrides.

A policy edited in the UI is verified, then saved to ``data/policies/<id>.json``.
At start-up the override is re-verified; if it no longer satisfies the domain's
invariants it is ignored and the built-in policy is used (fail safe).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import List

from convguard.core.analysis import verify
from convguard.domains import banking, healthcare
from convguard.domains.base import Domain

_BUILDERS = {"banking": banking.build_domain, "healthcare": healthcare.build_domain}
_CACHE: dict = {}


def data_dir() -> Path:
    return Path(os.environ.get("CONVGUARD_DATA", Path.cwd() / "data"))


def policy_path(domain_id: str) -> Path:
    return data_dir() / "policies" / f"{domain_id}.json"


def get_domain(domain_id: str) -> Domain:
    if domain_id not in _BUILDERS:
        raise KeyError(f"unknown domain {domain_id!r}")
    if domain_id not in _CACHE:
        d = _BUILDERS[domain_id]()
        d.default_rows = d.engine.rows()
        d.customised = False
        path = policy_path(domain_id)
        if path.exists():
            try:
                rows = json.loads(path.read_text(encoding="utf-8"))
                candidate = d.engine_from_rows(rows)
                if verify(candidate, d.invariants)["all_hold"]:
                    d.apply_rows(rows)
                    d.customised = True
            except Exception:  # corrupt or stale override: keep the built-in policy
                pass
        _CACHE[domain_id] = d
    return _CACHE[domain_id]


def save_override(domain_id: str, rows: List[dict]) -> None:
    path = policy_path(domain_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(rows, indent=1, ensure_ascii=False), encoding="utf-8")


def clear_override(domain_id: str) -> None:
    path = policy_path(domain_id)
    if path.exists():
        path.unlink()
    d = get_domain(domain_id)
    d.apply_rows(d.default_rows)
    d.customised = False


def domain_ids() -> list:
    return list(_BUILDERS)


__all__ = ["Domain", "get_domain", "domain_ids", "save_override", "clear_override", "data_dir"]
