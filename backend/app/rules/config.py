"""Loads backend/rules.yaml once. Rules read thresholds from here, never hard-code them."""
from functools import lru_cache
from pathlib import Path

import yaml

RULES_FILE = Path(__file__).resolve().parents[2] / "rules.yaml"


class Rules(dict):
    def get_path(self, dotted):
        node = self
        for part in dotted.split("."):
            node = node[part]
        return node


@lru_cache(maxsize=1)
def load_rules(path=None):
    return Rules(yaml.safe_load(Path(path or RULES_FILE).read_text()))


def rule(dotted):
    return load_rules().get_path(dotted)
