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


def test_close_needs_a_reason_and_holds_later_invoices(client, tmp_path):
    c, api = client
    assert c.post("/api/pos/PO-2026-0101/close", json={}).status_code == 400
    r = c.post("/api/pos/PO-2026-0101/close", json={"note": "Order cancelled by Admin"})
    assert r.status_code == 200 and r.json()["status"] == "CLOSED"
    assert c.post("/api/pos/PO-2026-0101/close", json={"note": "again"}).status_code == 409
    assert all(p["po_number"] != "PO-2026-0101" for p in api.store.open_pos_for_vendor("V101"))   # out of Link a PO
    listed = next(p for p in c.get("/api/pos").json() if p["po_number"] == "PO-2026-0101")
    assert listed["last_change"]["action"] == "close" and listed["last_change"]["note"] == "Order cancelled by Admin"
    assert c.post("/api/pos/PO-2026-0101/reopen", json={"note": "Closed by mistake"}).json()["status"] == "OPEN"


def test_delete_only_an_unused_po(client):
    c, _ = client
    po = c.post("/api/pos", json=PO).json()
    used = c.delete("/api/pos/PO-2026-0106")                 # has an approved invoice in the history
    assert used.status_code == 409 and "Close it instead" in used.json()["detail"]
    assert c.delete(f"/api/pos/{po['po_number']}").json()["ok"]
    assert all(p["po_number"] != po["po_number"] for p in c.get("/api/pos").json())


def test_a_po_is_closed_when_an_approval_uses_up_its_budget(client):
    from app import samples
    c, api = client
    small = c.post("/api/pos", json={**PO, "po_date": "2026-11-20", "lines": [PO["lines"][1]]}).json()   # 2 drums
    spec = {"invoice_number": "AOS/26-27/0999", "po_number": small["po_number"], "invoice_days_ago": "1",
            "qty": "2", "unit_price": "6100", "tax_charged": "", "bank_account_on_invoice": ""}
    store = api.store
    v = store.vendor("V101")
    f = samples._fields(spec, v, store.po(small["po_number"]), small["lines"][0], store.buyer(), samples.processing_date())
    from app.pipeline import process_file
    import tempfile
    pdf = Path(tempfile.mkdtemp()) / "full.pdf"
    samples._pdf(pdf, f, v, store.buyer(), 30, hidden=False)
    run = process_file(pdf, store=store, provider=samples.SampleProvider({pdf.name: [f]}), settings=api.SETTINGS,
                       use_cache=False, source_name=pdf.name)
    assert run["documents"][0]["decision"] == "APPROVED"
    after = store.po(small["po_number"])
    assert after["status"] == "CLOSED" and after["remaining"] == 0
    assert store.po_changes(small["po_number"])[0]["action"] == "auto_close"
    assert c.post(f"/api/pos/{small['po_number']}/reopen", json={"note": "more needed"}).status_code == 409


def test_edit_a_po_before_any_invoice_and_it_is_logged(client):
    c, api = client
    po = c.post("/api/pos", json=PO).json()                       # dated today, as in the demo slip
    lines = [{**PO["lines"][0], "unit_price": 2540}, PO["lines"][1]]
    assert "note" in c.put(f"/api/pos/{po['po_number']}", json={**PO, "lines": lines}).json()["detail"]["fields"]
    r = c.put(f"/api/pos/{po['po_number']}", json={**PO, "po_date": "2026-11-28", "lines": lines,
                                                   "note": "Agreed by phone on 28 Nov; rate typed wrong"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["po_date"] == "2026-11-28" and out["lines"][0]["unit_price"] == 2540 and out["total"] == 50362.4
    assert out["po_number"] == po["po_number"]                    # the number never changes
    log = api.store.po_changes(po["po_number"])[0]
    assert log["action"] == "edit" and "date 2026-12-02 → 2026-11-28" in log["note"] and "line 1 rate 2450 → 2540" in log["note"]


def test_a_po_is_frozen_once_an_invoice_is_against_it(client):
    c, _ = client
    r = c.put("/api/pos/PO-2026-0106", json={**PO, "vendor_id": "V106", "note": "raise it"})    # has history
    assert r.status_code == 409 and "Close it and raise a new PO" in r.json()["detail"]
    listed = {p["po_number"]: p["invoice_count"] for p in c.get("/api/pos").json()}
    assert listed["PO-2026-0106"] > 0
