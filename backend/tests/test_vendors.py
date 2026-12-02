"""Adding a vendor from the app: only clean, consistent master data gets in."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.rules.checks import GST_CHARS, gstin_valid  # noqa: E402


def make_gstin(state, pan):
    body = f"{state}{pan}1Z"
    total = 0
    for i, ch in enumerate(body):
        v = GST_CHARS.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return body + GST_CHARS[(36 - total % 36) % 36]


GOOD = {"legal_name": "Nandi Hills Cold Chain Pvt Ltd", "gstin": make_gstin("29", "AAFCN5521Q"),
        "city": "Bengaluru", "address": "No. 44, Peenya Industrial Area, Bengaluru 560058",
        "bank_name": "HDFC Bank", "account_number": "50200061234567", "ifsc": "hdfc0001234",
        "remit_email": "accounts@nandicold.example", "payment_terms_days": "45"}


@pytest.fixture
def client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app import api, db
    monkeypatch.setattr(api, "store", db.Store(tmp_path / "ap.db"))
    return TestClient(api.app), api


def test_lists_the_master(client):
    c, _ = client
    rows = c.get("/api/vendors").json()
    assert len(rows) == 24 and rows[0]["vendor_id"] == "V001"           # 20 + 4 sample vendors
    assert any(r["open_pos"] > 0 for r in rows)


def test_adds_a_vendor_and_reads_pan_and_state_from_the_gstin(client):
    c, api = client
    assert gstin_valid(GOOD["gstin"])
    r = c.post("/api/vendors", json=GOOD)
    assert r.status_code == 201, r.text
    v = r.json()
    assert v["vendor_id"] == "V205"                             # after the sample vendors V201-V204
    assert (v["pan"], v["state_code"], v["state"]) == ("AAFCN5521Q", "29", "Karnataka")
    assert v["ifsc"] == "HDFC0001234" and v["payment_terms_days"] == 45 and v["status"] == "APPROVED"
    assert api.store.vendor("V205")["gstin"] == GOOD["gstin"]      # the rules engine sees it straight away


def test_rejects_bad_fields_all_at_once(client):
    c, _ = client
    bad = {**GOOD, "gstin": GOOD["gstin"][:-1] + ("A" if GOOD["gstin"][-1] != "A" else "B"),
           "ifsc": "HDFC1234", "account_number": "12ab", "remit_email": "nope"}
    r = c.post("/api/vendors", json=bad)
    assert r.status_code == 422
    assert set(r.json()["detail"]["fields"]) == {"gstin", "ifsc", "account_number", "remit_email"}
    assert len(c.get("/api/vendors").json()) == 24                  # nothing saved


def test_rejects_duplicates_and_kestrels_own_gstin(client):
    c, _ = client
    dup = c.post("/api/vendors", json={**GOOD, "gstin": "27AAHCS7741K1ZU"}).json()["detail"]["fields"]
    assert "V001" in dup["gstin"]
    own = c.post("/api/vendors", json={**GOOD, "gstin": "29AAKCK4821M1Z0"}).json()["detail"]["fields"]
    assert "Kestrel" in own["gstin"]
    name = c.post("/api/vendors", json={**GOOD, "legal_name": "sahyadri packaging solutions pvt ltd"}).json()
    assert "legal_name" in name["detail"]["fields"]


def test_new_vendors_are_always_approved(client):
    c, _ = client
    r = c.post("/api/vendors", json={**GOOD, "status": "BLOCKED", "status_reason": "typed in anyway"})
    assert r.status_code == 201 and (r.json()["status"], r.json()["status_reason"]) == ("APPROVED", "")


def test_reset_removes_added_vendors(client):
    c, _ = client
    c.post("/api/vendors", json=GOOD)
    c.post("/api/reset")
    assert len(c.get("/api/vendors").json()) == 24


def test_edit_changes_only_what_is_asked_and_logs_it(client):
    c, api = client
    v = c.post("/api/vendors", json=GOOD).json()
    r = c.put(f"/api/vendors/{v['vendor_id']}", json={"payment_terms_days": "60", "city": "Bengaluru Urban"})
    assert r.status_code == 200, r.text
    assert (r.json()["payment_terms_days"], r.json()["city"]) == (60, "Bengaluru Urban")
    log = c.get(f"/api/vendors/{v['vendor_id']}/changes").json()["changes"]
    assert {(x["field"], x["old_value"], x["new_value"]) for x in log} == {("payment_terms_days", "45", "60"),
                                                                           ("city", "Bengaluru", "Bengaluru Urban")}
    assert c.put(f"/api/vendors/{v['vendor_id']}", json={"city": "Bengaluru Urban"}).json()["detail"]["message"] == "Nothing changed"


def test_bank_change_needs_a_verification_note_and_is_masked_in_the_log(client):
    c, _ = client
    vid = "V107"
    bank = {"bank_name": "Axis Bank", "account_number": "917020044556677", "ifsc": "UTIB0001234"}
    r = c.put(f"/api/vendors/{vid}", json=bank)
    assert r.status_code == 422 and "note" in r.json()["detail"]["fields"]
    r = c.put(f"/api/vendors/{vid}", json={**bank, "note": "Called +91-80 number on file; confirmed by CFO"})
    assert r.status_code == 200 and r.json()["account_number"] == "917020044556677"
    acct = next(x for x in c.get(f"/api/vendors/{vid}/changes").json()["changes"] if x["field"] == "account_number")
    assert acct["new_value"] == "••••6677" and "Called" in acct["note"]


def test_gstin_is_fixed_and_old_data_does_not_block_other_edits(client):
    c, _ = client
    assert "gstin" in c.put("/api/vendors/V001", json={"gstin": "29AAHCS7741K1ZU"}).json()["detail"]["fields"]
    # V001 (from the QC pack) has no city on file; changing its terms still works
    assert c.put("/api/vendors/V001", json={"payment_terms_days": 45}).status_code == 200


def test_block_and_unblock_need_a_reason(client):
    c, _ = client
    r = c.put("/api/vendors/V101", json={"status": "BLOCKED", "status_reason": "GST registration cancelled"})
    assert r.status_code == 422 and "note" in r.json()["detail"]["fields"]
    r = c.put("/api/vendors/V101", json={"status": "BLOCKED", "status_reason": "GST registration cancelled",
                                          "note": "Checked on the GST portal"})
    assert r.json()["status"] == "BLOCKED"
    r = c.put("/api/vendors/V101", json={"status": "APPROVED", "note": "Registration restored, portal checked"})
    assert (r.json()["status"], r.json()["status_reason"]) == ("APPROVED", "")


def test_delete_only_a_vendor_with_nothing_on_file(client):
    c, _ = client
    v = c.post("/api/vendors", json=GOOD).json()
    r = c.delete("/api/vendors/V107")                       # has POs and invoice history
    assert r.status_code == 409 and "Block the vendor instead" in r.json()["detail"]
    assert c.delete(f"/api/vendors/{v['vendor_id']}").json()["ok"]
    assert all(x["vendor_id"] != v["vendor_id"] for x in c.get("/api/vendors").json())


def test_vendor_edits_show_everywhere(client, tmp_path):
    """Rename a vendor and change its remittance email: the dashboard, PO list, the invoice's result screen and
    the email it sends all use the master as it is now (the stored record is left as it was decided)."""
    c, api = client
    with api.lock:
        api.load_samples()
    inv = next(d for d in c.get("/api/documents").json() if d["invoice_number"] == "WGS/1126/071")   # rejected
    r = c.put("/api/vendors/V204", json={"legal_name": "Western Ghats Spices Pvt Ltd",
                                          "remit_email": "ap@wgspices.example"})
    assert r.status_code == 200, r.text
    docs = [d for d in c.get("/api/documents").json() if d["vendor_id"] == "V204"]
    assert docs and all(d["vendor_name"] == "Western Ghats Spices Pvt Ltd" for d in docs)
    assert all(p["vendor_name"] == "Western Ghats Spices Pvt Ltd" for p in c.get("/api/pos").json() if p["vendor_id"] == "V204")
    run = c.get(f"/api/runs/{inv['run_id']}").json()["documents"][0]
    assert run["vendor_name"] == "Western Ghats Spices Pvt Ltd" and run["vendor_email_to"] == "ap@wgspices.example"
    assert "Western Ghats Spice Co" not in run["explanation"] + run["vendor_email"]["body"]

    sent = []
    from app import mailer
    import pytest as _p
    mp = _p.MonkeyPatch()
    mp.setattr(mailer, "send", lambda to, subj, body: sent.append(to) or "inbox@example.com")
    assert c.post(f"/api/runs/{inv['run_id']}/documents/1/send-email").status_code == 200
    mp.undo()
    assert sent == ["ap@wgspices.example"]                 # the current address, not the one at processing time


def test_blocking_a_vendor_stops_approving_its_held_invoices(client):
    c, api = client
    with api.lock:
        api.load_samples()
    held = next(d for d in c.get("/api/documents").json() if d["invoice_number"] == "WGS/1126/077")
    c.put("/api/vendors/V204", json={"status": "BLOCKED", "status_reason": "Bank change unverified",
                                      "note": "Suspicious bank change request"})
    doc = next(d for d in c.get("/api/documents").json() if d["invoice_id"] == held["invoice_id"])
    assert doc["vendor_status"] == "BLOCKED"
    r = c.post(f"/api/documents/{held['invoice_id']}/review", json={"action": "approve", "note": "ok"})
    assert r.status_code == 409 and "blocked" in r.json()["detail"]
    assert c.post(f"/api/documents/{held['invoice_id']}/review", json={"action": "reject", "note": "fraud"}).status_code == 200
