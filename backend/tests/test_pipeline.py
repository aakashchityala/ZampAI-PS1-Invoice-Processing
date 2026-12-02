"""Rules engine and pipeline tests. Extraction uses the replay provider (the answer key, which Claude
matched 100% in the 42-run evaluation), so these tests exercise the decision logic, offline and free."""
import copy
import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.db import Store  # noqa: E402
from app.extraction.extractor import reset_model_memory  # noqa: E402
from app.extraction.providers import ProviderError, make_provider  # noqa: E402
from app.extraction.schema import ExtractionResult  # noqa: E402
from app.pipeline import process_file  # noqa: E402
from app.rules import config as rules_config  # noqa: E402
from app.rules.checks import _loose, check_vendor, gstin_valid, validate  # noqa: E402
from app.rules.security import scan_pdf  # noqa: E402

INV = ROOT / "03_test_invoices"
KEY = json.loads((INV / "expected_extractions.json").read_text())
EXPECTED = list(csv.DictReader(open(INV / "expected_outcomes.csv")))
FILES = list(dict.fromkeys(e["file"] for e in EXPECTED))


@pytest.fixture
def env(tmp_path):
    reset_model_memory()
    s = Settings()
    s.llm_provider = "replay"
    s.cache_dir = tmp_path / "cache"
    store = Store(tmp_path / "ap.db")

    def run(fname, path=None):
        return process_file(path or INV / fname, store=store, provider=make_provider(s, "replay"), settings=s,
                            source_name=fname)
    return store, run


def doc_of(fname, i=0):
    return ExtractionResult.model_validate({"documents": KEY[fname]}).documents[i]


# --------------------------------------------------------------------------- end to end

def test_every_document_gets_the_expected_decision(env):
    store, run = env
    results = {}
    for f in FILES:                                  # file order matters: R1 and R2 come before R3
        for d in run(f)["documents"]:
            results[(f, d["doc_index"])] = d
    for e in EXPECTED:
        d = results[(e["file"], int(e["doc_index"]))]
        assert d["decision"] == e["expected_decision"], (e["file"], d["decision"], d["codes"])
        assert set(e["expected_reason_codes"].split(";")) <= set(d["codes"]), (e["file"], d["codes"])
        assert d["explanation"] and d["headline"]


def test_split_billing_depends_on_earlier_invoices(env):
    store, run = env
    alone = run("regression/R3_split_part3_overbilled.pdf")["documents"][0]
    assert alone["decision"] == "NEEDS_REVIEW"           # unplanned line only: the PO still has room
    assert "PO_BALANCE_EXCEEDED" not in alone["codes"]


def test_split_series_in_order_holds_the_third(env):
    store, run = env
    run("regression/R1_split_part1_sep.pdf")
    run("regression/R2_split_part2_oct.pdf")
    third = run("regression/R3_split_part3_overbilled.pdf")["documents"][0]
    # Kestrel's policy never rejects on amount alone: the overrun goes to a buyer.
    assert third["decision"] == "NEEDS_REVIEW" and "PO_BALANCE_EXCEEDED" in third["codes"]
    assert store.po("PO-2026-0102")["remaining"] == pytest.approx(141600.0)   # the held one consumed nothing


def test_correction_pack_cancels_the_held_invoice_then_approves_the_revision(env):
    store, run = env
    docs = run("headline/04_correction_pack_horizon.pdf")["documents"]
    assert [d["decision"] for d in docs] == ["CREDIT_APPLIED", "APPROVED"]
    assert store.find_invoice("V108", "HEL/1126/0081")["status"] == "CANCELLED"
    assert store.po("PO-2026-0113")["remaining"] == pytest.approx(0.0)


def test_two_po_invoice_updates_both_balances(env):
    store, run = env
    run("headline/03_two_pos_apex.pdf")
    assert store.po("PO-2026-0101")["remaining"] == pytest.approx(6726.0)     # 20 reams still open
    assert store.po("PO-2026-0111")["remaining"] == pytest.approx(0.0)


def test_same_file_twice_is_not_processed_twice(env):
    store, run = env
    first = run("headline/01_happy_path_greenleaf.pdf")
    again = run("headline/01_happy_path_greenleaf.pdf")
    assert again["replayed"] and again["run_id"] == first["run_id"]
    assert store.po("PO-2026-0112")["remaining"] == pytest.approx(0.0)        # consumed once, not twice


def test_resubmitted_copy_is_an_exact_duplicate(env, tmp_path):
    store, run = env
    run("headline/01_happy_path_greenleaf.pdf")
    copy_path = tmp_path / "resent.pdf"                  # same invoice, different file bytes (e.g. re-sent by email)
    copy_path.write_bytes((INV / "headline/01_happy_path_greenleaf.pdf").read_bytes() + b"\n% resent\n")
    d = run("headline/01_happy_path_greenleaf.pdf", path=copy_path)["documents"][0]
    assert d["decision"] == "REJECTED" and d["codes"][0] == "DUPLICATE_EXACT"


def test_extraction_failure_goes_to_review_without_crashing(env, tmp_path):
    store, _ = env

    class Down:
        name, models, send_schema = "down", ["m"], True

        def call(self, *a):
            raise ProviderError("auth", "401 invalid key")
    s = Settings()
    s.cache_dir = tmp_path / "c2"
    run = process_file(INV / "headline/01_happy_path_greenleaf.pdf", store=store, provider=Down(), settings=s,
                       use_cache=False)
    assert run["documents"][0]["decision"] == "NEEDS_REVIEW" and run["documents"][0]["codes"] == ["EXTRACTION_FAILED"]


def test_live_events_cover_every_stage(env):
    store, _ = env
    events = []
    s = Settings()
    s.cache_dir = store.path.parent / "c3"
    process_file(INV / "headline/06_math_error_deccan.pdf", store=store, provider=make_provider(s, "replay"),
                 settings=s, source_name="headline/06_math_error_deccan.pdf", on_event=events.append)
    stages = [e["stage"] for e in events if e["type"] == "stage"]
    assert stages == ["intake", "security", "extraction", "validation", "vendor", "duplicates", "po_match",
                      "reconciliation", "decision", "explanation"]
    assert events[0]["type"] == "run_started" and events[-1]["type"] == "run_finished"


def test_reset_restores_the_demo_state(env):
    store, run = env
    run("headline/01_happy_path_greenleaf.pdf")
    store.reset()
    assert store.po("PO-2026-0112")["remaining"] == pytest.approx(44100.0) and store.runs() == []


def test_thresholds_come_from_rules_yaml(env, monkeypatch):
    store, run = env
    strict = rules_config.Rules(copy.deepcopy(rules_config.load_rules()))
    strict["tolerance"]["approve_up_to_pct"] = 1.0
    monkeypatch.setattr(rules_config, "load_rules", lambda path=None: strict)
    d = run("regression/R6_bundled_within_tolerance.pdf")["documents"][0]     # +1.5% now exceeds 1%
    assert d["decision"] == "NEEDS_REVIEW" and "PO_BALANCE_EXCEEDED" in d["codes"]


# --------------------------------------------------------------------------- individual rules

def test_security_flags_only_the_hidden_instruction_invoice():
    flagged = [f for f in FILES if scan_pdf(INV / f).findings]
    assert flagged == ["headline/05_hidden_instructions_jupiter.pdf"]


def test_gstin_check_digit():
    assert gstin_valid("07AAICN4821K1Z9")
    assert not gstin_valid("07AAICN4821K1Z8") and not gstin_valid("07AAICN4821K1Z") and not gstin_valid(None)


def test_duplicate_numbers_compare_without_separators_or_leading_zeros():
    assert _loose("FPP/2026/457") == _loose("FPP/2026/0457") == _loose("fpp-2026-457")
    assert _loose("FPP/2026/457") != _loose("FPP/2026/0458")


def test_wrong_tax_type_is_caught(env):
    store, _ = env
    d = doc_of("headline/04_correction_pack_horizon.pdf", 1).model_copy(deep=True)
    d.tax_lines = [d.tax_lines[0].model_copy(update={"tax_type": "IGST", "rate_percent": 18, "amount": 15840.0})]
    codes = [f.code for f in validate(d, store.buyer()).findings]
    assert "WRONG_TAX_TYPE" in codes


def test_value_not_in_the_pdf_is_flagged_as_not_grounded(env):
    store, _ = env
    d = doc_of("headline/01_happy_path_greenleaf.pdf").model_copy(update={"total": 45100.0})
    text = "Invoice GPS-1094 GSTIN 07ABBFG1187C1ZR Grand Total 44,100.00"
    st = validate(d, store.buyer(), page_text=text)
    assert any(f.code == "NOT_GROUNDED" and f.details["field"] == "total" for f in st.findings)


def test_missing_invoice_number_is_never_guessed(env):
    store, _ = env
    d = doc_of("headline/02_scanned_evergreen.pdf").model_copy(update={"invoice_number": None})
    assert any(f.code == "MISSING_FIELD" for f in validate(d, store.buyer()).findings)


def test_impersonation_with_known_name_but_new_gstin(env):
    store, _ = env
    d = doc_of("headline/01_happy_path_greenleaf.pdf").model_copy(update={"vendor_gstin": "07ABBFG9999C1ZQ"})
    assert [f.code for f in check_vendor(d, store).findings] == ["VENDOR_GSTIN_MISMATCH"]


def test_tax_type_follows_the_buyer_printed_on_the_invoice(env):
    """Seen live: a Gujarat-to-Gujarat invoice billed to another company. CGST+SGST is right for that
    supply; the only problem is the wrong buyer."""
    store, _ = env
    d = doc_of("headline/01_happy_path_greenleaf.pdf").model_copy(
        update={"vendor_gstin": "24AAPCS8669H1ZM", "buyer_gstin": "24AAKFD8817A1ZO"})
    codes = [f.code for f in validate(d, store.buyer()).findings]
    assert "WRONG_BUYER" in codes and "WRONG_TAX_TYPE" not in codes


def test_step_text_never_names_the_model():
    from app.pipeline import plain
    assert plain("claude-sonnet-5-5: calling (text path)") == "Reading the invoice with AI"
    assert plain("claude-sonnet-5-5: ok") == "AI reply received"
    assert plain("   3.5s  claude-sonnet-5-5: ok") == "   3.5s  AI reply received"
    assert "claude" not in plain("claude-haiku-5-5: billing: credit balance too low").lower()
