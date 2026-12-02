"""Link a PO: a reviewer picks the PO for an invoice held because its PO couldn't be identified, and every check
runs again with it. The person chooses; the rules still decide whether the invoice fits."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import api, db
    monkeypatch.setenv("PROCESSING_DATE", "2026-12-02")
    monkeypatch.setattr(api, "store", db.Store(tmp_path / "ap.db"))
    with api.lock:
        api.load_samples()
    return TestClient(api.app), api


def held(c, number):
    return next(d for d in c.get("/api/documents").json() if d["invoice_number"] == number)


def test_link_the_right_po_and_the_invoice_is_approved_with_an_audit_trail(client):
    c, api = client
    d = held(c, "MCR/26-27/0152")                      # quotes PO-2026-0210, which doesn't exist
    assert (d["status"], d["status_reason"]) == ("NEEDS_REVIEW", "PO_NOT_FOUND")
    cands = c.get(f"/api/documents/{d['invoice_id']}/po-candidates").json()
    assert cands["quoted"] == "PO-2026-0210" and cands["candidates"][0]["po_number"] == "PO-2026-0201"
    before = api.store.po("PO-2026-0201")["consumed"]

    r = c.post(f"/api/documents/{d['invoice_id']}/link-po", json={"po_number": "PO-2026-0201",
                                                                   "note": "Vendor confirmed 0210 was a typo"})
    assert r.status_code == 200 and r.json()["decision"] == "APPROVED"
    after = held(c, "MCR/26-27/0152")
    assert after["status"] == "APPROVED" and after["source"] == "sample"
    assert api.store.po("PO-2026-0201")["consumed"] == before + after["total"]
    review = api.store.conn.execute("SELECT action, note, previous_status FROM reviews WHERE invoice_id=?",
                                    (after["invoice_id"],)).fetchone()
    assert tuple(review) == ("link_po", "Linked PO-2026-0201: Vendor confirmed 0210 was a typo", "NEEDS_REVIEW")
    run = c.get(f"/api/runs/{after['run_id']}").json()["documents"][0]
    link = next(s for s in run["stages"] if s["stage"] == "po_link")
    assert link["data"]["previous_codes"] == ["PO_NOT_FOUND"] and run["decision"] == "APPROVED"
    # done: it can't be linked again
    assert c.post(f"/api/documents/{after['invoice_id']}/link-po",
                  json={"po_number": "PO-2026-0201", "note": "again"}).status_code == 409


def test_a_po_that_does_not_fit_still_holds(client):
    c, _ = client
    small = c.post("/api/pos", json={"vendor_id": "V201", "po_date": "2026-11-01", "department": "Admin",
                                      "description": "Coffee, small lot", "tax_rate_pct": 18,
                                      "lines": [{"description": "Arabica roasted beans, 1 kg pack", "hsn_sac": "0901",
                                                 "qty": 20, "uom": "PACK", "unit_price": 500}]}).json()
    d = held(c, "MCR/26-27/0152")
    r = c.post(f"/api/documents/{d['invoice_id']}/link-po", json={"po_number": small["po_number"], "note": "try"})
    assert r.json()["decision"] == "NEEDS_REVIEW" and "PO_BALANCE_EXCEEDED" in r.json()["codes"]


def test_only_po_problems_and_real_choices(client):
    c, _ = client
    d = held(c, "MCR/26-27/0152")
    assert c.post(f"/api/documents/{d['invoice_id']}/link-po", json={"po_number": "PO-2026-0201"}).status_code == 400
    assert c.post(f"/api/documents/{d['invoice_id']}/link-po",                      # another vendor's PO
                  json={"po_number": "PO-2026-0202", "note": "x"}).status_code == 400
    bank = held(c, "WGS/1126/077")                     # held for bank details, not its PO
    assert c.get(f"/api/documents/{bank['invoice_id']}/po-candidates").status_code == 409


def test_qc_pack_ambiguous_po_is_resolved_by_linking(client):
    """INV_13: no PO number and two candidate POs. Held; the reviewer picks one; the rules re-check it."""
    from app import samples
    from app.pipeline import process_file
    c, api = client
    name = "invoices/INV_13_Brightline.pdf"
    answers = json.loads((ROOT / "05_external_pack" / "extractions.json").read_text())
    run = process_file(ROOT / "05_external_pack" / name, store=api.store, settings=api.SETTINGS, use_cache=False,
                       provider=samples.SampleProvider({name: answers[name]}), source_name=name)
    doc = run["documents"][0]
    assert doc["decision"] == "NEEDS_REVIEW" and "PO_AMBIGUOUS" in doc["codes"]
    inv = held(c, doc["invoice_number"])
    cands = c.get(f"/api/documents/{inv['invoice_id']}/po-candidates").json()["candidates"]
    assert len(cands) >= 2
    r = c.post(f"/api/documents/{inv['invoice_id']}/link-po",
               json={"po_number": cands[0]["po_number"], "note": "Requester confirmed which order this delivery was"})
    assert r.status_code == 200 and "PO_AMBIGUOUS" not in r.json()["codes"]
    print("INV_13 after linking", cands[0]["po_number"], "->", r.json()["decision"], r.json()["codes"])
