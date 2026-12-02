"""Raising a PO from the app, and the flow it enables: new vendor -> PO -> invoice matched and approved."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from test_vendors import GOOD as NEW_VENDOR  # noqa: E402

PO = {"vendor_id": "V101", "department": "Admin", "description": "Printer toner, Q1", "tax_rate_pct": 18,
      "lines": [{"description": "Toner cartridge, black", "hsn_sac": "8443", "qty": "12", "uom": "nos",
                 "unit_price": "2,450"},
                {"description": "Drum unit", "hsn_sac": "8443", "qty": 2, "uom": "NOS", "unit_price": 6100}]}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import api, db
    monkeypatch.setenv("PROCESSING_DATE", "2026-12-02")
    monkeypatch.setattr(api, "store", db.Store(tmp_path / "ap.db"))
    return TestClient(api.app), api


def test_raises_a_po_with_amounts_worked_out_here(client):
    c, api = client
    nxt = c.get("/api/pos/new").json()["po_number"]
    r = c.post("/api/pos", json={**PO, "subtotal": 1, "total": 1})        # amounts from the browser are ignored
    assert r.status_code == 201, r.text
    po = r.json()
    assert po["po_number"] == nxt == "PO-2026-0205"                       # after the sample POs 0201-0204
    assert (po["subtotal"], po["tax_amount"], po["total"]) == (41600.0, 7488.0, 49088.0)
    assert [l["line_amount"] for l in po["lines"]] == [29400.0, 12200.0] and po["lines"][0]["uom"] == "NOS"
    assert po["status"] == "OPEN" and po["remaining"] == 49088.0
    assert any(p["po_number"] == nxt for p in c.get("/api/pos").json())


def test_rejects_bad_pos_listing_every_problem(client):
    c, _ = client
    bad = {**PO, "vendor_id": "V999", "po_date": "2027-01-01", "tax_rate_pct": 7, "description": "",
           "lines": [{"description": "x", "hsn_sac": "84", "qty": 0, "uom": "", "unit_price": -5}]}
    r = c.post("/api/pos", json=bad)
    assert r.status_code == 422
    assert set(r.json()["detail"]["fields"]) == {"vendor_id", "po_date", "tax_rate_pct", "description",
                                                  "lines.0.description", "lines.0.hsn_sac", "lines.0.qty",
                                                  "lines.0.uom", "lines.0.unit_price"}
    assert c.post("/api/pos", json={**PO, "lines": []}).json()["detail"]["fields"] == {"lines": "Add at least one line"}


def test_no_po_for_a_blocked_vendor_or_a_used_number(client):
    c, _ = client
    blocked = c.post("/api/pos", json={**PO, "vendor_id": "V109"}).json()["detail"]["fields"]   # KYC expired
    assert "blocked" in blocked["vendor_id"]
    taken = c.post("/api/pos", json={**PO, "po_number": "po-2026-0101"}).json()["detail"]["fields"]
    assert "already exists" in taken["po_number"]


def test_new_vendor_then_po_then_invoice_is_approved(client, tmp_path):
    """The demo story: without the PO the invoice would be held; with it, it matches and is approved."""
    from app import samples
    from app.pipeline import process_file
    c, api = client
    vendor = c.post("/api/vendors", json=NEW_VENDOR).json()
    po = c.post("/api/pos", json={**PO, "vendor_id": vendor["vendor_id"], "po_date": "2026-11-25"}).json()

    spec = {"invoice_number": "NHC/26-27/0001", "po_number": po["po_number"], "invoice_days_ago": "1",
            "qty": "12", "unit_price": "2450", "tax_charged": "", "bank_account_on_invoice": ""}
    store = api.store
    f = samples._fields(spec, store.vendor(vendor["vendor_id"]), store.po(po["po_number"]), po["lines"][0],
                        store.buyer(), samples.processing_date())
    pdf = tmp_path / "new_vendor_invoice.pdf"
    samples._pdf(pdf, f, store.vendor(vendor["vendor_id"]), store.buyer(), 45, hidden=False)
    run = process_file(pdf, store=store, provider=samples.SampleProvider({pdf.name: [f]}),
                       settings=api.SETTINGS, use_cache=False, source_name=pdf.name)
    doc = run["documents"][0]
    assert doc["decision"] == "APPROVED", doc["codes"]
    assert store.po(po["po_number"])["consumed"] == f["total"]       # it used up part of the new PO
