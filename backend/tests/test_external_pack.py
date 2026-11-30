"""The Kestrel Foods QC pack (05_external_pack): a third-party buyer, master data, policy and answer key.

Only the data folder and the rules file change; the engine is the same one that runs our own invoices.
Extraction is replayed from a text-layer transcription, so this tests the decision logic, not the model.
"""
import csv
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.db import Store  # noqa: E402
from app.extraction.extractor import reset_model_memory  # noqa: E402
from app.extraction.providers import ReplayProvider  # noqa: E402
from app.pipeline import process_file  # noqa: E402
from app.rules import config as rules_config  # noqa: E402
from app.rules.checks import _base, _loose  # noqa: E402

PACK = ROOT / "05_external_pack"
EXPECTED = list(csv.DictReader(open(PACK / "expected_outcomes.csv")))
KNOWN_GAPS = {"invoices/INV_20_Sahyadri.pdf"}       # 3-way match: no GRN data in the app yet


@pytest.fixture
def pack(tmp_path, monkeypatch):
    reset_model_memory()
    policy = rules_config._check(rules_config.Rules(yaml.safe_load((PACK / "rules.yaml").read_text())))
    monkeypatch.setattr(rules_config, "load_rules", lambda path=None: policy)
    monkeypatch.setenv("PROCESSING_DATE", "2026-11-30")      # the pack's processing date
    s = Settings()
    s.ai_explanations = False
    s.cache_dir = tmp_path / "cache"
    store = Store(tmp_path / "kestrel.db", data_dir=PACK / "data")

    def run(fname):
        return process_file(PACK / fname, store=store, provider=ReplayProvider(PACK / "extractions.json"),
                            settings=s, use_cache=False, source_name=fname)["documents"][0]
    return run


def test_pack_matches_the_answer_key(pack):
    results = {e["file"]: pack(e["file"]) for e in EXPECTED}          # in order: history builds up
    wrong = {f: (d["decision"], d["codes"]) for f, d in results.items()
             if d["decision"] != next(e["expected_decision"] for e in EXPECTED if e["file"] == f)}
    assert set(wrong) == KNOWN_GAPS, wrong


@pytest.mark.parametrize("fname, code", [
    ("invoices/INV_07_Ganga.pdf", "DATE_IN_FUTURE"),
    ("invoices/INV_18_Konkan_scanned.pdf", "DATE_TOO_OLD"),
    ("invoices/INV_18_Konkan_scanned.pdf", "DATE_BEFORE_PO"),
    ("invoices/INV_14_Coldchain.pdf", "TAX_RATE_MISMATCH"),
    ("invoices/INV_06_Precision.pdf", "DUPLICATE_SUSPECTED"),
    ("invoices/INV_15_Precision.pdf", "WRONG_BUYER"),
])
def test_each_new_rule_fires_for_the_right_reason(pack, fname, code):
    assert code in pack(fname)["codes"]


def test_policy_changes_severity_not_detection(pack):
    d = pack("invoices/INV_15_Precision.pdf")                          # WRONG_BUYER is reject in this policy
    assert d["decision"] == "REJECTED"


def test_reissue_suffix_needs_a_separator():
    assert _loose(_base("PFMS/1182/R")) == _loose(_base("PFMS-1182"))
    assert _base("INV-77-REV2") == "INV-77"
    assert _base("INV1234R") == "INV1234R"                             # a real number ending in R is kept
