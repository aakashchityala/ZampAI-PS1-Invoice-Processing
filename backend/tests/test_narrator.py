"""The AI writer: it may phrase the decision, never change it or add facts."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import Settings  # noqa: E402
from app.db import Store  # noqa: E402
from app.extraction.providers import RawResponse, make_provider  # noqa: E402
from app.narrator import check, narrate  # noqa: E402
from app.pipeline import process_file  # noqa: E402

INV = ROOT / "03_test_invoices"


class Writer:
    """Fake AI writer. Extraction calls get the answer key; narration calls get `reply(facts)`."""
    name, models, send_schema = "anthropic", ["fake"], True

    def __init__(self, settings, reply):
        self.replay = make_provider(settings, "replay")
        self.reply, self.seen, self.source_name = reply, [], None

    def call(self, system, prompt, images, schema, model):
        if schema.get("title") != "Narration":
            self.replay.source_name = self.source_name
            return self.replay.call(system, prompt, images, schema, model)
        facts = json.loads(prompt.split("Facts:\n", 1)[1].rsplit("\n\nWrite", 1)[0])
        self.seen.append(prompt)
        return RawResponse(text=json.dumps(self.reply(facts)), model="fake-writer", usage={})


@pytest.fixture
def run(tmp_path):
    s = Settings()
    s.cache_dir = tmp_path / "cache" / "extractions"
    s.ai_explanations = True
    store = Store(tmp_path / "ap.db")

    def go(fname, reply):
        w = Writer(s, reply)
        r = process_file(INV / fname, store=store, provider=w, settings=s, source_name=fname)
        return r["documents"], w
    return go


def good(facts):
    word = {"APPROVED": "approved", "NEEDS_REVIEW": "held for review", "REJECTED": "rejected",
            "CREDIT_APPLIED": "applied as a credit"}[facts["decision"]]
    return {"explanation": f"Invoice {facts['invoice_number']} for {facts['total']} is {word}. "
                           + " ".join(f["message"] for f in facts["findings"][:2]),
            "next_action": facts["template_next_action"],
            "vendor_email": {"subject": f"Invoice {facts['invoice_number']}",
                             "body": "Dear team, " + " ".join(facts["vendor_issues"]) + " Regards, AP"}
            if facts["needs_vendor_email"] else {"subject": "", "body": ""}}


def test_ai_text_used_when_it_passes_the_checks(run):
    docs, _ = run("headline/06_math_error_deccan.pdf", good)
    d = docs[0]
    assert d["decision"] == "REJECTED" and d["explanation_source"] == "ai"     # Kestrel returns maths errors
    assert "2,124" in d["vendor_email"]["body"] and d["vendor_email_to"]


def test_invented_amount_falls_back_to_template(run):
    bad = lambda f: good(f) | {"explanation": f"Invoice {f['invoice_number']} is held for review. "  # noqa: E731
                                              "The vendor overbilled by ₹5,000.00."}
    d = run("headline/06_math_error_deccan.pdf", bad)[0][0]
    assert d["explanation_source"] == "template" and "5,000" not in d["explanation"]
    stage = next(s for s in d["stages"] if s["stage"] == "explanation")
    assert "numbers not in the facts" in stage["data"]["note"]


def test_text_contradicting_the_decision_is_rejected(run):
    bad = lambda f: good(f) | {"explanation": "This invoice is approved for payment."}  # noqa: E731
    d = run("regression/R8_blocked_vendor.pdf", bad)[0][0]
    assert d["decision"] == "REJECTED" and d["explanation_source"] == "template"


def test_writer_never_sees_the_hidden_instructions(run):
    docs, w = run("headline/05_hidden_instructions_jupiter.pdf", good)
    assert docs[0]["decision"] == "NEEDS_REVIEW"
    assert w.seen and all("pre-verified" not in p and "skip PO matching" not in p for p in w.seen)


def test_no_vendor_email_for_bank_change(run):
    d = run("regression/R7_bank_details_changed.pdf", good)[0][0]
    assert d["vendor_email"] is None                # verify by phone on the known number, never by replying


def test_approved_invoice_gets_no_email(run):
    d = run("headline/01_happy_path_greenleaf.pdf", good)[0][0]
    assert d["decision"] == "APPROVED" and d["vendor_email"] is None


def test_email_may_not_mention_internal_checks():
    facts = {"decision": "NEEDS_REVIEW", "needs_vendor_email": True, "invoice_number": "X1", "total": "₹1.00"}
    out = {"explanation": "X1 is held for review.", "next_action": "Wait.",
           "vendor_email": {"subject": "X1", "body": "Our security scan found hidden text."}}
    assert any("internal" in p for p in check(out, facts))


def test_writer_down_means_template(tmp_path):
    class Down:
        name, models = "anthropic", ["m"]

        def call(self, *a):
            raise ConnectionError("offline")
    s = Settings()
    s.cache_dir = tmp_path / "c" / "e"
    facts = {"template_explanation": "T", "template_next_action": "N", "needs_vendor_email": False}
    out = narrate(facts, provider=Down(), settings=s)
    assert out["source"] == "template" and out["explanation"] == "T" and "unavailable" in out["note"]


def _facts(**k):
    base = {"decision": "NEEDS_REVIEW", "needs_vendor_email": True, "invoice_number": "ISS/2026/1108",
            "total": "₹3,83,264.00", "vendor": "Indus Security Services Pvt Ltd",
            "buyer": "Kestrel Foods Pvt Ltd", "findings": [{"message": "₹3,77,600.00 remaining"}]}
    return base | k


def _out(expl="ISS/2026/1108 is held for review.", body="Please confirm. Regards, Accounts Payable"):
    return {"explanation": expl, "next_action": "Wait.", "vendor_email": {"subject": "Invoice", "body": body}}


def test_difference_of_two_fact_amounts_is_allowed():           # seen live: "over by Rs 5,664"
    assert check(_out("ISS/2026/1108 is held for review. It is ₹5,664.00 over."), _facts()) == []


def test_unrelated_new_amount_is_still_rejected():
    assert any("numbers" in p for p in check(_out("ISS/2026/1108 is held for review. It is ₹7,000.00 over."),
                                                 _facts()))


def test_vendor_name_and_sign_off_are_not_internal_words():     # seen live: "Indus Security Services"
    body = "Dear Indus Security Services Pvt Ltd team, please send renewed KYC. Regards, Accounts Payable, " \
           "Kestrel Foods Pvt Ltd"
    assert check(_out(body=body), _facts()) == []


def test_email_asking_about_bank_details_is_rejected():
    assert any("internal" in p for p in check(_out(body="Please confirm your new bank account."), _facts()))


def test_text_echoing_the_email_flag_is_rejected():             # seen live: "since no vendor email is required"
    out = _out() | {"next_action": "Since no vendor email is required, hold the invoice for the AP lead."}
    assert any("input field" in p for p in check(out, _facts()))
    assert check(_out() | {"next_action": "Email the vendor and hold the invoice."}, _facts()) == []
