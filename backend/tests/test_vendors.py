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
