"""Loads the business rules (backend/rules.yaml by default) once. Rules read thresholds from here, never hard-code them.

RULES_FILE   use another policy file (absolute, or relative to the repo root), e.g. a client's own rules
PROCESSING_DATE   pin "today" (YYYY-MM-DD) for date checks, so tests and demos are reproducible
"""
import os
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_RULES_FILE = Path(__file__).resolve().parents[2] / "rules.yaml"
SEVERITIES = ("reject", "review", "info")


def rules_file():
    p = os.getenv("RULES_FILE")
    if not p:
        return DEFAULT_RULES_FILE
    p = Path(p)
    return p if p.is_absolute() else REPO_ROOT / p


RULES_FILE = rules_file()


class Rules(dict):
    def get_path(self, dotted):
        node = self
        for part in dotted.split("."):
            node = node[part]
        return node


def _check(rules):
    """Fail at load time, not mid-run, if a severity override is misspelt."""
    from .model import CODES
    for code, sev in (rules.get("severities") or {}).items():
        if code not in CODES:
            raise ValueError(f"rules: unknown reason code in severities: {code}")
        if sev not in SEVERITIES:
            raise ValueError(f"rules: severity for {code} must be one of {SEVERITIES}, not {sev!r}")
    return rules


@lru_cache(maxsize=1)
def load_rules(path=None):
    return _check(Rules(yaml.safe_load(Path(path or RULES_FILE).read_text())))


def rule(dotted):
    return load_rules().get_path(dotted)


def severity_override(code):
    return (load_rules().get("severities") or {}).get(code)


def processing_date():
    v = os.getenv("PROCESSING_DATE", "").strip()
    return date.fromisoformat(v) if v else date.today()
